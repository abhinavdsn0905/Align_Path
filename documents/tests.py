"""Focused tests for document text extraction and input validation."""

from io import BytesIO
from zipfile import ZipFile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase

from .services import (
    EmptyDocumentError,
    InvalidDocumentError,
    UnreadableDocumentError,
    UnsupportedFileTypeError,
    extract_document_text,
)


def make_small_pdf(text="Sample PDF text"):
    """Build a tiny one-page PDF fixture without an extra test dependency."""
    escaped_text = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    if escaped_text:
        page_commands = f"BT /F1 12 Tf 72 720 Td ({escaped_text}) Tj ET"
    else:
        page_commands = "BT ET"
    stream = page_commands.encode("ascii")

    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n"
        + stream
        + b"\nendstream",
    ]

    pdf_parts = [b"%PDF-1.4\n"]
    object_offsets = [0]
    for object_number, object_body in enumerate(objects, start=1):
        object_offsets.append(sum(map(len, pdf_parts)))
        pdf_parts.append(
            f"{object_number} 0 obj\n".encode("ascii")
            + object_body
            + b"\nendobj\n"
        )

    cross_reference_offset = sum(map(len, pdf_parts))
    pdf_parts.append(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    pdf_parts.append(b"0000000000 65535 f \n")
    for offset in object_offsets[1:]:
        pdf_parts.append(f"{offset:010d} 00000 n \n".encode("ascii"))
    pdf_parts.append(
        f"trailer\n<< /Root 1 0 R /Size {len(objects) + 1} >>\n"
        f"startxref\n{cross_reference_offset}\n%%EOF\n".encode("ascii")
    )
    return b"".join(pdf_parts)


def make_docx():
    """Build a small DOCX fixture in memory."""
    buffer = BytesIO()
    document_xml = b'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    <w:p><w:r><w:t>Sample DOCX paragraph</w:t></w:r></w:p>
    <w:tbl><w:tr><w:tc><w:p><w:r><w:t>Sample DOCX table text</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
    <w:sectPr/>
  </w:body>
</w:document>'''
    content_types_xml = b'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>'''
    with ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", content_types_xml)
        archive.writestr("word/document.xml", document_xml)
    return buffer.getvalue()


def make_incomplete_docx():
    """Build a ZIP file that lacks the required Word document part."""
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", b"<Types/>")
    return buffer.getvalue()


class ExtractDocumentTextTests(SimpleTestCase):
    def test_extracts_pdf_text(self):
        uploaded_file = SimpleUploadedFile("sample.PDF", make_small_pdf())

        text = extract_document_text(uploaded_file)

        self.assertIn("Sample PDF text", text)

    def test_extracts_docx_paragraph_and_table_text(self):
        uploaded_file = SimpleUploadedFile("sample.docx", make_docx())

        text = extract_document_text(uploaded_file)

        self.assertIn("Sample DOCX paragraph", text)
        self.assertIn("Sample DOCX table text", text)

    def test_rejects_unsupported_file_type(self):
        uploaded_file = SimpleUploadedFile("resume.txt", b"Some text")

        with self.assertRaisesRegex(UnsupportedFileTypeError, "PDF.*docx"):
            extract_document_text(uploaded_file)

    def test_rejects_empty_file(self):
        uploaded_file = SimpleUploadedFile("empty.pdf", b"")

        with self.assertRaisesRegex(EmptyDocumentError, "empty"):
            extract_document_text(uploaded_file)

    def test_rejects_invalid_pdf(self):
        uploaded_file = SimpleUploadedFile("broken.pdf", b"not a PDF")

        with self.assertRaisesRegex(InvalidDocumentError, "valid PDF"):
            extract_document_text(uploaded_file)

    def test_rejects_invalid_docx(self):
        uploaded_file = SimpleUploadedFile("broken.docx", b"not a DOCX")

        with self.assertRaisesRegex(InvalidDocumentError, "valid DOCX"):
            extract_document_text(uploaded_file)

    def test_rejects_zip_without_docx_document_part(self):
        uploaded_file = SimpleUploadedFile("incomplete.docx", make_incomplete_docx())

        with self.assertRaisesRegex(InvalidDocumentError, "valid DOCX"):
            extract_document_text(uploaded_file)

    def test_reports_valid_pdf_without_extractable_text(self):
        uploaded_file = SimpleUploadedFile("blank.pdf", make_small_pdf(text=""))

        with self.assertRaisesRegex(UnreadableDocumentError, "No readable text"):
            extract_document_text(uploaded_file)

    def test_restores_original_file_position(self):
        uploaded_file = SimpleUploadedFile("sample.pdf", make_small_pdf())
        uploaded_file.seek(10)

        extract_document_text(uploaded_file)

        self.assertEqual(uploaded_file.tell(), 10)
