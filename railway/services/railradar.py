
import os
from pathlib import Path
from urllib.parse import quote

import requests
from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")


class RailRadarError(Exception):
    pass


class RailRadarClient:

    def __init__(self):
        self.api_key = os.getenv("RAILRADAR_API_KEY", "")

        self.base_url = os.getenv(
            "RAILRADAR_BASE_URL",
            "https://api.railradar.in/v1"
        ).rstrip("/")

        if not self.api_key:
            raise RailRadarError(
                "RAILRADAR_API_KEY missing in project .env"
            )

        self.session = requests.Session()

        self.session.headers.update({
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "application/json",
        })

    # ---------------------------------
    # COMMON API REQUEST
    # ---------------------------------

    def get(self, endpoint, params=None):
        url = f"{self.base_url}/{endpoint.lstrip('/')}"

        try:
            response = self.session.get(
                url,
                params=params,
                timeout=30
            )

            if response.status_code == 429:
                raise RailRadarError(
                    "API rate limit reached. Please try again later."
                )

            try:
                payload = response.json()
            except ValueError:
                payload = {}

            if response.status_code >= 400:
                error_data = payload.get("error", {})

                if isinstance(error_data, dict):
                    error_code = error_data.get("code", "")
                    error_message = error_data.get("message", "")
                else:
                    error_code = ""
                    error_message = str(error_data)

                if error_code == "PLAN_UPGRADE_REQUIRED":
                    raise RailRadarError(
                        "PLAN_UPGRADE_REQUIRED: "
                        + (
                            error_message
                            or "This endpoint requires a paid RailRadar plan."
                        )
                    )

                raise RailRadarError(
                    error_message
                    or f"RailRadar HTTP error: {response.status_code}"
                )

            if not isinstance(payload, dict):
                raise RailRadarError(
                    "Unexpected API response format."
                )

            if payload.get("success") is False:
                error_data = payload.get("error", {})

                if isinstance(error_data, dict):
                    error_code = error_data.get("code", "")
                    error_message = error_data.get("message", "")
                else:
                    error_code = ""
                    error_message = str(error_data)

                if error_code == "PLAN_UPGRADE_REQUIRED":
                    raise RailRadarError(
                        "PLAN_UPGRADE_REQUIRED: "
                        + (
                            error_message
                            or "This endpoint requires a paid RailRadar plan."
                        )
                    )

                raise RailRadarError(
                    error_message or "RailRadar API request failed."
                )

            if "data" not in payload:
                raise RailRadarError(
                    "API response does not contain data."
                )

            return payload

        except RailRadarError:
            raise

        except requests.exceptions.Timeout:
            raise RailRadarError(
                "RailRadar request timed out. Please try again."
            )

        except requests.exceptions.RequestException as error:
            raise RailRadarError(
                f"RailRadar connection error: {error}"
            )

    # ---------------------------------
    # STATION AND TRAIN LOOKUP
    # ---------------------------------

    def get_stations(self):
        return self.get("/lookup/stations")

    def get_trains(self):
        return self.get("/lookup/trains/filter")

    # ---------------------------------
    # TRAINS BETWEEN STATIONS
    # ---------------------------------

    def get_trains_between(
        self,
        from_code,
        to_code,
        journey_date=None,
        live=False,
        by_city=True
    ):
        from_code = str(from_code).strip().upper()
        to_code = str(to_code).strip().upper()

        if not from_code or not to_code:
            raise RailRadarError(
                "Both station codes are required."
            )

        if from_code == to_code:
            raise RailRadarError(
                "Source and destination must be different."
            )

        endpoint = (
            f"/trains/between/"
            f"{quote(from_code, safe='')}/"
            f"{quote(to_code, safe='')}"
        )

        params = {
            "byCity": str(by_city).lower(),
            "live": str(live).lower(),
        }

        if journey_date:
            params["date"] = str(journey_date)

        return self.get(endpoint, params=params)

    # ---------------------------------
    # LIVE TRAIN STATUS
    # ---------------------------------

    def get_live_status(self, train_number, journey_date=None):
        endpoint = (
            f"/trains/{quote(str(train_number), safe='')}/live"
        )

        params = {}

        if journey_date:
            params["date"] = str(journey_date)

        return self.get(endpoint, params=params)

    # ---------------------------------
    # TRAIN SCHEDULE
    # ---------------------------------

    def get_train_schedule(self, train_number, halts_only=False):
        endpoint = f"/trains/{quote(str(train_number), safe='')}"

        params = {}

        if halts_only:
            params["haltsOnly"] = "true"

        return self.get(endpoint, params=params)

    # ---------------------------------
    # PNR STATUS
    # ---------------------------------

    def get_pnr_status(self, pnr_number):
        pnr_number = str(pnr_number).strip()

        if not pnr_number.isdigit() or len(pnr_number) != 10:
            raise RailRadarError(
                "PNR number must contain exactly 10 digits."
            )

        endpoint = f"/pnr/{quote(pnr_number, safe='')}"

        return self.get(endpoint)

    # ---------------------------------
    # TRAIN FARE
    # ---------------------------------

    def get_train_fare(
        self,
        train_number,
        source,
        destination,
        journey_date,
        class_code,
        quota_code="GN"
    ):
        train_number = str(train_number).strip()
        source = str(source).strip().upper()
        destination = str(destination).strip().upper()
        class_code = str(class_code).strip().upper()
        quota_code = str(quota_code).strip().upper()

        if not all([
            train_number,
            source,
            destination,
            journey_date,
            class_code
        ]):
            raise RailRadarError(
                "Train number, stations, date and class are required for fare."
            )

        if source == destination:
            raise RailRadarError(
                "Source and destination must be different."
            )

        params = {
            "source": source,
            "destination": destination,
            "journeyDate": str(journey_date),
            "classCode": class_code,
            "quotaCode": quota_code,
        }

        endpoint = (
            f"/trains/{quote(train_number, safe='')}/fare"
        )

        return self.get(endpoint, params=params)

    # ---------------------------------
    # SEAT AVAILABILITY
    # ---------------------------------

    def get_seat_availability(
        self,
        train_number,
        source,
        destination,
        journey_date,
        class_code,
        quota_code="GN"
    ):
        train_number = str(train_number).strip()
        source = str(source).strip().upper()
        destination = str(destination).strip().upper()
        class_code = str(class_code).strip().upper()
        quota_code = str(quota_code).strip().upper()

        if not all([
            train_number,
            source,
            destination,
            journey_date,
            class_code
        ]):
            raise RailRadarError(
                "Train number, stations, date and class are required for seat availability."
            )

        if source == destination:
            raise RailRadarError(
                "Source and destination must be different."
            )

        params = {
            "source": source,
            "destination": destination,
            "journeyDate": str(journey_date),
            "classCode": class_code,
            "quotaCode": quota_code,
        }

        endpoint = (
            f"/trains/{quote(train_number, safe='')}/seats"
        )

        return self.get(endpoint, params=params)
