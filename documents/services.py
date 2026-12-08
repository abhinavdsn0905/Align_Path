"""Extract readable text from uploaded PDF and DOCX files in memory."""

from io import BytesIO
from pathlib import PurePath
from zipfile import ZipFile, is_zipfile

import docx2txt
from pypdf import PdfReader


class DocumentProcessingError(ValueError):
    """Base class for expected document validation and extraction errors."""


class UnsupportedFileTypeError(DocumentProcessingError):
    """Raised when the filename does not have a supported extension."""


class EmptyDocumentError(DocumentProcessingError):
    """Raised when a supported upload contains no bytes."""


class InvalidDocumentError(DocumentProcessingError):
    """Raised when a file does not have the expected PDF or DOCX structure."""


class UnreadableDocumentError(DocumentProcessingError):
    """Raised when a valid-looking document has no usable text or cannot be read."""


def extract_document_text(uploaded_file, filename=None):
    """Return extracted text without saving or closing the uploaded file.

    ``uploaded_file`` can be a Django UploadedFile or another seekable binary
    file object. Its original read position is restored before this function
    returns. The filename can be supplied explicitly or read from ``.name``.
    """
    document_name = filename or getattr(uploaded_file, "name", "")
    if not isinstance(document_name, str):
        raise UnsupportedFileTypeError(
            "Unsupported file type. Upload a PDF (.pdf) or Word document (.docx)."
        )
    extension = PurePath(document_name).suffix.lower()

    if extension not in {".pdf", ".docx"}:
        raise UnsupportedFileTypeError(
            "Unsupported file type. Upload a PDF (.pdf) or Word document (.docx)."
        )

    file_bytes = _read_uploaded_file(uploaded_file)
    if not file_bytes:
        raise EmptyDocumentError("The uploaded document is empty.")

    if extension == ".pdf":
        extracted_text = _extract_pdf_text(file_bytes)
    else:
        extracted_text = _extract_docx_text(file_bytes)

    if not extracted_text.strip():
        raise UnreadableDocumentError(
            "No readable text was found. The document may be blank or, for a PDF, scanned."
        )

    return extracted_text.strip()


def _read_uploaded_file(uploaded_file):
    """Read a seekable file-like object and restore its original position."""
    if not hasattr(uploaded_file, "read") or not hasattr(uploaded_file, "seek"):
        raise UnreadableDocumentError("The uploaded file could not be read.")

    try:
        original_position = uploaded_file.tell()
        uploaded_file.seek(0)
        file_bytes = uploaded_file.read()
    except Exception as exc:
        raise UnreadableDocumentError("The uploaded file could not be read.") from exc
    finally:
        try:
            uploaded_file.seek(original_position)
        except (UnboundLocalError, OSError, ValueError):
            # A read failure should keep its original, clearer error message.
            pass

    if not isinstance(file_bytes, bytes):
        raise UnreadableDocumentError("The uploaded file must be opened in binary mode.")
    return file_bytes


def _extract_pdf_text(file_bytes):
    """Extract text from PDF pages using pypdf."""
    if b"%PDF-" not in file_bytes[:1024]:
        raise InvalidDocumentError("The file is not a valid PDF document.")

    try:
        reader = PdfReader(BytesIO(file_bytes), strict=False)
        if reader.is_encrypted:
            raise UnreadableDocumentError(
                "This PDF is password-protected and cannot be read."
            )
        page_text = [page.extract_text() or "" for page in reader.pages]
    except DocumentProcessingError:
        raise
    except Exception as exc:
        raise InvalidDocumentError(
            "The PDF could not be opened. It may be damaged or incomplete."
        ) from exc

    return "\n".join(page_text)


def _extract_docx_text(file_bytes):
    """Extract document text, including common tables and header/footer text."""
    if not is_zipfile(BytesIO(file_bytes)):
        raise InvalidDocumentError("The file is not a valid DOCX document.")

    try:
        with ZipFile(BytesIO(file_bytes)) as archive:
            required_parts = {"[Content_Types].xml", "word/document.xml"}
            if not required_parts.issubset(set(archive.namelist())):
                raise InvalidDocumentError("The file is not a valid DOCX document.")
            if archive.testzip() is not None:
                raise InvalidDocumentError("The DOCX document is damaged.")

        extracted_text = docx2txt.process(BytesIO(file_bytes))
    except DocumentProcessingError:
        raise
    except Exception as exc:
        raise InvalidDocumentError(
            "The DOCX could not be opened. It may be damaged or incomplete."
        ) from exc

    return extracted_text
