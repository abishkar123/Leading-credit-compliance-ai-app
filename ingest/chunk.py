"""Split extracted PDF blocks into citation-preserving policy chunks."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from ingest.extract import ExtractedBlock

ContentType = Literal["text", "table"]
DEFAULT_MAX_CHARS = 3000
_HEADING = re.compile(r"^\s{0,3}(?:#{1,6}\s+(.+)|((?:\d+(?:\.\d+)*\.?|[A-Z]\.)\s+.{2,}))\s*$")


@dataclass(frozen=True)
class Chunk:
    content_type: ContentType
    content: str
    section_path: str
    page_start: int
    page_end: int


def _heading_text(line: str) -> str | None:
    match = _HEADING.match(line)
    if not match:
        return None
    return (match.group(1) or match.group(2) or "").strip()


def _split_long_text(text: str, max_chars: int) -> list[str]:
    pieces: list[str] = []
    remaining = text.strip()
    while len(remaining) > max_chars:
        split_at = remaining.rfind(" ", 0, max_chars + 1)
        if split_at <= 0:
            split_at = max_chars
        pieces.append(remaining[:split_at].strip())
        remaining = remaining[split_at:].strip()
    if remaining:
        pieces.append(remaining)
    return pieces


def chunk_blocks(
    blocks: list[ExtractedBlock] | tuple[ExtractedBlock, ...], max_chars: int = DEFAULT_MAX_CHARS
) -> list[Chunk]:
    """Group text by detected headings and size; each table remains one chunk."""
    if max_chars < 1:
        raise ValueError("max_chars must be greater than zero")

    chunks: list[Chunk] = []
    current_section = "Unsectioned"
    text_parts: list[str] = []
    text_page_start: int | None = None
    text_page_end: int | None = None
    text_length = 0

    def flush_text() -> None:
        nonlocal text_parts, text_page_start, text_page_end, text_length
        if text_parts and text_page_start is not None and text_page_end is not None:
            chunks.append(
                Chunk(
                    "text",
                    "\n".join(text_parts),
                    current_section,
                    text_page_start,
                    text_page_end,
                )
            )
        text_parts = []
        text_page_start = None
        text_page_end = None
        text_length = 0

    def add_text(text: str, page_number: int) -> None:
        nonlocal text_page_start, text_page_end, text_length
        for piece in _split_long_text(text, max_chars):
            separator_length = 1 if text_parts else 0
            if text_parts and text_length + separator_length + len(piece) > max_chars:
                flush_text()
            if text_page_start is None:
                text_page_start = page_number
            text_page_end = page_number
            text_parts.append(piece)
            text_length += (1 if len(text_parts) > 1 else 0) + len(piece)
            if len(piece) == max_chars:
                flush_text()

    for block in blocks:
        if block.content_type == "table":
            flush_text()
            chunks.append(
                Chunk(
                    "table",
                    block.content,
                    current_section,
                    block.page_start,
                    block.page_end,
                )
            )
            continue

        for line in block.content.splitlines():
            line = line.strip()
            if not line:
                continue
            heading = _heading_text(line)
            if heading:
                flush_text()
                current_section = heading
            add_text(line, block.page_start)

    flush_text()
    return chunks
