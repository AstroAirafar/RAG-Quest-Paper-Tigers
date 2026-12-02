import tempfile
import unittest
from pathlib import Path

from docx import Document

from backend.nexustrace.adapters.documents import parse
from backend.nexustrace.model import Issue


def write_pdf(path, pages):
    """Small uncompressed PDF fixture with a real xref table and a Type 1 font."""
    kids = " ".join(f"{4 + 2 * n} 0 R" for n in range(len(pages)))
    objects = ["<< /Type /Catalog /Pages 2 0 R >>",
               f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>",
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for n, content in enumerate(pages):
        objects.append(f"<< /Type /Page /Parent 2 0 R /Contents {5 + 2*n} 0 R "
                       "/MediaBox [0 0 400 400] /Resources << /Font << /F1 3 0 R >> >> >>")
        objects.append(f"<< /Length {len(content)} >>\nstream\n{content}\nendstream")
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for n, obj in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf.extend(f"{n} 0 obj\n{obj}\nendobj\n".encode("ascii"))
    xref = len(pdf)
    pdf.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("ascii"))
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    pdf.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\n"
               f"startxref\n{xref}\n%%EOF\n".encode("ascii"))
    path.write_bytes(pdf)


class DocumentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "documents").mkdir()

    def test_pdf_page_table_and_blank_page(self):
        grid = " ".join([f"{x} 100 m {x} 160 l S" for x in (10, 110, 210)]
                        + [f"10 {y} m 210 {y} l S" for y in (100, 130, 160)])
        grid += " BT /F1 10 Tf 15 142 Td (Team) Tj 100 0 Td (Count) Tj ET"
        grid += " BT /F1 10 Tf 15 112 Td (Audit) Tj 100 0 Td (13) Tj ET"
        rel = "documents/sample.pdf"
        write_pdf(self.root / rel, [grid, "BT /F1 12 Tf 20 300 Td (Second page) Tj ET", ""])
        one, two, blank = parse(self.root, rel)
        self.assertEqual(one.locator, {"page": 1})
        self.assertEqual(one.metadata["tables"], [[["Team", "Count"], ["Audit", "13"]]])
        self.assertEqual(two.citation, "[DOC: sample.pdf#p2]")
        self.assertIn("Second page", two.text)
        self.assertIsInstance(blank, Issue)
        self.assertEqual(blank.locator, {"page": 3})

    def test_docx_numbered_sections_native_tables_headers_and_footers(self):
        rel = "documents/terms.docx"
        doc = Document()
        doc.add_paragraph("Terms of service")
        doc.add_paragraph("1. Escalation")
        table = doc.add_table(rows=2, cols=2)
        for row, values in zip(table.rows, [("Component", "State"), ("Storage", "Frozen")]):
            for cell, value in zip(row.cells, values):
                cell.text = value
        doc.add_heading("Review", level=1)
        doc.sections[0].header.paragraphs[0].text = "Handbook"
        doc.sections[0].footer.paragraphs[0].text = "Approved copy"
        doc.save(self.root / rel)
        units = list(parse(self.root, rel))
        section = units[1]
        self.assertEqual(section.locator, {"part": "word/document.xml",
                                         "block_start": 2, "block_end": 3})
        self.assertEqual(section.metadata["tables"][0]["rows"][1], ["Storage", "Frozen"])
        self.assertEqual(section.text.splitlines()[-1], "Storage | Frozen")
        self.assertEqual([row.text for row in units[-2:]], ["Handbook", "Approved copy"])
        self.assertEqual(list(parse(self.root, rel)), units)

    def test_markdown_headings_fences_and_original_crlf_lines(self):
        rel = "README.md"
        data = "# Overview\r\n```txt\r\n# literal\r\n```\r\n## Record\r\n| A | B |\r\n"
        (self.root / rel).write_bytes(data.encode())
        first, second = parse(self.root, rel)
        self.assertEqual(first.source_type, "dataset_readme")
        self.assertEqual(first.locator, {"line_start": 1, "line_end": 4})
        self.assertEqual(first.text + second.text, data)
        self.assertEqual(second.metadata["heading"], "Record")

    def test_attachment_timestamp_filename_and_numbered_sections(self):
        rel = "emails/attachments/notice.txt"
        path = self.root / rel
        path.parent.mkdir(parents=True)
        path.write_text("Date (UTC) : 2026-07-02T04:11:10Z\n1. FACTS\nDesk | Alert\n")
        intro, body = parse(self.root, rel)
        self.assertEqual(body.source_type, "attachment")
        self.assertEqual(body.timestamp_raw, intro.timestamp_raw)
        self.assertEqual(body.timestamp_raw, "2026-07-02T04:11:10Z")
        self.assertEqual(body.locator, {"line_start": 2, "line_end": 3})
        self.assertIn("notice.txt", body.entities)

    def test_malformed_or_empty_document_rejected(self):
        for suffix, data in [("txt", b""), ("md", b"\xff"), ("docx", b"broken"),
                             ("pdf", b"bad pdf")]:
            rel = f"documents/bad.{suffix}"
            with self.subTest(suffix=suffix):
                (self.root / rel).write_bytes(data)
                with self.assertRaises(ValueError):
                    list(parse(self.root, rel))
