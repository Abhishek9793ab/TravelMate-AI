
import uuid

from django.conf import settings
from django.db import models


def rag_document_upload_path(instance, filename):
    extension = filename.rsplit(".", 1)[-1].lower()
    safe_filename = f"{uuid.uuid4().hex}.{extension}"

    return f"documents/{safe_filename}"


class RAGDocument(models.Model):

    class ProcessingStatus(models.TextChoices):
        UPLOADED = "UPLOADED", "Uploaded"
        PROCESSING = "PROCESSING", "Processing"
        COMPLETED = "COMPLETED", "Completed"
        FAILED = "FAILED", "Failed"

    document_id = models.UUIDField(
        default=uuid.uuid4,
        unique=True,
        editable=False
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="rag_documents"
    )

    title = models.CharField(max_length=255)

    file = models.FileField(
        upload_to=rag_document_upload_path
    )

    file_type = models.CharField(
        max_length=10,
        blank=True
    )

    file_size = models.PositiveBigIntegerField(default=0)

    processing_status = models.CharField(
        max_length=15,
        choices=ProcessingStatus.choices,
        default=ProcessingStatus.UPLOADED
    )

    total_chunks = models.PositiveIntegerField(default=0)

    error_message = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "RAG Document"
        verbose_name_plural = "RAG Documents"

    def __str__(self):
        return self.title
