"""Data models for Caterpillar EPUB converter."""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class Metadata:
    """Book-level metadata extracted from the EPUB's OPF Dublin Core fields."""

    title: str = "Unknown Title"
    author: str = "Unknown Author"
    language: str = ""
    publisher: str = ""
    date: str = ""
    description: str = ""

    def format_header(self, fmt: str = "txt") -> str:
        """Return a formatted metadata header string.

        Args:
            fmt: Output format – ``"txt"`` or ``"md"``.
        """
        lines: list[str] = []

        if fmt == "md":
            lines.append(f"# {self.title}")
            lines.append("")
            lines.append(f"**Author:** {self.author}")
            if self.publisher:
                lines.append(f"**Publisher:** {self.publisher}")
            if self.date:
                lines.append(f"**Date:** {self.date}")
            if self.language:
                lines.append(f"**Language:** {self.language}")
        else:
            # Plain text header
            border = "=" * max(len(self.title) + 4, 40)
            lines.append(border)
            lines.append(f"  {self.title}")
            lines.append(border)
            lines.append("")
            lines.append(f"Author:    {self.author}")
            if self.publisher:
                lines.append(f"Publisher: {self.publisher}")
            if self.date:
                lines.append(f"Date:      {self.date}")
            if self.language:
                lines.append(f"Language:  {self.language}")

        lines.append("")
        return "\n".join(lines)


def slugify(text: str) -> str:
    """Convert *text* to a GitHub-flavoured Markdown anchor slug.

    Rules: lowercase, collapse whitespace to ``-``, strip non-alphanumeric
    characters (except ``-``).  This matches the algorithm used by most
    Markdown renderers (GitHub, VS Code preview, etc.).
    """
    text = text.lower().strip()
    text = re.sub(r"[^\w\s-]", "", text)   # drop punctuation
    text = re.sub(r"[\s_]+", "-", text)     # whitespace / underscores → hyphens
    text = re.sub(r"-{2,}", "-", text)       # collapse multiple hyphens
    return text.strip("-")


@dataclass
class Chapter:
    """A single chapter / content document from the EPUB spine."""

    title: str
    content_html: str
    content_text: str = ""
    index: int = 0
    source_href: str = ""


@dataclass
class Book:
    """Complete parsed representation of an EPUB book."""

    metadata: Metadata
    chapters: list[Chapter] = field(default_factory=list)
    toc_titles: list[str] = field(default_factory=list)

    def format_toc(self, fmt: str = "txt") -> str:
        """Return a formatted table of contents string.

        Args:
            fmt: Output format – ``"txt"`` or ``"md"``.
        """
        if not self.toc_titles:
            return ""

        lines: list[str] = []

        if fmt == "md":
            lines.append("## Table of Contents")
            lines.append("")
            for i, title in enumerate(self.toc_titles, 1):
                anchor = slugify(title)
                lines.append(f"{i}. [{title}](#{anchor})")
        else:
            lines.append("TABLE OF CONTENTS")
            lines.append("-" * 30)
            for i, title in enumerate(self.toc_titles, 1):
                lines.append(f"  {i:>3}. {title}")

        lines.append("")
        return "\n".join(lines)
