
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from railway.models import (
    RailwayStation,
    RailwayTrain,
    RailwaySyncLog,
)

from railway.services.railradar import (
    RailRadarClient,
    RailRadarError,
)


def get_station_records(data):
    """
    Supports station data as:
    1. Dictionary: {"NDLS": "New Delhi"}
    2. List: [{"station_code": "NDLS", "station_name": "New Delhi"}]
    """

    records = []

    if isinstance(data, dict):

        for code, value in data.items():

            if isinstance(value, dict):
                name = (
                    value.get("station_name")
                    or value.get("name")
                )
            else:
                name = value

            if code and name:
                records.append((str(code), str(name)))

    elif isinstance(data, list):

        for item in data:

            if not isinstance(item, dict):
                continue

            code = (
                item.get("station_code")
                or item.get("code")
                or item.get("stationCode")
            )

            name = (
                item.get("station_name")
                or item.get("name")
                or item.get("stationName")
            )

            if code and name:
                records.append((str(code), str(name)))

    return records


class Command(BaseCommand):

    help = "Import railway station and train directories."

    def add_arguments(self, parser):

        parser.add_argument(
            "--stations",
            action="store_true",
            help="Import stations only."
        )

        parser.add_argument(
            "--trains",
            action="store_true",
            help="Import trains only."
        )

        parser.add_argument(
            "--force",
            action="store_true",
            help="Fetch again even if data was already synced."
        )

    def handle(self, *args, **options):

        stations_only = options["stations"]
        trains_only = options["trains"]
        force = options["force"]

        if stations_only and trains_only:
            raise CommandError(
                "Choose either --stations or --trains, not both."
            )

        sync_stations = stations_only or not trains_only
        sync_trains = trains_only or not stations_only

        try:
            client = RailRadarClient()

            if sync_stations:
                self.sync_stations(client, force)

            if sync_trains:
                self.sync_trains(client, force)

        except RailRadarError as error:
            raise CommandError(str(error))

        self.stdout.write(
            self.style.SUCCESS(
                "\nRailway synchronization finished."
            )
        )

    def should_skip(self, dataset, force):

        existing = RailwaySyncLog.objects.filter(
            dataset=dataset
        ).first()

        if existing and not force:
            self.stdout.write(
                self.style.WARNING(
                    f"{dataset} already synced "
                    f"({existing.record_count} records). "
                    "Skipping API call."
                )
            )
            return True

        return False

    def save_log(self, dataset, count, payload):

        metadata = payload.get("meta") or {}

        RailwaySyncLog.objects.update_or_create(
            dataset=dataset,
            defaults={
                "record_count": count,
                "provider_timestamp": str(
                    metadata.get("timestamp", "")
                ),
            }
        )

    def sync_stations(self, client, force):

        if self.should_skip("stations", force):
            return

        self.stdout.write("Fetching station directory...")

        payload = client.get_stations()
        records = get_station_records(payload["data"])

        unique = {}

        for code, name in records:
            code = code.strip().upper()
            name = name.strip()

            if code and name:
                unique[code] = name

        if not unique:
            raise CommandError(
                "No valid station records found. Nothing saved."
            )

        now = timezone.now()

        objects = [
            RailwayStation(
                code=code,
                name=name,
                synced_at=now
            )
            for code, name in unique.items()
        ]

        with transaction.atomic():

            RailwayStation.objects.bulk_create(
                objects,
                batch_size=500,
                update_conflicts=True,
                update_fields=["name", "synced_at"],
                unique_fields=["code"],
            )

            self.save_log(
                "stations",
                len(unique),
                payload
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"Stations saved: {len(unique)}"
            )
        )

    def sync_trains(self, client, force):

        if self.should_skip("trains", force):
            return

        self.stdout.write("Fetching train directory...")

        payload = client.get_trains()
        data = payload["data"]

        if not isinstance(data, list):
            raise CommandError(
                "Unexpected train directory format."
            )

        unique = {}

        for item in data:

            if not isinstance(item, dict):
                continue

            number = (
                item.get("train_number")
                or item.get("number")
            )

            name = (
                item.get("train_name")
                or item.get("name")
            )

            if not number or not name:
                continue

            number = str(number).strip()
            name = str(name).strip()

            if not number or not name:
                continue

            unique[number] = {
                "name": name,
                "train_type": str(
                    item.get("train_type")
                    or item.get("type")
                    or ""
                ),
                "category": str(
                    item.get("train_category")
                    or item.get("category")
                    or ""
                ),
            }

        if not unique:
            raise CommandError(
                "No valid train records found. Nothing saved."
            )

        now = timezone.now()

        objects = [
            RailwayTrain(
                number=number,
                name=details["name"],
                train_type=details["train_type"],
                category=details["category"],
                synced_at=now,
            )
            for number, details in unique.items()
        ]

        with transaction.atomic():

            RailwayTrain.objects.bulk_create(
                objects,
                batch_size=500,
                update_conflicts=True,
                update_fields=[
                    "name",
                    "train_type",
                    "category",
                    "synced_at",
                ],
                unique_fields=["number"],
            )

            self.save_log(
                "trains",
                len(unique),
                payload
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"Trains saved: {len(unique)}"
            )
        )
