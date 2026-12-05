
from django.urls import path
from . import views

app_name = "bookings"

urlpatterns = [
    # Manual train search
    path(
        "manual/",
        views.manual_booking,
        name="manual"
    ),

    # Create booking and save passenger details
    path(
        "create/",
        views.booking_create,
        name="create"
    ),

    # User booking history
    path(
        "history/",
        views.booking_history,
        name="history"
    ),

    # Booking details
    path(
        "detail/<int:booking_id>/",
        views.booking_detail,
        name="detail"
    ),

    # Cancel local draft booking
    path(
        "cancel/<int:booking_id>/",
        views.booking_cancel,
        name="cancel"
    ),

    # Download booking PDF
    path(
        "pdf/<int:booking_id>/",
        views.booking_pdf,
        name="pdf"
    ),
]
