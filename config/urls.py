from django.contrib import admin
from django.urls import path, include
from django.shortcuts import redirect

urlpatterns = [
    # Sign up
    path("accounts/", include("accounts.urls")),

    # Django authentication: Login, Logout, Password Reset
    path("accounts/", include("django.contrib.auth.urls")),

    # Admin
    path("admin/", admin.site.urls),

    # RAG Documents
    path("rag/", include("rag.urls")),

    # AI Chatbot
    path("chatbot/", include("chatbot.urls")),

    # Railway application
    path("railway/", include("railway.urls")),

    # Booking application
    path("bookings/", include("bookings.urls")),

    # Homepage
    path("", lambda request: redirect("railway:search")),
]