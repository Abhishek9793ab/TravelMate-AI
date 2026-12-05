
from django.contrib import admin

from .models import (
    RailwayStation,
    RailwayTrain,
    RailwaySyncLog,
)


@admin.register(RailwayStation)
class RailwayStationAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "synced_at")
    search_fields = ("code", "name")
    list_per_page = 50


@admin.register(RailwayTrain)
class RailwayTrainAdmin(admin.ModelAdmin):
    list_display = (
        "number",
        "name",
        "train_type",
        "category",
        "synced_at",
    )
    search_fields = ("number", "name")
    list_filter = ("train_type", "category")
    list_per_page = 50


@admin.register(RailwaySyncLog)
class RailwaySyncLogAdmin(admin.ModelAdmin):
    list_display = (
        "dataset",
        "record_count",
        "provider_timestamp",
        "synced_at",
    )
    readonly_fields = (
        "dataset",
        "record_count",
        "provider_timestamp",
        "synced_at",
    )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
