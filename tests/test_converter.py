"""Tests for Caterpillar EPUB converter."""

from __future__ import annotations

import textwrap

import pytest

from caterpillar.extractor import extract, _preprocess_html
from caterpillar.models import Book, Chapter, Metadata


# ---------------------------------------------------------------------------
# Metadata model tests
# ---------------------------------------------------------------------------


class TestMetadata:
    def test_format_header_txt(self):
        meta = Metadata(title="My Book", author="Jane Doe", date="2025")
        header = meta.format_header("txt")
        assert "My Book" in header
        assert "Jane Doe" in header
        assert "2025" in header
        # Should have a border
        assert "=" in header

    def test_format_header_md(self):
        meta = Metadata(title="My Book", author="Jane Doe")
        header = meta.format_header("md")
        assert header.startswith("# My Book")
        assert "**Author:** Jane Doe" in header

    def test_defaults(self):
        meta = Metadata()
        assert meta.title == "Unknown Title"
        assert meta.author == "Unknown Author"


# ---------------------------------------------------------------------------
# Book model tests
# ---------------------------------------------------------------------------


class TestBook:
    def test_format_toc_txt(self):
        book = Book(
            metadata=Metadata(),
            toc_titles=["Introduction", "Chapter 1", "Epilogue"],
        )
        toc = book.format_toc("txt")
        assert "TABLE OF CONTENTS" in toc
        assert "Introduction" in toc
        assert "Chapter 1" in toc
        assert "Epilogue" in toc

    def test_format_toc_md(self):
        book = Book(
            metadata=Metadata(),
            toc_titles=["Intro", "Body"],
        )
        toc = book.format_toc("md")
        assert "## Table of Contents" in toc
        assert "1. [Intro](#intro)" in toc
        assert "2. [Body](#body)" in toc

    def test_empty_toc(self):
        book = Book(metadata=Metadata(), toc_titles=[])
        assert book.format_toc("txt") == ""


# ---------------------------------------------------------------------------
# Extractor tests
# ---------------------------------------------------------------------------


class TestExtractor:
    def test_paragraph_spacing(self):
        html = "<html><body><p>First paragraph.</p><p>Second paragraph.</p></body></html>"
        result = extract(html, "txt")
        # There should be a blank line between paragraphs
        assert "First paragraph." in result
        assert "Second paragraph." in result
        # Paragraphs should be separated by at least one blank line
        parts = result.split("First paragraph.")
        assert len(parts) == 2
        between = parts[1].split("Second paragraph.")[0]
        assert "\n" in between

    def test_heading_txt_uppercase(self):
        html = "<html><body><h1>My Chapter</h1><p>Content here.</p></body></html>"
        result = extract(html, "txt")
        assert "MY CHAPTER" in result
        assert "Content here." in result

    def test_heading_md_preserved(self):
        html = "<html><body><h2>Section Title</h2><p>Body text.</p></body></html>"
        result = extract(html, "md")
        assert "## Section Title" in result
        assert "Body text." in result

    def test_list_preserved(self):
        html = """
        <html><body>
            <ul>
                <li>Item one</li>
                <li>Item two</li>
                <li>Item three</li>
            </ul>
        </body></html>
        """
        result = extract(html, "txt")
        assert "Item one" in result
        assert "Item two" in result
        assert "Item three" in result

    def test_script_style_stripped(self):
        html = """
        <html>
        <head><style>body { color: red; }</style></head>
        <body>
            <script>alert('xss')</script>
            <p>Visible content.</p>
        </body>
        </html>
        """
        result = extract(html, "txt")
        assert "Visible content." in result
        assert "alert" not in result
        assert "color" not in result

    def test_hr_becomes_scene_break(self):
        html = "<html><body><p>Before.</p><hr/><p>After.</p></body></html>"
        result = extract(html, "txt")
        assert "Before." in result
        assert "After." in result
        assert "* * *" in result

    def test_excessive_blank_lines_collapsed(self):
        html = "<html><body><p>A</p><p></p><p></p><p></p><p></p><p></p><p>B</p></body></html>"
        result = extract(html, "txt")
        # Should have at most 3 newlines in a row
        assert "\n\n\n\n" not in result

    def test_md_format_emphasis(self):
        html = "<html><body><p>This is <strong>bold</strong> and <em>italic</em>.</p></body></html>"
        result = extract(html, "md")
        assert "**bold**" in result
        assert "_italic_" in result or "*italic*" in result

    def test_txt_format_no_emphasis(self):
        html = "<html><body><p>This is <strong>bold</strong> and <em>italic</em>.</p></body></html>"
        result = extract(html, "txt")
        assert "bold" in result
        assert "italic" in result
        # Should not have markdown markers
        assert "**" not in result


# ---------------------------------------------------------------------------
# Preprocess tests
# ---------------------------------------------------------------------------


class TestPreprocess:
    def test_strip_script(self):
        html = "<html><body><script>var x=1;</script><p>Hello</p></body></html>"
        result = _preprocess_html(html)
        assert "var x" not in result
        assert "Hello" in result

    def test_strip_style(self):
        html = "<html><head><style>.x{}</style></head><body><p>OK</p></body></html>"
        result = _preprocess_html(html)
        assert ".x{}" not in result
        assert "OK" in result
