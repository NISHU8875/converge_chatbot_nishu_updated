"""Markdown-aware text splitter that preserves heading context and table integrity."""
from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class Chunk:
    source_file: str
    section: str
    chunk_text: str
    chunk_index: int
    metadata: dict = field(default_factory=dict)


_HEADING_RE = re.compile(r"^(#{1,4})\s+(.+)$", re.MULTILINE)
_TABLE_ROW_RE = re.compile(r"^\|")
_IMG_TAG_RE = re.compile(r"^\s*!\[")           # markdown image line  ![alt](url)
_IMG_ALT_RE = re.compile(r"!\[([^\]]*)\]\([^)]+\)")  # extract alt text from images
MAX_CHUNK_CHARS = 2000
MAX_TABLE_CHARS = 6000  # tables kept intact up to this size
OVERLAP_CHARS = 200
TABLE_SPLIT_ROWS = 40   # split oversized tables every N rows


def _collect_alt_texts(content: str) -> set[str]:
    """Return every non-empty image alt-text string found in the markdown.

    Census markdown files duplicate alt-text: once inside ![alt](url) and once
    as a standalone plain-text paragraph immediately after the image.  Collecting
    them here lets chunk_markdown() skip the duplicate plain-text copies so they
    don't pollute the vector index with description-only chunks.
    """
    return {m.group(1).strip() for m in _IMG_ALT_RE.finditer(content) if m.group(1).strip()}


def _split_large_text(text: str, max_chars: int, overlap: int) -> list[str]:
    """Split text that exceeds max_chars with overlap, breaking at newlines."""
    parts: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + max_chars, len(text))
        if end < len(text):
            nl = text.rfind("\n", start, end)
            if nl > start:
                end = nl
        parts.append(text[start:end].strip())
        start = end - overlap if end - overlap > start else end
    return [p for p in parts if p]


def _emit_text(
    text: str, source_file: str, section: str, chunks: list[Chunk], idx: int
) -> int:
    """Emit plain text as one or more Chunk objects. Returns updated index."""
    text = text.strip()
    if not text:
        return idx
    if len(text) <= MAX_CHUNK_CHARS:
        chunks.append(Chunk(source_file=source_file, section=section,
                            chunk_text=text, chunk_index=idx))
        return idx + 1
    for sub in _split_large_text(text, MAX_CHUNK_CHARS, OVERLAP_CHARS):
        chunks.append(Chunk(source_file=source_file, section=section,
                            chunk_text=sub, chunk_index=idx))
        idx += 1
    return idx


def _emit_table(
    rows: list[str], source_file: str, section: str, chunks: list[Chunk], idx: int
) -> int:
    """Emit a table as one or more Chunk objects, never splitting mid-row."""
    if not rows:
        return idx
    table_text = "\n".join(rows)
    if len(table_text) <= MAX_TABLE_CHARS:
        chunks.append(Chunk(source_file=source_file, section=section,
                            chunk_text=table_text, chunk_index=idx))
        return idx + 1
    # Split at row boundaries
    for i in range(0, len(rows), TABLE_SPLIT_ROWS):
        block = "\n".join(rows[i : i + TABLE_SPLIT_ROWS]).strip()
        if block:
            chunks.append(Chunk(source_file=source_file, section=section,
                                chunk_text=block, chunk_index=idx))
            idx += 1
    return idx


def chunk_markdown(source_file: str, content: str) -> list[Chunk]:
    """Split a markdown document into contextual chunks, keeping tables intact.

    Image alt-text is stripped: census markdown files duplicate every image's
    alt-text as a standalone plain-text paragraph.  Those duplicates are removed
    before chunking so they don't pollute the vector index.
    """
    # Pre-scan: collect all alt-text strings so we can skip their plain-text copies
    _alt_texts: set[str] = _collect_alt_texts(content)

    chunks: list[Chunk] = []
    idx = 0
    heading_stack: list[str] = []
    current_section = source_file

    # Buffers
    text_lines: list[str] = []   # pending non-table lines
    table_rows: list[str] = []   # pending table rows
    in_table = False

    def flush_text() -> None:
        nonlocal idx
        text = "\n".join(text_lines).strip()
        text_lines.clear()
        if text:
            idx = _emit_text(text, source_file, current_section, chunks, idx)

    def flush_table() -> None:
        nonlocal idx
        idx = _emit_table(table_rows, source_file, current_section, chunks, idx)
        table_rows.clear()

    for line in content.split("\n"):
        # Skip markdown image tags and their standalone alt-text duplicates
        if _IMG_TAG_RE.match(line):
            continue
        if line.strip() in _alt_texts:
            continue

        m = _HEADING_RE.match(line)
        if m:
            # Heading: flush both buffers, then update section
            if in_table:
                flush_table()
            else:
                flush_text()
            in_table = False
            text_lines.clear()

            level = len(m.group(1))
            title = m.group(2).strip()
            heading_stack = heading_stack[: level - 1]
            heading_stack.append(title)
            current_section = " > ".join(heading_stack)

        elif _TABLE_ROW_RE.match(line):
            if not in_table:
                # Transition: flush pending text before starting table
                flush_text()
                in_table = True
            table_rows.append(line)

        else:
            if in_table:
                # Transition: flush table before resuming text
                flush_table()
                in_table = False
            text_lines.append(line)

    # End of file: flush whatever remains
    if in_table:
        flush_table()
    else:
        flush_text()

    return chunks
