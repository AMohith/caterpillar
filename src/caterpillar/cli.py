"""Command-line interface for Caterpillar EPUB converter."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from caterpillar import __version__
from caterpillar.converter import convert, read_epub, write_single, write_split


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ctplr",
        description="Convert EPUB books to well-formatted text or markdown files.",
        epilog="Example: ctplr book.epub -o book.md",
    )
    parser.add_argument(
        "input",
        type=str,
        help="Path to the .epub file to convert.",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=str,
        default=None,
        help=(
            "Output file path (or directory when --split-chapters is used). "
            "Defaults to the input filename with .txt/.md extension. "
            "Format is auto-detected from the extension (.md → markdown)."
        ),
    )
    parser.add_argument(
        "-f",
        "--format",
        choices=["txt", "md"],
        default=None,
        help=(
            "Output format: 'txt' (plain text) or 'md' (markdown). "
            "Auto-detected from --output extension when not specified. "
            "Default: md."
        ),
    )
    parser.add_argument(
        "-w",
        "--wrap-width",
        type=int,
        default=100,
        help=(
            "Target line width for paragraph wrapping. "
            "Use 0 to disable wrapping. Default: 100."
        ),
    )
    parser.add_argument(
        "-s",
        "--split-chapters",
        action="store_true",
        default=False,
        help="Output each chapter as a separate file in an output directory.",
    )
    parser.add_argument(
        "--no-toc",
        action="store_true",
        default=False,
        help="Omit the table of contents from the output.",
    )
    parser.add_argument(
        "--no-metadata",
        action="store_true",
        default=False,
        help="Omit the metadata header (title, author, …) from the output.",
    )
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"caterpillar {__version__}",
    )
    return parser


def main(argv: list[str] | None = None) -> None:
    """Entry point for the CLI."""
    parser = _build_parser()
    args = parser.parse_args(argv)

    # Validate input file
    input_path = Path(args.input).resolve()
    if not input_path.exists():
        parser.error(f"File not found: {input_path}")
    if input_path.suffix.lower() != ".epub":
        parser.error(f"Expected an .epub file, got: {input_path.suffix}")

    # Resolve output format: explicit -f > output extension > "md"
    if args.format is not None:
        fmt: str = args.format
    elif args.output and Path(args.output).suffix.lower() == ".txt":
        fmt = "txt"
    else:
        fmt = "md"

    ext = "md" if fmt == "md" else "txt"
    wrap_width: int = args.wrap_width

    # Determine output path
    default_output_dir = Path.cwd() / "output"
    if args.split_chapters:
        if args.output:
            output_path = Path(args.output).resolve()
        else:
            output_path = default_output_dir / input_path.stem
    else:
        if args.output:
            output_path = Path(args.output).resolve()
        else:
            output_path = default_output_dir / input_path.with_suffix(f".{ext}").name

    include_metadata = not args.no_metadata
    include_toc = not args.no_toc

    # ---- Read & convert ----
    start = time.perf_counter()

    print(f"📖 Reading: {input_path.name}")
    book = read_epub(input_path)
    print(
        f"   Found {len(book.chapters)} chapter(s) — "
        f'"{book.metadata.title}" by {book.metadata.author}'
    )

    if args.split_chapters:
        # Run convert first to populate content_text on each chapter
        _ = convert(book, fmt, include_metadata, include_toc, wrap_width)
        result = write_split(book, fmt, output_path, include_metadata)
        elapsed = time.perf_counter() - start
        print(f"✅ Wrote {len(book.chapters)} files to: {result}")
    else:
        text = convert(book, fmt, include_metadata, include_toc, wrap_width)
        result = write_single(text, output_path)
        elapsed = time.perf_counter() - start
        size_kb = result.stat().st_size / 1024
        print(f"✅ Wrote {size_kb:.1f} KB to: {result}")

    print(f"   Done in {elapsed:.2f}s")


if __name__ == "__main__":
    main()
