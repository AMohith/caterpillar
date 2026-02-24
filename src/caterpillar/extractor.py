"""HTML-to-text extraction with structural preservation.

Uses ``html2text`` for markdown-like conversion and ``BeautifulSoup`` for
pre-processing (stripping scripts, styles, etc.).  The output is then
post-processed depending on the chosen format (``txt`` or ``md``).
"""

from __future__ import annotations

import re
import textwrap
import warnings
from posixpath import basename as posix_basename
from urllib.parse import urlparse

import html2text
from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

# Suppress the warning about using an HTML parser for XHTML content.
# The HTML parser is more forgiving of malformed EPUBs and produces
# identical output — the warning is just noise.
warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)


# ---------------------------------------------------------------------------
# Pre-processing
# ---------------------------------------------------------------------------

_STRIP_TAGS = {"script", "style", "head", "meta", "link"}


def _preprocess_html(
    html: str,
    link_map: dict[str, str] | None = None,
    current_href: str = "",
) -> str:
    """Remove non-content tags and clean up the HTML before conversion.

    Args:
        html: Raw XHTML content from the EPUB.
        link_map: Optional mapping of EPUB hrefs (e.g. ``"chapter03.xhtml"``,
            ``"chapter03.xhtml#note1"``) to markdown anchor slugs. Only used
            for ``md`` output.
        current_href: The EPUB-internal filename of the chapter being
            processed (e.g. ``"OEBPS/Text/chapter03.xhtml"``).

    Returns:
        Cleaned HTML string ready for ``html2text``.
    """
    soup = BeautifulSoup(html, "lxml")

    # Remove non-content elements
    for tag_name in _STRIP_TAGS:
        for tag in soup.find_all(tag_name):
            tag.decompose()

    # Preserve id attributes as explicit HTML anchors so that fragment
    # targets (footnotes, endnotes, etc.) remain reachable in markdown.
    if link_map is not None:
        for elem in soup.find_all(id=True):
            anchor_id = elem.get("id", "")
            if anchor_id:
                anchor_tag = soup.new_tag("a", id=anchor_id)
                elem.insert(0, anchor_tag)

    # Rewrite internal EPUB links to markdown anchors
    if link_map is not None:
        current_base = posix_basename(current_href).split("#")[0]
        for a_tag in soup.find_all("a", href=True):
            href: str = a_tag["href"]
            resolved = _resolve_epub_link(href, current_base, link_map)
            if resolved is not None:
                a_tag["href"] = resolved

    # Convert <br/> inside paragraphs to newlines (html2text handles this
    # but explicit conversion avoids edge-case collapses).
    for br in soup.find_all("br"):
        br.replace_with("\n")

    # Detect scene-break markers: <hr>, or common dividers like "* * *"
    for hr in soup.find_all("hr"):
        hr.replace_with(soup.new_string("\n\n* * *\n\n"))

    return str(soup)


def _resolve_epub_link(
    href: str,
    current_base: str,
    link_map: dict[str, str],
) -> str | None:
    """Resolve an EPUB internal link to a markdown ``#anchor``.

    Returns ``None`` if the link is external or cannot be resolved (in which
    case the original href is left as-is).
    """
    parsed = urlparse(href)

    # External link — leave it alone
    if parsed.scheme in ("http", "https", "mailto", "ftp"):
        return None

    # Pure same-file fragment: #foo
    if not parsed.path and parsed.fragment:
        return f"#{parsed.fragment}"

    # Cross-file reference (possibly with fragment)
    target_file = posix_basename(parsed.path)
    fragment = parsed.fragment

    if fragment:
        # Try exact file#fragment first
        key = f"{target_file}#{fragment}"
        if key in link_map:
            return f"#{link_map[key]}"
        # Fall back to just the fragment id
        return f"#{fragment}"

    # File-only reference → resolve to the chapter heading anchor
    if target_file in link_map:
        return f"#{link_map[target_file]}"

    return None


# ---------------------------------------------------------------------------
# Core extraction
# ---------------------------------------------------------------------------

def _make_converter(fmt: str = "txt") -> html2text.HTML2Text:
    """Build a configured ``html2text.HTML2Text`` instance.

    Args:
        fmt: ``"txt"`` for plain text, ``"md"`` for markdown.
    """
    h = html2text.HTML2Text()
    h.body_width = 0  # no artificial line wrapping
    h.unicode_snob = True  # prefer unicode chars over ASCII approximations
    h.ignore_images = True
    h.ignore_emphasis = (fmt == "txt")  # strip ** / * markers for plain text
    h.ignore_links = (fmt == "txt")
    h.protect_links = (fmt == "md")
    h.wrap_links = False
    h.wrap_list_items = False
    # Ensure single-spacing within list items
    h.ul_item_mark = "-"
    return h


