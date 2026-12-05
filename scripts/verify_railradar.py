
import os
import sys
from datetime import date

import requests
from dotenv import load_dotenv


# --------------------------------------------------
# Configuration
# --------------------------------------------------

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(PROJECT_ROOT, ".env"))

API_KEY = os.getenv("RAILRADAR_API_KEY")
BASE_URL = os.getenv(
    "RAILRADAR_BASE_URL",
    "https://api.railradar.in/v1"
).rstrip("/")

TIMEOUT = 30

if not API_KEY:
    print("ERROR: RAILRADAR_API_KEY is missing in .env")
    sys.exit(1)

HEADERS = {
    "Authorization": f"Bearer {API_KEY}",
    "Accept": "application/json",
}


# --------------------------------------------------
# API Client
# --------------------------------------------------

def api_get(endpoint, params=None):
    url = f"{BASE_URL}/{endpoint.lstrip('/')}"

    try:
        response = requests.get(
            url,
            headers=HEADERS,
            params=params,
            timeout=TIMEOUT,
        )

        if response.status_code == 401:
            raise RuntimeError(
                "401 Unauthorized: API key invalid or inactive."
            )

        if response.status_code == 429:
            raise RuntimeError(
                "429 Rate limit exceeded. Check your API quota."
            )

        if response.status_code == 503:
            raise RuntimeError(
                "503 Service unavailable. Try again later."
            )

        response.raise_for_status()

        payload = response.json()

        if not payload.get("success", False):
            error = payload.get("error", {})
            message = error.get("message", "Unknown API error")
            raise RuntimeError(message)

        return payload

    except requests.exceptions.Timeout:
        raise RuntimeError("API request timed out.")

    except requests.exceptions.ConnectionError:
        raise RuntimeError("Unable to connect to RailRadar API.")

    except requests.exceptions.HTTPError as error:
        raise RuntimeError(f"HTTP error: {error}")

    except ValueError:
        raise RuntimeError("API returned invalid JSON.")


# --------------------------------------------------
# Response Helpers
# --------------------------------------------------

def get_data(payload):
    return payload.get("data", {})


def print_metadata(payload):
    meta = payload.get("meta", {})

    print("API timestamp:", meta.get("timestamp", "Not provided"))
    print("Data source:", meta.get("source", "Not provided"))
    print("Trace ID:", meta.get("traceId", "Not provided"))


def extract_list(data, possible_keys):
    if isinstance(data, list):
        return data

    if isinstance(data, dict):
        for key in possible_keys:
            value = data.get(key)

            if isinstance(value, list):
                return value

    return []


# --------------------------------------------------
# 1. Complete Station Directory
# --------------------------------------------------

def test_station_directory():
    print("\n" + "=" * 65)
    print("TEST 1: COMPLETE INDIAN RAILWAY STATION DIRECTORY")
    print("=" * 65)

    payload = api_get("/lookup/stations")
    data = get_data(payload)

    if not isinstance(data, dict):
        raise RuntimeError(
            "Unexpected station directory response format."
        )

    station_count = len(data)

    print("Total station records returned:", station_count)

    print("\nSample stations:")

    for code, name in list(data.items())[:10]:
        print(f"{code} - {name}")

    print("\nRequired test stations:")

    required_stations = {
        "NDLS": "New Delhi",
        "MMCT": "Mumbai Central",
        "JP": "Jaipur",
        "MAS": "Chennai Central",
        "GHY": "Guwahati",
        "ADI": "Ahmedabad",
        "UJN": "Ujjain",
        "INDB": "Indore",
    }

    for code, fallback_name in required_stations.items():
        actual_name = data.get(code)

        if actual_name:
            print(f"[FOUND] {code} - {actual_name}")
        else:
            print(f"[NOT FOUND] {code} - {fallback_name}")

    print("\nStation directory metadata:")
    print_metadata(payload)

    return data


# --------------------------------------------------
# 2. Complete Train Directory
# --------------------------------------------------

