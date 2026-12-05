
from django.contrib import admin

from .models import RAGDocument


@admin.register(RAGDocument)
class RAGDocumentAdmin(admin.ModelAdmin):

    list_display = (
        "title",
        "file_type",
        "file_size",
        "processing_status",
        "total_chunks",
        "created_at",
    )

    list_filter = (
        "processing_status",
        "file_type",
        "created_at",
    )

    search_fields = (
        "title",
        "user__username",
    )

    readonly_fields = (
        "document_id",
        "file_size",
        "total_chunks",
        "created_at",
        "updated_at",
    )

    ordering = ("-created_at",)
