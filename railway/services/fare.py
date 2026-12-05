"""
Fare helpers for TravelMate.

Strategy
--------
1. Ask RailRadar for the real fare when the caller wants it (single class).
2. Otherwise (or if the API is unavailable / on a free plan) fall back to a
   distance based ESTIMATE so that a price is ALWAYS visible to the user.

Estimates are approximate (+/- 15%).  Every place that shows one must label it
"approx." and tell the user the final fare is on IRCTC.
"""
import logging
import re

from .railradar import RailRadarClient, RailRadarError

logger = logging.getLogger(__name__)

CLASS_NAMES = {
    "2S": "Second Sitting",
    "SL": "Sleeper",
    "3E": "AC 3 Economy",
    "3A": "AC 3 Tier",
    "CC": "AC Chair Car",
    "2A": "AC 2 Tier",
    "1A": "First AC",
    "EC": "Executive Chair",
}

# Approx. all-inclusive Mail/Express fare (Rs) for a 500 km journey.
_R500 = {"2S": 165, "SL": 400, "3E": 900, "3A": 1050,
         "CC": 640, "2A": 1500, "1A": 2600, "EC": 1250}
# Minimum fare so that very short trips do not look unrealistically cheap.
_MIN = {"2S": 60, "SL": 150, "3E": 400, "3A": 450,
        "CC": 300, "2A": 650, "1A": 1100, "EC": 550}
_EXPONENT = 0.7  # fare grows slower than distance (IR slab tapering)

# Tatkal surcharge: (percent of base fare, minimum, maximum)
_TATKAL = {
    "2S": (0.10, 10, 15), "SL": (0.10, 100, 200),
    "CC": (0.30, 125, 225), "3E": (0.30, 300, 400), "3A": (0.30, 300, 400),
    "2A": (0.30, 400, 500), "1A": (0.30, 400, 500), "EC": (0.30, 400, 500),
}

QUOTA_ALIASES = {
    "GN": "GN", "GENERAL": "GN",
    "TQ": "TQ", "TATKAL": "TQ",
    "PT": "PT", "PREMIUM TATKAL": "PT", "PREMIUM_TATKAL": "PT",
    "LD": "LD", "LADIES": "LD",
    "SS": "SS", "SENIOR": "SS", "SENIOR CITIZEN": "SS", "SENIOR_CITIZEN": "SS",
}
QUOTA_NAMES = {"GN": "General", "TQ": "Tatkal", "PT": "Premium Tatkal",
               "LD": "Ladies", "SS": "Senior Citizen"}


def normalise_quota(value):
    key = re.sub(r"\s+", " ", str(value or "GN").strip().upper())
    return QUOTA_ALIASES.get(key, "GN")


