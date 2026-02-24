"""Core EPUB reading and conversion logic.

Orchestrates ``ebooklib`` for EPUB parsing, maps TOC entries to spine items,
and delegates HTML→text conversion to :mod:`caterpillar.extractor`.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from posixpath import basename as posix_basename
from typing import IO
from urllib.parse import unquote

import ebooklib
from ebooklib import epub
from tqdm import tqdm

from caterpillar.extractor import extract
from caterpillar.models import Book, Chapter, Metadata, slugify


# ---------------------------------------------------------------------------
# EPUB reading
# ---------------------------------------------------------------------------

def _extract_metadata(epub_book: epub.EpubBook) -> Metadata:
    """Pull Dublin Core metadata out of the EPUB package."""

    def _first(field: str) -> str:
        values = epub_book.get_metadata("DC", field)
        if values:
            # Each entry is a (value, attributes) tuple
            return str(values[0][0])
        return ""

    return Metadata(
        title=_first("title") or "Unknown Title",
        author=_first("creator") or "Unknown Author",
        language=_first("language"),
        publisher=_first("publisher"),
        date=_first("date"),
        description=_first("description"),
    )


def _build_toc_map(epub_book: epub.EpubBook) -> dict[str, str]:
    """Create a mapping of *normalised href* → *chapter title* from the TOC.

    The TOC can be a flat list or nested tuples (sections with children).
    We flatten everything into a single dict.
    """
    toc_map: dict[str, str] = {}

    def _walk(entries: list | tuple) -> None:
        for entry in entries:
            if isinstance(entry, tuple):
                # (Section, [children])  — Section is an epub.Section or epub.Link
                section, children = entry
                if hasattr(section, "href") and hasattr(section, "title"):
                    href = _normalise_href(section.href)
                    toc_map[href] = section.title or ""
                _walk(children)
            elif isinstance(entry, epub.Link):
                href = _normalise_href(entry.href)
                toc_map[href] = entry.title or ""
            elif hasattr(entry, "href") and hasattr(entry, "title"):
                href = _normalise_href(entry.href)
                toc_map[href] = entry.title or ""

    _walk(epub_book.toc)
    return toc_map


def _normalise_href(href: str) -> str:
    """Strip fragment identifiers and URL-decode for consistent lookup."""
    href = href.split("#")[0]
    href = unquote(href)
    # Normalise path separators
    href = href.replace("\\", "/")
    return href


def read_epub(path: str | Path) -> Book:
    """Parse an EPUB file into a :class:`Book` model.

    Args:
        path: Filesystem path to the ``.epub`` file.

    Returns:
        A populated :class:`Book` with metadata, chapters (in spine order),
        and TOC titles.

    Raises:
        FileNotFoundError: If *path* does not exist.
        ebooklib.epub.EpubException: If the file is not a valid EPUB.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"EPUB file not found: {path}")

    epub_book = epub.read_epub(str(path), {"ignore_ncx": False})

    metadata = _extract_metadata(epub_book)
    toc_map = _build_toc_map(epub_book)

    chapters: list[Chapter] = []
    toc_titles: list[str] = []

    # Build a quick id→item lookup
    items_by_id: dict[str, epub.EpubItem] = {
        item.get_id(): item for item in epub_book.get_items()
    }

    spine_ids = [item_id for item_id, _linear in epub_book.spine]

    for idx, item_id in enumerate(
        tqdm(spine_ids, desc="Reading chapters", unit="ch", leave=False)
    ):
        item = items_by_id.get(item_id)
        if item is None:
            continue

        # Only process document-type items (XHTML)
        if item.get_type() != ebooklib.ITEM_DOCUMENT:
            continue

        html = item.get_content().decode("utf-8", errors="replace")

        # Resolve chapter title from TOC map
        item_href = _normalise_href(item.get_name())
        title = toc_map.get(item_href, "")

        # Fallback: derive a title from the filename
        if not title:
            fname = Path(item_href).stem
            # Clean up filenames like "ch01" or "chapter_02"
            nice = re.sub(r"[_-]", " ", fname).strip().title()
            title = nice if nice else f"Section {idx + 1}"

        chapters.append(
            Chapter(
                title=title,
                content_html=html,
                index=idx,
                source_href=item.get_name(),
            )
        )
        toc_titles.append(title)

    return Book(metadata=metadata, chapters=chapters, toc_titles=toc_titles)


# ---------------------------------------------------------------------------
# Conversion / assembly
# ---------------------------------------------------------------------------

_CHAPTER_SEPARATOR_TXT = "\n\n\n"
_CHAPTER_SEPARATOR_MD = "\n\n---\n\n"


def _build_link_map(book: Book) -> dict[str, str]:
    """Build a mapping from EPUB internal hrefs to markdown anchor slugs.

    Entries include:
    - ``basename(source_href)`` → slug of the chapter title (heading anchor)
    - ``basename(source_href)#id`` → ``id``  for every HTML ``id`` attribute
      found in the chapter content (footnotes, endnotes, etc.)
    """
    from bs4 import BeautifulSoup  # local import to avoid circular at module level

    link_map: dict[str, str] = {}

    for chapter in book.chapters:
        base = posix_basename(chapter.source_href)
        heading_slug = slugify(chapter.title)

        # file → chapter heading
        link_map[base] = heading_slug

        # Collect all id= attributes for fragment targets
        soup = BeautifulSoup(chapter.content_html, "lxml")
        for elem in soup.find_all(id=True):
            elem_id = elem.get("id", "")
            if elem_id:
                link_map[f"{base}#{elem_id}"] = elem_id

    return link_map


