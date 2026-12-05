
from django.urls import path

from . import views


app_name = "rag"


urlpatterns = [
    path(
        "documents/",
        views.document_list,
        name="document_list",
    ),

    path(
        "documents/upload/",
        views.document_upload,
        name="document_upload",
    ),

    path(
        "documents/<uuid:document_id>/",
        views.document_detail,
        name="document_detail",
    ),

    path(
        "documents/<uuid:document_id>/delete/",
        views.document_delete,
        name="document_delete",
    ),
]