def extract(
    html: str,
    fmt: str = "txt",
    wrap_width: int = 0,
    link_map: dict[str, str] | None = None,
    current_href: str = "",
) -> str:
    """Convert an XHTML content document to text or markdown.

    Args:
        html: Raw XHTML string (one EPUB chapter/section).
        fmt: ``"txt"`` or ``"md"``.
        wrap_width: Target line width for paragraph wrapping. ``0`` disables.
        link_map: EPUB href → markdown anchor map (only used for ``md``).
        current_href: Source filename of the chapter being extracted.

    Returns:
        Converted text with structural spacing preserved.
    """
    cleaned = _preprocess_html(
        html,
        link_map=link_map if fmt == "md" else None,
        current_href=current_href,
    )
    converter = _make_converter(fmt)
    text = converter.handle(cleaned)

    if fmt == "txt":
        text = _postprocess_txt(text, wrap_width)
    else:
        text = _postprocess_md(text, wrap_width)

    return text


# ---------------------------------------------------------------------------
# Post-processing
# ---------------------------------------------------------------------------

# Matches markdown heading markers at the start of a line: # Heading
_MD_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+)$", re.MULTILINE)

# Collapses runs of more than 3 blank lines
_EXCESS_BLANKS_RE = re.compile(r"\n{4,}")

# Trailing whitespace on each line
_TRAILING_WS_RE = re.compile(r"[ \t]+$", re.MULTILINE)

# Lines that should NOT be word-wrapped (structural elements)
_NO_WRAP_RE = re.compile(
    r"^("
    r"#{1,6}\s"         # markdown headings
    r"|[-*+]\s"         # unordered list items
    r"|\d+[.)]\s"       # ordered list items
    r"|>\s?"            # blockquotes
    r"|\*\s\*\s\*"      # scene breaks
    r"|={3,}"           # underline separators
    r"|-{3,}"           # horizontal rules
    r"|\[.+\]\(.+\)"   # standalone links (like TOC entries)
    r"|<a\s"            # raw HTML anchor tags
    r")"
)


def _wrap_paragraphs(text: str, width: int) -> str:
    """Word-wrap body paragraphs while preserving structural elements.

    Headings, list items, blockquotes, scene breaks, and blank lines are
    left untouched.  Only continuous prose paragraphs are wrapped.

    Args:
        text: The post-processed text.
        width: Target line width (characters).

    Returns:
        Text with body paragraphs wrapped to *width*.
    """
    blocks = text.split("\n\n")
    wrapped: list[str] = []

    for block in blocks:
        lines = block.split("\n")
        # If any line in the block looks structural, keep the whole block
        if any(_NO_WRAP_RE.match(line) for line in lines if line.strip()):
            wrapped.append(block)
        elif block.strip():
            # Join the block into one string (it may already be a single
            # long line), then wrap it.
            flat = " ".join(line.strip() for line in lines if line.strip())
            wrapped.append(textwrap.fill(flat, width=width))
        else:
            # Blank separator — keep as-is
            wrapped.append(block)

    return "\n\n".join(wrapped)


def _postprocess_txt(text: str, wrap_width: int = 0) -> str:
    """Clean up plain-text output.

    - Convert markdown headings to UPPER CASE with surrounding blank lines.
    - Collapse excessive blank lines (max 3).
    - Strip trailing whitespace.
    - Optionally word-wrap paragraphs.
    """

    def _heading_to_upper(m: re.Match) -> str:
        level = len(m.group(1))
        title = m.group(2).strip().upper()
        if level == 1:
            return f"\n\n{title}\n"
        return f"\n{title}\n"

    text = _MD_HEADING_RE.sub(_heading_to_upper, text)
    text = _TRAILING_WS_RE.sub("", text)
    text = _EXCESS_BLANKS_RE.sub("\n\n\n", text)
    text = text.strip()

    if wrap_width > 0:
        text = _wrap_paragraphs(text, wrap_width)

    return text


def _postprocess_md(text: str, wrap_width: int = 0) -> str:
    """Clean up markdown output.

    - Collapse excessive blank lines (max 3).
    - Strip trailing whitespace.
    - Optionally word-wrap paragraphs.
    """
    text = _TRAILING_WS_RE.sub("", text)
    text = _EXCESS_BLANKS_RE.sub("\n\n\n", text)
    text = text.strip()

    if wrap_width > 0:
        text = _wrap_paragraphs(text, wrap_width)

    return text
