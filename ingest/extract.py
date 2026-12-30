"""Extract text and tables from text-readable PDFs, preserving page order."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Literal

import pdfplumber

ContentType = Literal["text", "table"]
ExtractionStatus = Literal["ready", "needs_ocr"]
MIN_TEXT_RATIO = Decimal("0.9")


@dataclass(frozen=True)
class ExtractedBlock:
    content_type: ContentType
    content: str
    page_start: int
    page_end: int
    top: float


@dataclass(frozen=True)
class ExtractionResult:
    status: ExtractionStatus
    text_ratio: Decimal
    page_count: int
    blocks: tuple[ExtractedBlock, ...]


class PdfExtractionError(ValueError):
    """Raised when a PDF cannot be opened or read."""


def _markdown_table(rows: list[list[str | None]]) -> str:
    cleaned = [
        [(cell or "").replace("|", r"\|").replace("\n", "<br>").strip() for cell in row]
        for row in rows
    ]
    width = max((len(row) for row in cleaned), default=0)
    if width == 0:
        return ""

    padded = [row + [""] * (width - len(row)) for row in cleaned]
    header = padded[0]
    divider = ["---"] * width
    lines = ["| " + " | ".join(header) + " |", "| " + " | ".join(divider) + " |"]
    lines.extend("| " + " | ".join(row) + " |" for row in padded[1:])
    return "\n".join(lines)


def _intersects_table(line: dict[str, object], bbox: tuple[float, float, float, float]) -> bool:
    x0, top, x1, bottom = bbox
    try:
        line_x0 = float(line["x0"])
        line_x1 = float(line["x1"])
        line_top = float(line["top"])
        line_bottom = float(line["bottom"])
    except (KeyError, TypeError, ValueError):
        return False
    return line_x0 < x1 and line_x1 > x0 and line_top < bottom and line_bottom > top


def _page_blocks(page: pdfplumber.page.Page, page_number: int) -> list[ExtractedBlock]:
    tables = page.find_tables()
    table_bboxes = [tuple(float(value) for value in table.bbox) for table in tables]
    page_items: list[tuple[float, int, ExtractedBlock]] = []

    try:
        lines = page.extract_text_lines() or []
    except AttributeError as exc:
        raise PdfExtractionError("pdfplumber with extract_text_lines support is required") from exc

    for line in lines:
        if any(_intersects_table(line, bbox) for bbox in table_bboxes):
            continue
        text = str(line.get("text", "")).strip()
        if text:
            top = float(line.get("top", 0))
            block = ExtractedBlock("text", text, page_number, page_number, top)
            page_items.append((top, 0, block))

    seen_tables: set[tuple[tuple[float, float, float, float], str]] = set()
    for table, bbox in zip(tables, table_bboxes, strict=True):
        content = _markdown_table(table.extract() or [])
        if not content:
            continue
        identity = (bbox, content)
        if identity in seen_tables:
            continue
        seen_tables.add(identity)
        block = ExtractedBlock("table", content, page_number, page_number, bbox[1])
        page_items.append((bbox[1], 1, block))

    page_items.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in page_items]


def extract_pdf(path: str | Path, min_text_ratio: Decimal = MIN_TEXT_RATIO) -> ExtractionResult:
    """Extract readable PDFs; scanned or mostly scanned files are returned as needs_ocr."""
    pdf_path = Path(path)
    if not min_text_ratio.is_finite() or not Decimal("0") <= min_text_ratio <= Decimal("1"):
        raise ValueError("min_text_ratio must be between 0 and 1")

    try:
        with pdfplumber.open(pdf_path) as pdf:
            page_count = len(pdf.pages)
            if page_count == 0:
                raise PdfExtractionError(f"PDF has no pages: {pdf_path}")
            readable_pages = sum(bool((page.extract_text() or "").strip()) for page in pdf.pages)
            ratio = Decimal(readable_pages) / Decimal(page_count)
            if ratio < min_text_ratio:
                return ExtractionResult("needs_ocr", ratio, page_count, ())

            blocks: list[ExtractedBlock] = []
            for page_number, page in enumerate(pdf.pages, start=1):
                blocks.extend(_page_blocks(page, page_number))
    except PdfExtractionError:
        raise
    except Exception as exc:
        raise PdfExtractionError(f"Could not extract PDF {pdf_path}: {exc}") from exc

    return ExtractionResult("ready", ratio, page_count, tuple(blocks))


def text_ratio(path: str | Path) -> Decimal:
    """Return the fraction of pages containing extractable text, from 0 to 1."""
    pdf_path = Path(path)
    try:
        with pdfplumber.open(pdf_path) as pdf:
            page_count = len(pdf.pages)
            if page_count == 0:
                return Decimal("0")
            readable_pages = sum(bool((page.extract_text() or "").strip()) for page in pdf.pages)
            return Decimal(readable_pages) / Decimal(page_count)
    except Exception as exc:
        raise PdfExtractionError(f"Could not inspect PDF {pdf_path}: {exc}") from exc