# ------------------------------------------------------------------
# small parsing helpers
# ------------------------------------------------------------------
def parse_number(value):
    """'513 km' -> 513.0, 513 -> 513.0, None -> None."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    match = re.search(r"\d+(?:\.\d+)?", str(value))
    return float(match.group()) if match else None


def format_duration(value):
    """RailRadar sends minutes (e.g. 410). Return '6h 50m'."""
    if value is None or value == "":
        return "N/A"
    if isinstance(value, str) and re.search(r"[hm]", value, re.I):
        return value
    minutes = parse_number(value)
    if minutes is None:
        return str(value)
    minutes = int(minutes)
    hours, mins = divmod(minutes, 60)
    if hours and mins:
        return f"{hours}h {mins}m"
    return f"{hours}h" if hours else f"{mins}m"


def format_rupees(amount):
    if amount is None:
        return "N/A"
    return "₹{:,}".format(int(round(float(amount))))


# ------------------------------------------------------------------
# train category -> classes + price multiplier
# ------------------------------------------------------------------
def train_profile(train_type="", train_name=""):
    """Return (classes, {class: multiplier}, label)."""
    text = f"{train_type} {train_name}".lower()

    if any(k in text for k in ("emu", "memu", "demu", "suburban", "passenger",
                               "local", "mainline electric")):
        return ["2S"], {"2S": 0.8}, "Ordinary"
    if "vande bharat" in text:
        if "sleeper" in text:
            return ["3A", "2A", "1A"], {"3A": 1.8, "2A": 1.8, "1A": 1.8}, "Vande Bharat"
        return ["CC", "EC"], {"CC": 1.95, "EC": 1.95}, "Vande Bharat"
    if "jan shatabdi" in text:
        return ["2S", "CC"], {"2S": 1.0, "CC": 1.0}, "Jan Shatabdi"
    if "shatabdi" in text:
        return ["CC", "EC"], {"CC": 1.8, "EC": 1.8}, "Shatabdi"
    if "tejas" in text:
        return ["CC", "EC"], {"CC": 1.95, "EC": 1.95}, "Tejas"
    if "rajdhani" in text:
        return ["3A", "2A", "1A"], {"3A": 1.6, "2A": 1.6, "1A": 1.6}, "Rajdhani"
    if "duronto" in text:
        return (["SL", "3A", "2A", "1A"],
                {"SL": 1.15, "3A": 1.15, "2A": 1.15, "1A": 1.15}, "Duronto")
    if "garib rath" in text:
        return ["3E"], {"3E": 0.7}, "Garib Rath"
    if "humsafar" in text:
        return ["3A"], {"3A": 1.1}, "Humsafar"
    if "amrit bharat" in text:
        return ["SL", "2S"], {"SL": 1.0, "2S": 1.0}, "Amrit Bharat"
    return ["SL", "3A", "2A", "1A", "CC", "2S"], {}, "Mail/Express"


def _round5(value):
    return int(round(value / 5.0) * 5)


def estimate_fare(distance_km, class_code, quota="GN",
                  train_type="", train_name=""):
    """Approximate fare in rupees for ONE adult passenger, or None."""
    distance = parse_number(distance_km)
    class_code = str(class_code or "").upper()
    if not distance or distance <= 0 or class_code not in _R500:
        return None

    _, multipliers, label = train_profile(train_type, train_name)
    exponent = 0.8 if label == "Ordinary" else _EXPONENT
    multiplier = multipliers.get(class_code, 1.0)

    fare = _R500[class_code] * multiplier * (distance / 500.0) ** exponent
    floor = 10 if label == "Ordinary" else _MIN[class_code]
    fare = max(fare, floor)

    quota = normalise_quota(quota)
    base_part = fare * 0.85  # fare without GST / reservation etc.

    if label == "Ordinary":
        pass
    elif quota in ("TQ", "PT"):
        pct, low, high = _TATKAL[class_code]
        surcharge = min(max(base_part * pct, low), high)
        fare += surcharge * (2 if quota == "PT" else 1)
    elif quota == "SS":
        fare -= base_part * 0.40  # 40% concession (50% for women)

    return _round5(fare)


def estimate_all_classes(distance_km, quota="GN", train_type="", train_name=""):
    classes, _, _ = train_profile(train_type, train_name)
    rows = []
    for code in classes:
        amount = estimate_fare(distance_km, code, quota, train_type, train_name)
        if amount is not None:
            rows.append({
                "class_code": code,
                "class_name": CLASS_NAMES.get(code, code),
                "fare": amount,
                "fare_text": format_rupees(amount),
            })
    return rows


# ------------------------------------------------------------------
# real fare from RailRadar
# ------------------------------------------------------------------
_PRIORITY_KEYS = ("totalFare", "total_fare", "totalAmount", "grandTotal",
                  "totalFareAmount", "total", "fare", "amount")


def extract_total_fare(payload):
    """Find a total fare in whatever shape the provider returns."""
    def search(node):
        if isinstance(node, dict):
            for key in _PRIORITY_KEYS:
                if key in node:
                    num = parse_number(node[key]) if not isinstance(
                        node[key], (dict, list)) else None
                    if num and num > 0:
                        return num
            for value in node.values():
                found = search(value)
                if found:
                    return found
        elif isinstance(node, list):
            for item in node:
                found = search(item)
                if found:
                    return found
        return None

    return search((payload or {}).get("data", payload))


def distance_between_stations(train_number, source, destination):
    """Distance (km) between two stops of a train using its schedule."""
    try:
        payload = RailRadarClient().get_train_schedule(train_number)
    except Exception:
        return None
    route = ((payload.get("data") or {}).get("route")) or []
    found = {}
    for stop in route:
        if not isinstance(stop, dict):
            continue
        station = stop.get("station") or {}
        code = str(station.get("code") or stop.get("stationCode") or "").upper()
        dist = None
        for key in ("distance", "distanceKm", "distanceFromOrigin"):
            dist = parse_number(stop.get(key))
            if dist is not None:
                break
        if code and dist is not None:
            found[code] = dist
    src, dst = str(source).upper(), str(destination).upper()
    if src in found and dst in found and found[src] != found[dst]:
        return abs(found[dst] - found[src])
    return None


def get_fare(train_number, source, destination, journey_date, class_code,
             quota="GN", distance_km=None, train_type="", train_name="",
             try_api=True):
    """
    Returns {"amount": int|None, "source": "railradar"|"estimate"|"unavailable",
             "class_code", "quota"}
    """
    quota = normalise_quota(quota)
    class_code = str(class_code or "").upper()
    result = {"class_code": class_code, "quota": quota,
              "amount": None, "source": "unavailable"}

    if try_api:
        try:
            payload = RailRadarClient().get_train_fare(
                train_number=train_number, source=source,
                destination=destination, journey_date=journey_date,
                class_code=class_code, quota_code=quota,
            )
            amount = extract_total_fare(payload)
            if amount:
                result.update(amount=int(round(amount)), source="railradar")
                return result
        except RailRadarError as error:
            logger.info("Live fare unavailable, using estimate: %s", error)
        except Exception:
            logger.exception("Unexpected fare API error")

    if not parse_number(distance_km):
        distance_km = distance_between_stations(train_number, source, destination)

    amount = estimate_fare(distance_km, class_code, quota,
                           train_type, train_name)
    if amount is not None:
        result.update(amount=amount, source="estimate")
    return result
