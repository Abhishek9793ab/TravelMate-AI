
import uuid

from django.conf import settings
from django.db import models


class Booking(models.Model):

    class BookingStatus(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        SUBMITTED = "SUBMITTED", "Submitted"
        CONFIRMED = "CONFIRMED", "Confirmed"
        CANCELLED = "CANCELLED", "Cancelled"
        FAILED = "FAILED", "Failed"

    class TravelClass(models.TextChoices):
        ALL = "", "Select Class"
        AC_FIRST = "1A", "First AC (1A)"
        AC_2_TIER = "2A", "AC 2 Tier (2A)"
        AC_3_TIER = "3A", "AC 3 Tier (3A)"
        AC_3_ECONOMY = "3E", "AC 3 Economy (3E)"
        SLEEPER = "SL", "Sleeper (SL)"
        SECOND_SITTING = "2S", "Second Sitting (2S)"
        AC_CHAIR_CAR = "CC", "AC Chair Car (CC)"
        EXECUTIVE_CHAIR = "EC", "Executive Chair Car (EC)"

    class Quota(models.TextChoices):
        GENERAL = "GN", "General"
        TATKAL = "TQ", "Tatkal"
        PREMIUM_TATKAL = "PT", "Premium Tatkal"
        LADIES = "LD", "Ladies"
        SENIOR_CITIZEN = "SS", "Senior Citizen"

    booking_reference = models.UUIDField(
        default=uuid.uuid4,
        unique=True,
        editable=False
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="train_bookings"
    )

    train_number = models.CharField(max_length=10)
    train_name = models.CharField(max_length=200)

    source_code = models.CharField(max_length=15)
    source_name = models.CharField(max_length=200)

    destination_code = models.CharField(max_length=15)
    destination_name = models.CharField(max_length=200)

    journey_date = models.DateField()

    travel_class = models.CharField(
        max_length=5,
        choices=TravelClass.choices,
        blank=True
    )

    quota = models.CharField(
        max_length=5,
        choices=Quota.choices,
        default=Quota.GENERAL
    )

    total_passengers = models.PositiveSmallIntegerField(default=1)

    total_fare = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True
    )

    booking_status = models.CharField(
        max_length=15,
        choices=BookingStatus.choices,
        default=BookingStatus.DRAFT
    )

    provider_reference = models.CharField(
        max_length=100,
        blank=True
    )

    remarks = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Train Booking"
        verbose_name_plural = "Train Bookings"

    def __str__(self):
        return (
            f"{self.train_number} - "
            f"{self.source_code} to {self.destination_code}"
        )


class Passenger(models.Model):

    class Gender(models.TextChoices):
        MALE = "M", "Male"
        FEMALE = "F", "Female"
        OTHER = "O", "Other"

    class BerthPreference(models.TextChoices):
        NO_PREFERENCE = "", "No Preference"
        LOWER = "LB", "Lower"
        MIDDLE = "MB", "Middle"
        UPPER = "UB", "Upper"
        SIDE_LOWER = "SL", "Side Lower"
        SIDE_UPPER = "SU", "Side Upper"

    booking = models.ForeignKey(
        Booking,
        on_delete=models.CASCADE,
        related_name="passengers"
    )

    full_name = models.CharField(max_length=100)

    age = models.PositiveSmallIntegerField()

    gender = models.CharField(
        max_length=1,
        choices=Gender.choices
    )

    berth_preference = models.CharField(
        max_length=5,
        choices=BerthPreference.choices,
        blank=True,
        default=""
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "Passenger"
        verbose_name_plural = "Passengers"

    def __str__(self):
        return f"{self.full_name} ({self.age})"
