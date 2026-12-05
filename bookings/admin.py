
from django.contrib import admin

from .models import Booking, Passenger


class PassengerInline(admin.TabularInline):
    model = Passenger
    extra = 0
    fields = (
        "full_name",
        "age",
        "gender",
        "berth_preference",
    )
    readonly_fields = ()


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = (
        "booking_reference",
        "train_number",
        "train_name",
        "source_code",
        "destination_code",
        "journey_date",
        "total_passengers",
        "booking_status",
        "created_at",
    )

    list_filter = (
        "booking_status",
        "travel_class",
        "quota",
        "journey_date",
        "created_at",
    )

    search_fields = (
        "train_number",
        "train_name",
        "source_code",
        "destination_code",
        "provider_reference",
        "booking_reference",
    )

    readonly_fields = (
        "booking_reference",
        "created_at",
        "updated_at",
    )

    inlines = [PassengerInline]

    ordering = ("-created_at",)


@admin.register(Passenger)
class PassengerAdmin(admin.ModelAdmin):
    list_display = (
        "full_name",
        "age",
        "gender",
        "berth_preference",
        "booking",
    )

    list_filter = (
        "gender",
        "berth_preference",
    )

    search_fields = (
        "full_name",
        "booking__train_number",
        "booking__booking_reference",
    )
