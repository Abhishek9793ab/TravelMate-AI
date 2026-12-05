
from django.db import models


class RailwayStation(models.Model):
    code = models.CharField(max_length=15, primary_key=True)
    name = models.CharField(max_length=200, db_index=True)
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "Railway Station"
        verbose_name_plural = "Railway Stations"

    def __str__(self):
        return f"{self.code} - {self.name}"


class RailwayTrain(models.Model):
    number = models.CharField(max_length=15, primary_key=True)
    name = models.CharField(max_length=250, db_index=True)
    train_type = models.CharField(max_length=100, blank=True)
    category = models.CharField(max_length=100, blank=True)
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["number"]
        verbose_name = "Railway Train"
        verbose_name_plural = "Railway Trains"

    def __str__(self):
        return f"{self.number} - {self.name}"


class RailwaySyncLog(models.Model):
    DATASET_CHOICES = [
        ("stations", "Stations"),
        ("trains", "Trains"),
    ]

    dataset = models.CharField(
        max_length=20,
        choices=DATASET_CHOICES,
        unique=True
    )

    record_count = models.PositiveIntegerField(default=0)
    provider_timestamp = models.CharField(max_length=100, blank=True)
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["dataset"]

    def __str__(self):
        return f"{self.dataset}: {self.record_count}"
