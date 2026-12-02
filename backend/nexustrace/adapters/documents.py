"""Read documents in source order, preserving physical pages, table cells and sections."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path
from zipfile import BadZipFile

import pdfplumber
from docx import Document
from docx.opc.exceptions import PackageNotFoundError
from docx.table import Table
from docx.text.paragraph import Paragraph
from lxml.etree import XMLSyntaxError
from pdfplumber.utils import extract_text
from pdfplumber.utils.exceptions import MalformedPDFException, PdfminerException

from ..model import Issue, Record


def _walk(nodes):
    for node in nodes:
        yield node
        yield from _walk(node.get("children", ()))


def _pdf_structure(page):
    """Recover logical table cells from tagged PDF marked-content IDs."""
    chars_by_id = defaultdict(list)
    for char in page.chars:
        if char["mcid"] is not None:
            chars_by_id[char["mcid"]].append(char)

    def node_text(node):
        ids = dict.fromkeys(i for child in _walk([node]) for i in child.get("mcids", ()))
        return extract_text([ch for i in ids for ch in chars_by_id[i]])

    tables = []
    headings = []
    for node in _walk(page.structure_tree):
        if re.fullmatch(r"H[1-6]", node["type"]):
            headings.append({"level": int(node["type"][1]), "text": node_text(node)})
        elif node["type"] == "Table":
            rows = []
            for row in _walk(node.get("children", ())):
                if row["type"] == "TR":
                    rows.append([node_text(cell) for cell in row.get("children", ())
                                 if cell["type"] in ("TD", "TH")])
            if rows:
                tables.append(rows)
    if not page.pdf.doc.catalog.get("StructTreeRoot"):
        tables = page.extract_tables()
    return tables, headings


def _table_properties(tables):
    # These are printed labels in the source's document-control table.
    labels = {"Document ID", "Version", "Effective Date", "Classification",
              "Owner", "Document Owner", "Approved By"}
    for rows in tables:
        if rows and rows[0] and rows[0][0] == "Document ID":
            fields = {}
            for row in rows:
                for label, value in zip(row[::2], row[1::2]):
                    label = (label or "").replace("\n", " ")
                    if label in labels:
                        fields[label] = value
            return fields
    return {}


def _record(path, source_type, anchor, locator, text, metadata, timestamp_raw=None):
    source_id = f"{path.name}#{anchor}"
    fields = metadata.get("document_fields", {})
    doc_id = fields.get("Document ID")
    if timestamp_raw is None and fields.get("Effective Date"):
        timestamp_raw = fields["Effective Date"]
        metadata = {**metadata, "timestamp_field": "Effective Date"}
    return Record(source_type=source_type, source_id=source_id, locator=locator,
                  text=text, citation=f"[DOC: {source_id}]", metadata=metadata,
                  timestamp_raw=timestamp_raw,
                  entities=tuple(value for value in (path.name, doc_id) if value))


def _pdf(path, source_type):
    with pdfplumber.open(path) as pdf:
        fields = {}
        if not pdf.pages:
            raise ValueError("PDF contains no pages")
        for page in pdf.pages:
            locator = {"page": page.page_number}
            text = page.extract_text()
            if not text.strip():
                yield Issue(locator, "PDF page has no extractable text")
                continue
            tables, headings = _pdf_structure(page)
            if page.page_number == 1:
                fields = _table_properties(tables)
            metadata = {"format": "pdf", "pages": len(pdf.pages),
                        "pdf_metadata": pdf.metadata, "headings": headings,
                        "document_fields": fields, "tables": tables}
            yield _record(path, source_type, f"p{page.page_number}", locator, text, metadata)
            page.close()


def _docx_blocks(blocks):
    text = []
    tables = []
    for number, block in blocks:
        if isinstance(block, Paragraph):
            text.append(block.text)
        else:
            rows = [[cell.text for cell in row.cells] for row in block.rows]
            text.extend(" | ".join(row) for row in rows)
            tables.append({"block": number, "rows": rows})
    return "\n".join(text), tables


def _docx_heading(block):
    if isinstance(block, Paragraph):
        value = block.text.strip()
        if value and (block.style.name.startswith("Heading ") or
                      re.match(r"^\d+(?:\.\d+)*\.?\s+\S", value)):
            return value
    return None


def _docx(path, source_type):
    doc = Document(path)
    blocks = list(enumerate(doc.iter_inner_content(), 1))
    fields = _table_properties([[cell.text for cell in row.cells] for row in block.rows]
                               for _, block in blocks if isinstance(block, Table))
    props = doc.core_properties
    core = {}
    for key in ("author", "category", "comments", "content_status", "created", "identifier",
                "keywords", "language", "last_modified_by", "last_printed", "modified",
                "revision", "subject", "title", "version"):
        value = getattr(props, key)
        if value is not None and value != "":
            core[key] = value.isoformat() if hasattr(value, "isoformat") else value
    common = {"format": "docx", "document_fields": fields, "core_properties": core}
    starts = sorted({0, *(i for i, (_, b) in enumerate(blocks) if _docx_heading(b))})
    for start, end in zip(starts, starts[1:] + [len(blocks)]):
        group = blocks[start:end]
        text, tables = _docx_blocks(group)
        if text.strip():
            locator = {"part": "word/document.xml", "block_start": start + 1, "block_end": end}
            metadata = {**common, "heading": _docx_heading(group[0][1]), "tables": tables}
            yield _record(path, source_type, f"b{start + 1}-{end}", locator, text, metadata)

    seen = set()
    for section in doc.sections:
        for name in ("header", "first_page_header", "even_page_header",
                     "footer", "first_page_footer", "even_page_footer"):
            part = getattr(section, name)
            if part.is_linked_to_previous:
                continue
            filename = str(part.part.partname).lstrip("/")
            if filename in seen:
                continue
            seen.add(filename)
            text, tables = _docx_blocks(enumerate(part.iter_inner_content(), 1))
            if text.strip():
                yield _record(path, source_type, filename, {"part": filename}, text,
                              {**common, "tables": tables})


def _text_sections(lines, markdown):
    start, heading, fence = 0, None, None
    for index, line in enumerate(lines):
        value = line.rstrip("\r\n")
        if markdown:
            fence_match = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", value)
            if fence:
                if fence_match and fence_match[1].startswith(fence) and not fence_match[2].strip():
                    fence = None
                continue
            if fence_match:
                fence = fence_match[1]
                continue
            match = re.match(r"^ {0,3}#{1,6}\s+(.+)", value)
            next_heading = match[1].strip() if match else None
        else:
            numbered = re.match(r"^\d+\.\s+\S", value)
            release = value.startswith("RELEASE ")
            banner = (value.isupper() and 0 < index < len(lines) - 1
                      and lines[index - 1].strip().startswith("----")
                      and lines[index + 1].strip().startswith("----"))
            next_heading = value if numbered or release or banner else None
        if next_heading:
            if index > start:
                yield start, index, heading
            start, heading = index, next_heading
    if start < len(lines):
        yield start, len(lines), heading


def _text(path, source_type):
    with path.open(encoding="utf-8-sig", newline="") as f:
        lines = f.readlines()
    markdown = path.suffix.lower() == ".md"
    fields = {}
    timestamp_info = {}
    for line in lines:
        clean = line.strip().replace("**", "")
        label, sep, value = clean.partition(":")
        if sep and label.strip() in ("Document ID", "Version", "Effective Date",
                                    "Owner", "Approved By", "Audience", "Scope", "Custodian"):
            fields.setdefault(label.strip(), value.strip())
        if source_type == "attachment" and label.strip() in ("Timestamp (UTC)", "Date (UTC)"):
            timestamp_info = {"timestamp_field": label.strip(), "value": value.strip()}
    for start, end, heading in _text_sections(lines, markdown):
        text = "".join(lines[start:end])
        if text.strip():
            locator = {"line_start": start + 1, "line_end": end}
            metadata = {"format": "markdown" if markdown else "text", "heading": heading,
                        "document_fields": fields}
            timestamp = timestamp_info.get("value")
            if timestamp:
                metadata["timestamp_field"] = timestamp_info["timestamp_field"]
            elif not markdown:
                event_date = re.search(r"^Date \(UTC\)\s*:\s*([^\r\n]+)", text, re.MULTILINE)
                if event_date:
                    timestamp = event_date[1].strip()
                    metadata["timestamp_field"] = "Date (UTC)"
            yield _record(path, source_type, f"L{start + 1}-L{end}", locator, text,
                          metadata, timestamp)


def parse(root: Path, relative: str) -> Iterator[Record | Issue]:
    path = root / relative
    source_type = "document"
    if relative == "README.md":
        source_type = "dataset_readme"
    elif relative.startswith("emails/attachments/"):
        source_type = "attachment"
    suffix = path.suffix.lower()
    readers = {".pdf": _pdf, ".docx": _docx, ".md": _text, ".txt": _text}
    if suffix not in readers:
        raise ValueError(f"Unsupported document format {suffix!r}")
    found = False
    try:
        for record in readers[suffix](path, source_type):
            found = True
            yield record
    except (MalformedPDFException, PdfminerException, BadZipFile, PackageNotFoundError, XMLSyntaxError) as exc:
        raise ValueError(f"Unreadable {suffix} document: {exc}") from exc
    if not found:
        raise ValueError("Document contains no extractable text")
