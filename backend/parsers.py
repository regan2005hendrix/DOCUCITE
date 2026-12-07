"""Format-aware extraction. Chunk locations refer to the original file."""
from __future__ import annotations

import csv
import io
import math
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from docx import Document
from openpyxl import load_workbook
from pypdf import PdfReader, PdfWriter

SUPPORTED = {"pdf", "xlsx", "xls", "csv", "docx", "txt", "md"}


@dataclass
class Chunk:
    content: str
    location_label: str
    metadata: dict


def decode_text(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def windows(text: str, size: int = 1500, overlap: int = 150):
    text = re.sub(r"[ \t]+", " ", text).strip()
    if not text:
        return
    step = size - overlap
    for start in range(0, len(text), step):
        part = text[start : start + size].strip()
        if part:
            yield part
        if start + size >= len(text):
            break


def chunk_table_rows(
    rows: Iterable[tuple[int, str]],
    max_rows: int,
    label_prefix: str = "",
    extra_meta: dict | None = None,
    max_chars: int = 1500,
) -> list[Chunk]:
    out: list[Chunk] = []
    group: list[str] = []
    group_chars = 0
    start = 0
    last_row = 0

    def flush():
        if not group:
            return
        if start == last_row:
            label = f"{label_prefix}Row {start}"
            meta = {**(extra_meta or {}), "row_number": start, "row_start": start, "row_end": last_row}
        else:
            label = f"{label_prefix}Rows {start}-{last_row}"
            meta = {**(extra_meta or {}), "row_start": start, "row_end": last_row}
        joined = "\n".join(group)
        if len(joined) <= max_chars:
            out.append(Chunk(joined, label, meta))
        else:
            for part in windows(joined, size=max_chars):
                out.append(Chunk(part, label, meta))

    for row_number, line in rows:
        extra = len(line) + (1 if group else 0)
        if group and (len(group) >= max_rows or group_chars + extra > max_chars):
            flush()
            group = []
            group_chars = 0
        if not group:
            start = row_number
        group.append(line)
        group_chars += len(line) + (1 if len(group) > 1 else 0)
        last_row = row_number
    flush()
    return out


def _tabular_batch_size(total_rows: int, cap: int) -> int:
    # Keep typical spreadsheets well under Gemini Free Tier's 100-item/min embed limit;
    # records.prepare_sources() splits multi-row chunks back into individual rows.
    if total_rows <= 20:
        return 1
    if total_rows <= 250:
        return min(cap, 5)
    if total_rows <= 600:
        return min(cap, 10)
    return max(min(cap, 15), math.ceil(total_rows / 100))


def _compact_chunks(chunks: list[Chunk], target_max_chars: int = 5500) -> list[Chunk]:
    """Coalesce consecutive small chunks on very large documents while keeping embedding size safe."""
    compacted: list[Chunk] = []
    buf: list[Chunk] = []
    buf_len = 0

    def flush():
        if not buf:
            return
        if len(buf) == 1:
            compacted.append(buf[0])
            return
        first_loc = buf[0].location_label
        last_loc = buf[-1].location_label
        label = first_loc if first_loc == last_loc else f"{first_loc} – {last_loc}"
        merged_meta = dict(buf[0].metadata)
        if "page_number" in buf[-1].metadata and "page_number" in buf[0].metadata:
            merged_meta["page_end"] = buf[-1].metadata["page_number"]
        if "row_end" in buf[-1].metadata:
            merged_meta["row_end"] = buf[-1].metadata["row_end"]
        compacted.append(Chunk("\n\n".join(c.content for c in buf), label, merged_meta))

    for chunk in chunks:
        extra = len(chunk.content) + (2 if buf else 0)
        if buf and buf_len + extra > target_max_chars:
            flush()
            buf = []
            buf_len = 0
        buf.append(chunk)
        buf_len += len(chunk.content) + (2 if len(buf) > 1 else 0)
    flush()
    return compacted


VISION_PAGE_LIMIT = 25


def _extract_pdf_with_vision(ai, reader: PdfReader, data: bytes) -> list[Chunk]:
    from google.genai import types

    pdf_bytes = data
    if len(reader.pages) > VISION_PAGE_LIMIT:
        writer = PdfWriter()
        for page in reader.pages[:VISION_PAGE_LIMIT]:
            writer.add_page(page)
        buf = io.BytesIO()
        writer.write(buf)
        pdf_bytes = buf.getvalue()

    prompt = (
        "Extract all readable text, headings, and tables from this PDF accurately. "
        "Prefix each page with [[PAGE N]] (where N is the 1-based page number). "
        "Format tables cleanly as `Header = Value | ...` rows or Markdown tables so nothing is lost. "
        "Do not summarize or invent text."
    )
    primary = os.getenv("GEMINI_CHAT_MODEL", "gemini-3-flash-preview")
    result = None
    for model in dict.fromkeys((primary, "gemini-3-flash-preview", "gemini-3.5-flash-lite", "gemini-3.6-flash", "gemini-3.5-flash")):
        try:
            result = ai.models.generate_content(
                model=model,
                contents=[
                    types.Part.from_bytes(data=pdf_bytes, mime_type="application/pdf"),
                    prompt,
                ],
                config=types.GenerateContentConfig(temperature=0),
            )
            break
        except Exception:
            continue
    raw_text = (getattr(result, "text", None) or "").strip()
    if not raw_text:
        return []

    out: list[Chunk] = []
    page_blocks = re.split(r"\[\[PAGE\s+(\d+)\]\]", raw_text)
    if len(page_blocks) >= 3:
        for idx in range(1, len(page_blocks), 2):
            page_num = int(page_blocks[idx])
            body = page_blocks[idx + 1] if idx + 1 < len(page_blocks) else ""
            for part in windows(body):
                out.append(Chunk(part, f"Page {page_num}", {"page_number": page_num, "ocr": True}))
    else:
        for part in windows(raw_text):
            out.append(Chunk(part, "Page 1 (Vision OCR)", {"page_number": 1, "ocr": True}))
    return out


def parse_file(name: str, data: bytes, ai=None) -> list[Chunk]:
    ext = Path(name).suffix.lower().lstrip(".")
    if ext not in SUPPORTED:
        raise ValueError("Unsupported format. Use PDF, Excel, CSV, Word, TXT, or Markdown.")
    chunks: list[Chunk] = []
    if ext == "pdf":
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ValueError("Password-protected PDFs are not supported.")
        page_texts = [(page_number, (page.extract_text() or "").strip()) for page_number, page in enumerate(reader.pages, 1)]
        has_scanned_pages = any(len(txt) < 25 for _, txt in page_texts)
        for page_number, txt in page_texts:
            for part in windows(txt):
                chunks.append(Chunk(part, f"Page {page_number}", {"page_number": page_number}))
        if ai is not None and (not chunks or (has_scanned_pages and len(reader.pages) <= VISION_PAGE_LIMIT)):
            vision_chunks = _extract_pdf_with_vision(ai, reader, data)
            if vision_chunks:
                chunks = vision_chunks
    elif ext in {"xlsx", "xls"}:
        book = None
        try:
            if ext == "xls":
                import xlrd

                wb = xlrd.open_workbook(file_contents=data)
                sheets = [(sheet.name, ([cell.value for cell in row] for row in sheet.get_rows())) for sheet in wb.sheets()]
            else:
                book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
                sheets = [(sheet.title, sheet.iter_rows(values_only=True)) for sheet in book.worksheets]
            sheet_rows: list[tuple[str, list[tuple[int, str]]]] = []
            for sheet_name, rows in sheets:
                iterator = iter(rows)
                try:
                    raw_headers = next(iterator)
                except StopIteration:
                    continue
                headers = [
                    str(x).strip() if x is not None and str(x).strip() else f"Column {i+1}"
                    for i, x in enumerate(raw_headers)
                ]
                formatted = []
                for row_number, row in enumerate(iterator, 2):
                    values = [
                        f"{headers[i] if i < len(headers) else f'Column {i+1}'} = {value}"
                        for i, value in enumerate(row)
                        if value is not None and str(value).strip()
                    ]
                    if values:
                        formatted.append((row_number, f"Row {row_number}: " + " | ".join(values)))
                if formatted:
                    sheet_rows.append((sheet_name, formatted))
            total = sum(len(rows) for _, rows in sheet_rows)
            batch_size = _tabular_batch_size(total, 15)
            row_max_chars = 5000 if total > 600 else 1500
            for sheet_name, formatted in sheet_rows:
                chunks.extend(
                    chunk_table_rows(
                        formatted,
                        max_rows=batch_size,
                        label_prefix=f"{sheet_name}, ",
                        extra_meta={"sheet_name": sheet_name},
                        max_chars=row_max_chars,
                    )
                )
        finally:
            if book is not None:
                book.close()
    elif ext == "csv":
        reader = csv.DictReader(io.StringIO(decode_text(data)))
        formatted = []
        for row_number, row in enumerate(reader, 2):
            values = [f"{key} = {value}" for key, value in row.items() if key and value and value.strip()]
            if values:
                formatted.append((row_number, f"Row {row_number}: " + " | ".join(values)))
        batch_size = _tabular_batch_size(len(formatted), 25)
        row_max_chars = 5000 if len(formatted) > 600 else 1500
        chunks.extend(chunk_table_rows(formatted, max_rows=batch_size, max_chars=row_max_chars))
    elif ext == "docx":
        doc = Document(io.BytesIO(data))
        section = "Introduction"
        group: list[str] = []
        first = 1
        last = 0

        def flush_paras():
            if group:
                for part in windows("\n".join(group)):
                    chunks.append(
                        Chunk(
                            part,
                            f"{section}, Paragraphs {first}-{last}",
                            {"heading_title": section, "paragraph_start": first, "paragraph_end": last},
                        )
                    )

        for number, paragraph in enumerate(doc.paragraphs, 1):
            content = paragraph.text.strip()
            if not content:
                continue
            style_name = (paragraph.style.name if paragraph.style else "").lower()
            if style_name.startswith("heading"):
                flush_paras()
                group = []
                section = content
                continue
            if not group:
                first = number
            last = number
            group.append(content)
            if len(group) >= 4:
                flush_paras()
                group = []
        flush_paras()

        for table_idx, table in enumerate(doc.tables, 1):
            formatted = []
            for row_number, row in enumerate(table.rows, 1):
                cells = []
                seen = set()
                for cell in row.cells:
                    if cell._tc in seen:
                        continue
                    seen.add(cell._tc)
                    cell_text = re.sub(r"\s+", " ", cell.text).strip()
                    if cell_text:
                        cells.append(cell_text)
                if cells:
                    formatted.append((row_number, f"Row {row_number}: " + " | ".join(cells)))
            chunks.extend(
                chunk_table_rows(
                    formatted, max_rows=15, label_prefix=f"Table {table_idx}, ", extra_meta={"table_number": table_idx}
                )
            )
    else:
        content = decode_text(data)
        section = "Document"
        group: list[str] = []
        fence: str | None = None

        def flush_text():
            if group:
                for part in windows("\n".join(group)):
                    chunks.append(Chunk(part, section, {"section_header": section}))

        for line in content.splitlines():
            if ext == "md":
                fence_match = re.match(r"^\s*(`{3,}|~{3,})", line)
                if fence_match:
                    marker = fence_match.group(1)
                    if fence is None:
                        fence = marker[0]
                    elif marker[0] == fence:
                        fence = None
                    group.append(line)
                    continue
                if fence is None and re.match(r"^#{1,6}\s", line):
                    flush_text()
                    group = []
                    section = line.lstrip("# ").strip() or "Document"
                    continue
            group.append(line)
        flush_text()
    if not chunks:
        raise ValueError("No readable text found. Scanned PDFs require OCR, which is not enabled.")
    if len(chunks) > 400:
        chunks = _compact_chunks(chunks, target_max_chars=5500)
    return chunks
