
import logging

from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import (
    get_object_or_404,
    redirect,
    render,
)
from django.views.decorators.http import require_POST

from .forms import RAGDocumentForm
from .models import RAGDocument
from .processing import process_document
from .vector_store import delete_document_chunks


logger = logging.getLogger(__name__)


@login_required
def document_list(request):
    """
    Show documents uploaded by the logged-in user.
    """

    documents = RAGDocument.objects.filter(
        user=request.user
    ).order_by("-created_at")

    return render(
        request,
        "rag/document_list.html",
        {"documents": documents},
    )


@login_required
def document_upload(request):
    """
    Upload and process a PDF or TXT document.
    """

    if request.method == "POST":
        form = RAGDocumentForm(
            request.POST,
            request.FILES,
        )

        if form.is_valid():
            document = form.save(commit=False)
            document.user = request.user

            uploaded_file = request.FILES["file"]
            document.file_type = (
                Path(uploaded_file.name)
                .suffix.lower()
                .replace(".", "")
            )
            document.file_size = uploaded_file.size

            document.save()

            result = process_document(
                document.document_id
            )

            if result["success"]:
                messages.success(
                    request,
                    f"Document processed successfully! "
                    f'{result["total_chunks"]} chunks created.'
                )
            else:
                messages.error(
                    request,
                    "Document processing failed. "
                    "Please check the document and try again."
                )

            return redirect("rag:document_list")

    else:
        form = RAGDocumentForm()

    return render(
        request,
        "rag/document_upload.html",
        {"form": form},
    )


@login_required
def document_detail(request, document_id):
    """
    Show details of a user's uploaded document.
    """

    document = get_object_or_404(
        RAGDocument,
        document_id=document_id,
        user=request.user,
    )

    return render(
        request,
        "rag/document_detail.html",
        {"document": document},
    )


@login_required
@require_POST
def document_delete(request, document_id):
    """
    Delete a user's document and its vectors.
    """

    document = get_object_or_404(
        RAGDocument,
        document_id=document_id,
        user=request.user,
    )

    try:
        delete_document_chunks(document.document_id)
    except Exception:
        logger.exception(
            "Vector deletion failed for document %s",
            document.document_id,
        )
        messages.error(
            request,
            "Could not delete document vectors. Please try again."
        )
        return redirect("rag:document_list")

    if document.file:
        document.file.delete(save=False)

    document.delete()

    messages.success(
        request,
        "Document deleted successfully."
    )

    return redirect("rag:document_list")
