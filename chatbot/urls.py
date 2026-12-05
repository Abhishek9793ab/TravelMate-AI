
from django.urls import path

from . import views


app_name = "chatbot"


urlpatterns = [
    path(
        "",
        views.chat_home,
        name="chat_home",
    ),

    path(
        "new/",
        views.new_chat,
        name="new_chat",
    ),

    path(
        "conversation/<uuid:conversation_id>/",
        views.chat_detail,
        name="chat_detail",
    ),

    path(
        "conversation/<uuid:conversation_id>/send/",
        views.send_message,
        name="send_message",
    ),

    path(
        "conversation/<uuid:conversation_id>/delete/",
        views.delete_conversation,
        name="delete_conversation",
    ),
]
