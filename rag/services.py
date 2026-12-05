
from pathlib import Path

from pypdf import PdfReader


class DocumentProcessingError(Exception):
    pass


def extract_text_from_pdf(file_path):
    try:
        reader = PdfReader(file_path)

        extracted_pages = []

        for page_number, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""

            if text.strip():
                extracted_pages.append(
                    f"\n[Page {page_number}]\n{text}"
                )

        extracted_text = "\n".join(extracted_pages).strip()

        if not extracted_text:
            raise DocumentProcessingError(
                "No readable text found in this PDF."
            )

        return extracted_text

    except DocumentProcessingError:
        raise

    except Exception as error:
        raise DocumentProcessingError(
            f"Unable to read PDF: {error}"
        )


def extract_text_from_txt(file_path):
    try:
        path = Path(file_path)

        extracted_text = path.read_text(
            encoding="utf-8",
            errors="replace"
        ).strip()

        if not extracted_text:
            raise DocumentProcessingError(
                "The TXT file is empty."
            )

        return extracted_text

    except DocumentProcessingError:
        raise

    except Exception as error:
        raise DocumentProcessingError(
            f"Unable to read TXT file: {error}"
        )


def extract_document_text(file_path):
    extension = Path(file_path).suffix.lower()

    if extension == ".pdf":
        return extract_text_from_pdf(file_path)

    if extension == ".txt":
        return extract_text_from_txt(file_path)

    raise DocumentProcessingError(
        "Only PDF and TXT documents are supported."
    )


def split_text_into_chunks(
    text,
    chunk_size=1000,
    chunk_overlap=200
):
    if not text or not text.strip():
        raise DocumentProcessingError(
            "Cannot create chunks from empty text."
        )

    if chunk_size <= 0:
        raise ValueError("Chunk size must be greater than zero.")

    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError(
            "Chunk overlap must be smaller than chunk size."
        )

    text = text.strip()

    chunks = []
    start = 0
    text_length = len(text)

    while start < text_length:
        end = min(start + chunk_size, text_length)

        if end < text_length:
            boundary = text.rfind(" ", start, end)

            if boundary > start:
                end = boundary

        chunk = text[start:end].strip()

        if chunk:
            chunks.append(chunk)

        if end >= text_length:
            break

        start = max(end - chunk_overlap, start + 1)

    return chunks