def test_train_directory():
    print("\n" + "=" * 65)
    print("TEST 2: COMPLETE TRAIN DIRECTORY")
    print("=" * 65)

    payload = api_get("/lookup/trains/filter")
    data = get_data(payload)

    if not isinstance(data, list):
        raise RuntimeError(
            "Unexpected train directory response format."
        )

    print("Total train records returned:", len(data))

    print("\nSample trains:")

    for train in data[:15]:
        if not isinstance(train, dict):
            continue

        number = train.get("train_number", "N/A")
        name = train.get("train_name", "N/A")
        train_type = train.get("train_type", "N/A")
        category = train.get("train_category", "N/A")

        print(
            f"{number} | {name} | "
            f"Type: {train_type} | Category: {category}"
        )

    valid_records = [
        train for train in data
        if isinstance(train, dict)
        and train.get("train_number")
        and train.get("train_name")
    ]

    print("\nValid train records:", len(valid_records))
    print("Missing train details:", len(data) - len(valid_records))

    print("\nTrain directory metadata:")
    print_metadata(payload)

# --------------------------------------------------
# 3. Nationwide Route Search
# --------------------------------------------------

ROUTES = [
    ("NDLS", "MMCT", "New Delhi to Mumbai"),
    ("JP", "MAS", "Jaipur to Chennai"),
    ("GHY", "ADI", "Guwahati to Ahmedabad"),
    ("UJN", "INDB", "Ujjain to Indore"),
]


def test_route(from_code, to_code, route_name):
    print("\n" + "-" * 65)
    print(f"ROUTE: {route_name}")
    print(f"Station codes: {from_code} -> {to_code}")
    print("-" * 65)

    payload = api_get(
        f"/trains/between/{from_code}/{to_code}",
        params={
            "byCity": "true",
            "live": "false",
        },
    )

    data = get_data(payload)

    trains = extract_list(data, ["trains", "items", "results"])

    print("Trains returned:", len(trains))

    if not trains:
        print("No direct train records returned for this route.")
        print("This does not prove that no connecting journey exists.")
        print_metadata(payload)
        return

    for item in trains[:10]:
        if not isinstance(item, dict):
            continue

        train = item.get("train", {})

        number = train.get("number", "N/A")
        name = train.get("name", "N/A")

        departure = item.get("from", {}).get("departure", "N/A")
        arrival = item.get("to", {}).get("arrival", "N/A")

        duration = item.get("duration", "N/A")

        print(
            f"{number} | {name} | "
            f"Departure: {departure} | "
            f"Arrival: {arrival} | "
            f"Duration: {duration}"
        )

    print("\nRoute metadata:")
    print_metadata(payload)


# --------------------------------------------------
# 4. Live Departure Status Test
# --------------------------------------------------

def test_live_route():
    print("\n" + "=" * 65)
    print("TEST 4: LIVE DEPARTURE STATUS")
    print("=" * 65)

    payload = api_get(
        "/trains/between/NDLS/MMCT",
        params={
            "date": date.today().isoformat(),
            "live": "true",
            "byCity": "true",
        },
    )

    data = get_data(payload)

    trains = extract_list(data, ["trains", "items", "results"])

    print("Live route train records:", len(trains))

    for item in trains[:5]:
        if not isinstance(item, dict):
            continue

        train = item.get("train", {})
        live = item.get("live", {})

        print(
            train.get("number", "N/A"),
            train.get("name", "N/A"),
            "Live status:",
            live.get("type", "Not provided"),
            "Delay:",
            live.get("delayMinutes", "Not provided"),
        )

    print("\nLive API metadata:")
    print_metadata(payload)


# --------------------------------------------------
# Main Verification
# --------------------------------------------------

def main():
    print("\n")
    print("=" * 65)
    print("TRAVELMATE AI - RAILRADAR API VERIFICATION")
    print("=" * 65)

    print("API Base URL:", BASE_URL)
    print("API key:", "CONFIGURED (hidden)")
    print("Verification date:", date.today())

    try:
        stations = test_station_directory()

        test_train_directory()

        for from_code, to_code, route_name in ROUTES:
            test_route(from_code, to_code, route_name)

        test_live_route()

        print("\n" + "=" * 65)
        print("VERIFICATION COMPLETED")
        print("=" * 65)

        print("Station records:", len(stations))
        print("Route tests:", len(ROUTES))
        print("Live status endpoint: tested")

        print(
            "\nIMPORTANT: These tests verify API responses, "
            "not complete nationwide coverage or booking authorization."
        )

    except RuntimeError as error:
        print("\nAPI VERIFICATION FAILED")
        print("Reason:", error)
        sys.exit(1)

    except Exception as error:
        print("\nUNEXPECTED ERROR")
        print(type(error).__name__, str(error))
        sys.exit(1)


if __name__ == "__main__":
    main()
