import io
import sys
from pathlib import Path

from docx import Document
from openpyxl import Workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import parsers


def test_csv_decodes_windows_1252_bytes():
    raw = "Item,Price,Note\nCafé,£12,Crème—brûlée\n".encode("cp1252")
    chunks = parsers.parse_file("menu.csv", raw)
    assert len(chunks) == 1
    assert "Café" in chunks[0].content
    assert "£12" in chunks[0].content


def test_csv_splits_oversized_text_rows_under_char_limit():
    lines = ["id,description"]
    for i in range(1, 21):
        lines.append(f"{i}," + ("x" * 250))
    raw = ("\n".join(lines) + "\n").encode("utf-8")

    chunks = parsers.parse_file("long.csv", raw)

    assert len(chunks) >= 3
    assert all(len(c.content) <= 1600 for c in chunks)


def test_xlsx_row_end_ignores_trailing_blank_rows():
    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    ws.append(["Name", "Value"])
    ws.append(["Alpha", 42])
    for _ in range(8):
        ws.append([None, None])
    buf = io.BytesIO()
    wb.save(buf)

    chunks = parsers.parse_file("trailing.xlsx", buf.getvalue())

    assert len(chunks) == 1
    assert chunks[0].location_label == "Sheet1, Row 2"
    assert chunks[0].metadata["row_end"] == 2


def test_docx_extracts_tables_and_handles_missing_style():
    doc = Document()
    p = doc.add_paragraph("Plain text without style")
    p.style = None
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Item"
    table.cell(0, 1).text = "Amount"
    table.cell(1, 0).text = "Widget"
    table.cell(1, 1).text = "$50"
    buf = io.BytesIO()
    doc.save(buf)

    chunks = parsers.parse_file("invoice.docx", buf.getvalue())

    combined = "\n".join(c.content for c in chunks)
    assert "Plain text without style" in combined
    assert "Widget" in combined
    assert "$50" in combined


def test_docx_paragraph_end_ignores_trailing_blank_paragraphs():
    doc = Document()
    doc.add_heading("Summary", level=1)
    doc.add_paragraph("Only real paragraph.")
    doc.add_paragraph("")
    doc.add_paragraph("   ")
    doc.add_paragraph("")
    buf = io.BytesIO()
    doc.save(buf)

    chunks = parsers.parse_file("blanks.docx", buf.getvalue())

    assert len(chunks) == 1
    assert chunks[0].location_label == "Summary, Paragraphs 2-2"
    assert chunks[0].metadata["paragraph_end"] == 2


def test_markdown_ignores_hash_comments_inside_code_fences():
    md = (
        "# Setup\n"
        "Run the script below:\n"
        "```bash\n"
        "# not a heading\n"
        "echo hello\n"
        "```\n"
    ).encode("utf-8")

    chunks = parsers.parse_file("guide.md", md)

    assert len(chunks) == 1
    assert chunks[0].location_label == "Setup"
    assert "# not a heading" in chunks[0].content


def test_xlsx_chunks_small_sheet_row_by_row_with_row_metadata():
    wb = Workbook()
    ws = wb.active
    ws.title = "Car Sales"
    ws.append(["Customer Name", "Car Name"])
    ws.append(["Rohan", "Mahindra Thar"])
    ws.append(["Jonathan", "Tata Nexon"])
    buf = io.BytesIO()
    wb.save(buf)

    chunks = parsers.parse_file("cars.xlsx", buf.getvalue())

    assert len(chunks) == 2
    assert chunks[0].location_label == "Car Sales, Row 2"
    assert chunks[0].metadata["row_number"] == 2
    assert chunks[1].location_label == "Car Sales, Row 3"
    assert chunks[1].metadata["row_number"] == 3


def test_xlsx_100_rows_groups_under_free_tier_embed_limit():
    wb = Workbook()
    ws = wb.active
    ws.title = "Car Sales"
    ws.append(["Customer Name", "Car Name", "Sales Location"])
    for i in range(100):
        ws.append([f"Customer {i}", "Mahindra Thar", "Mumbai"])
    buf = io.BytesIO()
    wb.save(buf)

    chunks = parsers.parse_file("Car_Sales_100.xlsx", buf.getvalue())

    assert len(chunks) <= 25
    assert chunks[0].metadata["sheet_name"] == "Car Sales"
    assert chunks[0].metadata["row_start"] == 2
    assert chunks[-1].metadata["row_end"] == 101


def test_large_text_document_compacts_below_chunk_limit():
    # ~1,300 raw 1500-char windows should compact cleanly well below 1,200/3,000 chunks.
    para = "Section body text about policy compliance and archival requirements. " * 25
    large_txt = ("\n\n".join(f"Paragraph {i}: {para}" for i in range(1100))).encode("utf-8")

    chunks = parsers.parse_file("handbook.txt", large_txt)

    assert 100 <= len(chunks) <= 500
    assert all(len(c.content) <= 5600 for c in chunks)


def test_scanned_pdf_uses_gemini_vision_fallback():
    from types import SimpleNamespace
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    buf = io.BytesIO()
    writer.write(buf)
    blank_pdf = buf.getvalue()

    class FakeVisionAI:
        class Models:
            def generate_content(self, model, contents, config):
                return SimpleNamespace(text="[[PAGE 1]]\nVendor = Kirana Mart | Total = 4500 INR")

        models = Models()

    chunks = parsers.parse_file("scanned_invoice.pdf", blank_pdf, ai=FakeVisionAI())
    assert len(chunks) == 1
    assert chunks[0].location_label == "Page 1"
    assert chunks[0].metadata["ocr"] is True
    assert "4500 INR" in chunks[0].content
