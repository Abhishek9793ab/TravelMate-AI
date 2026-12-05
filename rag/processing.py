
import logging

from django.db import transaction

from .models import RAGDocument
from .services import (
    extract_document_text,
    split_text_into_chunks,
)
from .vector_store import (
    add_document_chunks,
    delete_document_chunks,
)


logger = logging.getLogger(__name__)


def process_document(document_id):
    """
    Complete document processing pipeline:
    1. Read uploaded document.
    2. Extract text.
    3. Split text into chunks.
    4. Generate embeddings.
    5. Store vectors in ChromaDB.
    6. Update document status.
    """

    document = RAGDocument.objects.get(
        document_id=document_id
    )

    try:
        document.processing_status = "PROCESSING"
        document.error_message = ""
        document.save(
            update_fields=[
                "processing_status",
                "error_message",
                "updated_at",
            ]
        )

        # Step 1: Extract document text
        extracted_text = extract_document_text(
            document.file.path
        )

        if not extracted_text.strip():
            raise ValueError(
                "No readable text found in the document."
            )

        # Step 2: Split extracted text into chunks
        chunks = split_text_into_chunks(
            extracted_text,
            chunk_size=1000,
            chunk_overlap=200,
        )

        if not chunks:
            raise ValueError(
                "Document could not be divided into chunks."
            )

        # Step 3: Identify document owner
        user_id = (
            str(document.user_id)
            if document.user_id
            else "anonymous"
        )

        # Step 4: Save chunks and embeddings
        # Remove previous vectors before re-indexing.
        delete_document_chunks(document.document_id)

        total_chunks = add_document_chunks(
            document_id=document.document_id,
            user_id=user_id,
            title=document.title,
            chunks=chunks,
        )

        # Step 5: Update database status
        with transaction.atomic():
            document.processing_status = "COMPLETED"
            document.total_chunks = total_chunks
            document.error_message = ""
            document.save(
                update_fields=[
                    "processing_status",
                    "total_chunks",
                    "error_message",
                    "updated_at",
                ]
            )

        logger.info(
            "Document %s processed successfully. Chunks: %s",
            document.document_id,
            total_chunks,
        )

        return {
            "success": True,
            "document_id": str(document.document_id),
            "total_chunks": total_chunks,
        }

    except Exception as exc:
        logger.exception(
            "Document processing failed: %s",
            document.document_id,
        )

        # Remove partially saved vectors on failure.
        try:
            delete_document_chunks(document.document_id)
        except Exception:
            logger.exception(
                "Could not clean up vectors for document %s",
                document.document_id,
            )

        document.processing_status = "FAILED"
        document.error_message = str(exc)[:2000]
        document.save(
            update_fields=[
                "processing_status",
                "error_message",
                "updated_at",
            ]
        )

        return {
            "success": False,
            "document_id": str(document.document_id),
            "error": str(exc),
        }
