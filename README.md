# Caterpillar 🐛

EPUB to markdown/text converter with proper pacing and structure preservation.

## Installation

```bash
pip install -e .
```

## Usage

```bash
# Basic: convert EPUB to markdown (default)
ctplr path/to/book.epub

# Or run as a Python module
python -m caterpillar path/to/book.epub

# Output as plain text (auto-detected from .txt extension — no -f needed)
ctplr book.epub -o book.txt

# Explicit format flag (overrides extension detection)
ctplr book.epub -f txt -o output.txt

# Custom output path (markdown)
ctplr book.epub -o output.md

# Custom line width (default: 100, use 0 to disable wrapping)
ctplr book.epub -w 120
ctplr book.epub --wrap-width 0

# Split into one file per chapter
ctplr book.epub --split-chapters

# Skip metadata header / table of contents
ctplr book.epub --no-metadata --no-toc
```

## Output Formatting

- **Chapter breaks**: clearly separated with blank lines and titles
- **Paragraphs**: word-wrapped at 100 characters by default (configurable via `-w`)
- **Headings**: preserved as ALL CAPS (txt) or `#` headings (md)
- **Lists**: bullet and numbered lists preserved (not wrapped)
- **Scene breaks**: rendered as `* * *`
- **Internal links**: EPUB cross-references and footnotes work as markdown anchors in `.md` output
- **Table of Contents**: clickable anchor links in markdown output

## Supported Formats

| Flag | Output |
|------|--------|
| `--format md` (default) | Markdown with headings, bold/italic, clickable links |
| `--format txt` | Plain text with structural spacing |

## License

MIT