def convert(
    book: Book,
    fmt: str = "txt",
    include_metadata: bool = True,
    include_toc: bool = True,
    wrap_width: int = 0,
) -> str:
    """Convert a :class:`Book` into a single formatted string.

    Args:
        book: Parsed book data.
        fmt: ``"txt"`` or ``"md"``.
        include_metadata: Whether to prepend a metadata header.
        include_toc: Whether to include a table of contents block.
        wrap_width: Target line width for paragraph wrapping. ``0`` disables.

    Returns:
        The full text of the converted book.
    """
    parts: list[str] = []

    # Build link map for internal EPUB cross-references (md only)
    link_map = _build_link_map(book) if fmt == "md" else None

    # ---- Metadata header ----
    if include_metadata:
        parts.append(book.metadata.format_header(fmt))

    # ---- Table of Contents ----
    if include_toc and book.toc_titles:
        parts.append(book.format_toc(fmt))

    # ---- Chapters ----
    for chapter in tqdm(book.chapters, desc="Converting", unit="ch", leave=False):
        chapter_text = _format_chapter(chapter, fmt, wrap_width, link_map)
        if chapter_text.strip():
            parts.append(chapter_text)

    separator = _CHAPTER_SEPARATOR_MD if fmt == "md" else _CHAPTER_SEPARATOR_TXT
    full_text = separator.join(parts)

    # Final cleanup: collapse any remaining excessive blank lines
    full_text = re.sub(r"\n{4,}", "\n\n\n", full_text)
    full_text = full_text.strip() + "\n"

    return full_text


def _format_chapter(
    chapter: Chapter,
    fmt: str,
    wrap_width: int = 0,
    link_map: dict[str, str] | None = None,
) -> str:
    """Render a single chapter with its title and extracted body text."""

    body = extract(
        chapter.content_html,
        fmt,
        wrap_width=wrap_width,
        link_map=link_map,
        current_href=chapter.source_href,
    )
    chapter.content_text = body

    if not body.strip():
        return ""

    lines: list[str] = []

    if fmt == "md":
        lines.append(f"# {chapter.title}")
        lines.append("")
        lines.append(body)
    else:
        # Plain text: chapter title in ALL CAPS with surrounding space
        title_line = chapter.title.upper()
        lines.append(title_line)
        lines.append("=" * len(title_line))
        lines.append("")
        lines.append(body)

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# File writing
# ---------------------------------------------------------------------------

def write_single(text: str, output_path: str | Path) -> Path:
    """Write converted text to a single output file.

    Args:
        text: Full converted book text.
        output_path: Destination file path.

    Returns:
        The resolved output :class:`Path`.
    """
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(text, encoding="utf-8")
    return output_path


def write_split(
    book: Book,
    fmt: str,
    output_dir: str | Path,
    include_metadata: bool = True,
) -> Path:
    """Write each chapter to a separate file inside *output_dir*.

    The directory will be created if it doesn't exist.  Files are named
    ``00_metadata.{ext}``, ``01_<chapter>.{ext}``, etc.

    Args:
        book: Parsed and converted book data.
        fmt: ``"txt"`` or ``"md"``.
        output_dir: Target directory.
        include_metadata: Whether to write a metadata file.

    Returns:
        The resolved output directory :class:`Path`.
    """
    ext = "md" if fmt == "md" else "txt"
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    # Metadata file
    if include_metadata:
        meta_text = book.metadata.format_header(fmt)
        if book.toc_titles:
            meta_text += "\n" + book.format_toc(fmt)
        (output_dir / f"00_metadata.{ext}").write_text(
            meta_text.strip() + "\n", encoding="utf-8"
        )

    # Chapter files
    for chapter in tqdm(book.chapters, desc="Writing chapters", unit="ch", leave=False):
        body = chapter.content_text or extract(chapter.content_html, fmt)
        if not body.strip():
            continue

        # Sanitise filename
        safe_title = re.sub(r'[<>:"/\\|?*]', "_", chapter.title)
        safe_title = safe_title.strip()[:80] or f"section_{chapter.index}"
        filename = f"{chapter.index + 1:02d}_{safe_title}.{ext}"

        chapter_text = _format_chapter(chapter, fmt) if not chapter.content_text else ""
        if not chapter_text:
            # Already formatted during convert(); reconstruct
            lines = []
            if fmt == "md":
                lines.append(f"# {chapter.title}\n")
            else:
                lines.append(f"{chapter.title.upper()}")
                lines.append("=" * len(chapter.title) + "\n")
            lines.append(body)
            chapter_text = "\n".join(lines)

        (output_dir / filename).write_text(
            chapter_text.strip() + "\n", encoding="utf-8"
        )

    return output_dir
