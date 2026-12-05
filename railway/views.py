
import hashlib
import logging
import re
from datetime import date

from django.core.cache import cache
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import render
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_GET

from .models import RailwayStation, RailwayTrain
from .services.railradar import RailRadarClient, RailRadarError
from .services import fare as fare_service


logger = logging.getLogger(__name__)


# ---------------------------------------------------------
# RAILWAY PAGES
# ---------------------------------------------------------

def railway_search_page(request):
    return render(request, "railway/search.html")


def train_schedule_page(request):
    return render(request, "railway/schedule.html")


@require_GET
def live_status_page(request):
    return render(request, "railway/live_status.html")


@require_GET
def pnr_status_page(request):
    return render(request, "railway/pnr_status.html")


# ---------------------------------------------------------
# STATION SEARCH API
# ---------------------------------------------------------

@require_GET
def station_search(request):
    query = request.GET.get("q", "").strip()

    if len(query) < 2:
        return JsonResponse({
            "results": [],
            "message": "Enter at least 2 characters."
        })

    stations = (
        RailwayStation.objects
        .filter(
            Q(code__icontains=query) |
            Q(name__icontains=query)
        )
        .order_by("name")[:15]
    )

    results = [
        {
            "code": station.code,
            "name": station.name,
            "label": f"{station.name} ({station.code})"
        }
        for station in stations
    ]

    return JsonResponse({
        "count": len(results),
        "results": results
    })


# ---------------------------------------------------------
# TRAIN SEARCH API
# ---------------------------------------------------------

@require_GET
def train_search(request):
    query = request.GET.get("q", "").strip()

    if len(query) < 2:
        return JsonResponse({
            "results": [],
            "message": "Enter at least 2 characters."
        })

    trains = (
        RailwayTrain.objects
        .filter(
            Q(number__icontains=query) |
            Q(name__icontains=query) |
            Q(train_type__icontains=query) |
            Q(category__icontains=query)
        )
        .order_by("number")[:30]
    )

    results = [
        {
            "number": train.number,
            "name": train.name,
            "train_type": train.train_type,
            "category": train.category
        }
        for train in trains
    ]

    return JsonResponse({
        "count": len(results),
        "results": results
    })


# ---------------------------------------------------------
# ROUTE SEARCH HELPERS
# ---------------------------------------------------------

def _route_cache_key(from_code, to_code, journey_date, live):
    raw_key = f"{from_code}:{to_code}:{journey_date}:{live}"
    digest = hashlib.sha256(raw_key.encode()).hexdigest()
    return f"railway_route_{digest}"


def _station_label(value, fallback):
    if isinstance(value, dict):
        name = value.get("name") or ""
        code = value.get("code") or ""

        if name and code:
            return f"{name} ({code})"

        return name or code or fallback

    if value:
        return str(value)

    return fallback


def _normalise_route_train(item):
    train = item.get("train") or {}
    source = item.get("from") or {}
    destination = item.get("to") or {}

    if not isinstance(train, dict):
        train = {}

    if not isinstance(source, dict):
        source = {}

    if not isinstance(destination, dict):
        destination = {}

    return {
        "number": str(train.get("number", "")),
        "name": train.get("name", ""),
        "train_type": train.get("type", ""),
        "run_days": train.get("runDays", []),
        "departure": source.get("departure"),
        "arrival": destination.get("arrival"),
        "departure_day": source.get("day"),
        "arrival_day": destination.get("day"),
        "distance": item.get("distance"),
        "distance_km": fare_service.parse_number(item.get("distance")),
        "duration": item.get("duration"),
        "duration_text": fare_service.format_duration(item.get("duration")),
        "total_halts": item.get("totalHaltsBetween"),
        "live": item.get("live"),
    }


def _attach_fares(results, quota):
    """Add approx. fares for every class (never cached: depends on quota)."""
    enriched = []
    for train in results:
        row = dict(train)
        row["fares"] = fare_service.estimate_all_classes(
            train.get("distance_km"), quota,
            train.get("train_type", ""), train.get("name", ""),
        )
        enriched.append(row)
    return enriched


# ---------------------------------------------------------
# BETWEEN STATIONS ROUTE SEARCH API
# ---------------------------------------------------------

@require_GET
def route_search(request):
    from_code = request.GET.get("from", "").strip().upper()
    to_code = request.GET.get("to", "").strip().upper()
    date_value = request.GET.get("date", "").strip()
    quota = fare_service.normalise_quota(request.GET.get("quota", "GN"))

    live = request.GET.get("live", "false").lower() in (
        "1", "true", "yes"
    )

    if not from_code or not to_code or not date_value:
        return JsonResponse({
            "success": False,
            "message": "From station, destination station and date are required."
        }, status=400)

    if from_code == to_code:
        return JsonResponse({
            "success": False,
            "message": "Source and destination must be different."
        }, status=400)

    journey_date = parse_date(date_value)

    if journey_date is None:
        return JsonResponse({
            "success": False,
            "message": "Invalid date. Use YYYY-MM-DD."
        }, status=400)

    valid_codes = set(
        RailwayStation.objects.filter(
            code__in=[from_code, to_code]
        ).values_list("code", flat=True)
    )

    if from_code not in valid_codes or to_code not in valid_codes:
        return JsonResponse({
            "success": False,
            "message": "One or both station codes are not in the local directory."
        }, status=400)

    cache_key = _route_cache_key(
        from_code, to_code, date_value, live
    )

    cached_data = cache.get(cache_key)

    if cached_data is not None:
        cached_data = dict(cached_data)
        cached_data["results"] = _attach_fares(cached_data["results"], quota)
        cached_data["quota"] = quota
        return JsonResponse({
            "success": True,
            "cached": True,
            **cached_data
        })

    try:
        client = RailRadarClient()

        payload = client.get_trains_between(
            from_code=from_code,
            to_code=to_code,
            journey_date=date_value,
            live=live,
            by_city=True
        )

        data = payload.get("data", {})

        if not isinstance(data, dict):
            raise RailRadarError("Unexpected route data format.")

        trains = data.get("trains", [])

        if not isinstance(trains, list):
            raise RailRadarError("Unexpected train list format.")

        results = [
            _normalise_route_train(item)
            for item in trains
            if isinstance(item, dict)
        ]

        response_data = {
            "from": _station_label(data.get("from"), from_code),
            "to": _station_label(data.get("to"), to_code),
            "from_code": from_code,
            "to_code": to_code,
            "date": date_value,
            "count": len(results),
            "results": results,
            "live_requested": live,
        }

        cache.set(
            cache_key,
            response_data,
            300 if live else 21600
        )

        response_data = dict(response_data)
        response_data["results"] = _attach_fares(results, quota)
        response_data["quota"] = quota

        return JsonResponse({
            "success": True,
            "cached": False,
            **response_data
        })

    except RailRadarError as error:
        return JsonResponse({
            "success": False,
            "message": str(error),
            "results": []
        }, status=502)

    except Exception:
        logger.exception("Unexpected route search error")

        return JsonResponse({
            "success": False,
            "message": "Unexpected error while searching trains.",
            "results": []
        }, status=500)


# ---------------------------------------------------------
# TRAIN SCHEDULE API
# ---------------------------------------------------------

def _schedule_cache_key(train_number, halts_only):
    raw_key = f"{train_number}:{halts_only}"
    digest = hashlib.sha256(raw_key.encode()).hexdigest()
    return f"railway_schedule_{digest}"


def _route_distance(route):
    """Largest distance value found in a schedule route (km from origin)."""
    best = None
    for stop in route:
        if not isinstance(stop, dict):
            continue
        for key in ("distance", "distanceKm", "distanceFromOrigin"):
            value = fare_service.parse_number(stop.get(key))
            if value is not None and (best is None or value > best):
                best = value
    return best


@require_GET
def fare_api(request):
    """Fare for ONE train + class. Live RailRadar fare, else estimate."""
    train_number = request.GET.get("train", "").strip()
    from_code = request.GET.get("from", "").strip().upper()
    to_code = request.GET.get("to", "").strip().upper()
    date_value = request.GET.get("date", "").strip()
    class_code = request.GET.get("class", "").strip().upper()
    quota = fare_service.normalise_quota(request.GET.get("quota", "GN"))
    distance = fare_service.parse_number(request.GET.get("distance"))
    live = request.GET.get("live", "true").lower() in ("1", "true", "yes")

    if not (train_number.isdigit() and from_code and to_code and class_code):
        return JsonResponse({
            "success": False,
            "message": "Train, stations and class are required."
        }, status=400)

    if class_code not in fare_service.CLASS_NAMES:
        return JsonResponse({
            "success": False, "message": "Unknown travel class."
        }, status=400)

    cache_key = "railway_fare_" + hashlib.sha256(
        f"{train_number}:{from_code}:{to_code}:{date_value}:"
        f"{class_code}:{quota}".encode()
    ).hexdigest()

    cached = cache.get(cache_key)
    if cached is not None:
        return JsonResponse({"success": True, "cached": True, **cached})

    result = fare_service.get_fare(
        train_number, from_code, to_code, date_value, class_code, quota,
        distance_km=distance,
        train_type=request.GET.get("type", ""),
        train_name=request.GET.get("name", ""),
        try_api=live,
    )

    if result["amount"] is None:
        return JsonResponse({
            "success": False,
            "message": "Fare is not available for this train right now. "
                       "Please check IRCTC."
        }, status=404)

    result["fare_text"] = fare_service.format_rupees(result["amount"])
    result["class_name"] = fare_service.CLASS_NAMES.get(class_code, class_code)
    cache.set(cache_key, result, 3600 if result["source"] == "railradar" else 600)
    return JsonResponse({"success": True, "cached": False, **result})


@require_GET
def train_schedule_api(request):
    train_number = request.GET.get("number", "").strip()

    halts_only = request.GET.get("haltsOnly", "false").lower() in (
        "1", "true", "yes"
    )

    if not train_number.isdigit():
        return JsonResponse({
            "success": False,
            "message": "Enter a valid numeric train number."
        }, status=400)

    cache_key = _schedule_cache_key(
        train_number,
        halts_only
    )

    cached_data = cache.get(cache_key)

    if cached_data is not None:
        return JsonResponse({
            "success": True,
            "cached": True,
            **cached_data
        })

    try:
        client = RailRadarClient()

        payload = client.get_train_schedule(
            train_number,
            halts_only=halts_only
        )

        data = payload.get("data")

        if not isinstance(data, dict):
            raise RailRadarError(
                "Unexpected train schedule response."
            )

        train = data.get("train") or {}
        route = data.get("route") or []

        if not isinstance(route, list):
            raise RailRadarError(
                "Unexpected train route format."
            )

        total_km = fare_service.parse_number(train.get("distance"))
        if total_km is None and route:
            total_km = _route_distance(route)
        response_data = {
            "train": train,
            "distance_km": total_km,
            "fares": fare_service.estimate_all_classes(
                total_km, "GN", train.get("type", ""), train.get("name", "")),
            "route": route,
            "count": len(route),
            "halts_only": halts_only,
            "meta": payload.get("meta", {}),
        }

        cache.set(cache_key, response_data, 43200)

        return JsonResponse({
            "success": True,
            "cached": False,
            **response_data
        })

    except RailRadarError as error:
        return JsonResponse({
            "success": False,
            "message": str(error),
            "results": []
        }, status=502)

    except Exception:
        logger.exception("Unexpected train schedule error")

        return JsonResponse({
            "success": False,
            "message": "Unexpected error while loading train schedule.",
            "results": []
        }, status=500)


# ---------------------------------------------------------
# LIVE TRAIN STATUS API
# ---------------------------------------------------------

@require_GET
def live_status_api(request):
    train_number = request.GET.get("number", "").strip()
    journey_date = request.GET.get("date", "").strip()

    if not re.fullmatch(r"\d{5}", train_number):
        return JsonResponse({
            "success": False,
            "message": "Please enter a valid 5-digit train number.",
        }, status=400)

    if journey_date:
        try:
            parsed_date = date.fromisoformat(journey_date)

            if parsed_date < date.today():
                return JsonResponse({
                    "success": False,
                    "message": "Journey date cannot be in the past.",
                }, status=400)

        except ValueError:
            return JsonResponse({
                "success": False,
                "message": "Invalid journey date. Use YYYY-MM-DD.",
            }, status=400)

    cache_key = f"railway_live_{train_number}_{journey_date or 'auto'}"

    cached_data = cache.get(cache_key)

    if cached_data is not None:
        return JsonResponse({
            **cached_data,
            "cached": True
        })

    try:
        client = RailRadarClient()

        payload = client.get_live_status(
            train_number,
            journey_date or None
        )

        data = payload.get("data") or {}

        if not isinstance(data, dict):
            raise RailRadarError("Unexpected live status response.")

        train = data.get("train") or {}
        current = data.get("currentLocation") or {}
        previous = data.get("previousHalt") or {}
        next_halt = data.get("nextHalt") or {}

        if not isinstance(train, dict):
            train = {}

        if not isinstance(current, dict):
            current = {}

        if not isinstance(previous, dict):
            previous = {}

        if not isinstance(next_halt, dict):
            next_halt = {}

        source = train.get("source") or {}
        destination = train.get("destination") or {}

        if not isinstance(source, dict):
            source = {}

        if not isinstance(destination, dict):
            destination = {}

        route = data.get("route") or []

        if not isinstance(route, list):
            route = []

        clean_route = []

        for stop in route:
            if not isinstance(stop, dict):
                continue

            clean_route.append({
                "sequence": stop.get("sequence"),
                "station_code": stop.get("stationCode") or "",
                "station_name": stop.get("stationName") or "Unknown Station",
                "status": stop.get("status") or "scheduled",
                "is_halt": stop.get("isHalt"),
                "scheduled_arrival": stop.get("scheduledArrival"),
                "scheduled_departure": stop.get("scheduledDeparture"),
                "actual_arrival": stop.get("actualArrival"),
                "actual_departure": stop.get("actualDeparture"),
                "delay_arrival": stop.get("delayArrival"),
                "delay_departure": stop.get("delayDeparture"),
                "distance": stop.get("distance"),
                "platform": stop.get("platform"),
            })

        result = {
            "success": True,
            "train": {
                "number": str(
                    data.get("trainNumber") or
                    train.get("number") or
                    train_number
                ),
                "name": (
                    data.get("trainName") or
                    train.get("name") or
                    "Train"
                ),
                "source": source.get("name", ""),
                "destination": destination.get("name", ""),
            },
            "journey_date": data.get("startDate") or journey_date,
            "status": data.get("status") or "unknown",
            "delay_minutes": data.get("delayMinutes"),
            "last_updated": data.get("lastUpdatedAt"),
            "current_location": {
                "station_code": current.get("stationCode"),
                "status": current.get("status"),
                "speed": current.get("speedKmh"),
                "sequence": current.get("sequence"),
            },
            "previous_halt": {
                "code": previous.get("stationCode"),
                "name": previous.get("stationName"),
            },
            "next_halt": {
                "code": next_halt.get("stationCode"),
                "name": next_halt.get("stationName"),
                "distance": next_halt.get("distance"),
            },
            "route": clean_route,
            "is_live": data.get("isLive", False),
            "tracking_mode": data.get("trackingMode", "unknown"),
            "source": (payload.get("meta") or {}).get(
                "source", "RailRadar"
            ),
            "cached": False,
        }

        cache.set(cache_key, result, 60)

        return JsonResponse(result)

    except RailRadarError as error:
        return JsonResponse({
            "success": False,
            "message": str(error),
        }, status=502)

    except Exception:
        logger.exception("Unexpected live status error")

        return JsonResponse({
            "success": False,
            "message": "Unable to fetch live train status right now.",
        }, status=500)


# ---------------------------------------------------------
# PNR STATUS API
# ---------------------------------------------------------

@require_GET
def pnr_status_api(request):
    pnr_number = request.GET.get("pnr", "").strip()

    if not re.fullmatch(r"\d{10}", pnr_number):
        return JsonResponse({
            "success": False,
            "message": "Please enter a valid 10-digit PNR number.",
        }, status=400)

    cache_key = f"railway_pnr_{pnr_number}"

    cached_data = cache.get(cache_key)

    if cached_data is not None:
        return JsonResponse({
            **cached_data,
            "cached": True
        })

    try:
        client = RailRadarClient()
        payload = client.get_pnr_status(pnr_number)

        data = payload.get("data") or {}

        if not isinstance(data, dict):
            raise RailRadarError("Unexpected PNR response format.")

        train = data.get("train") or {}
        journey = data.get("journey") or {}
        charting = data.get("charting") or {}
        passengers = data.get("passengers") or []

        if not isinstance(train, dict):
            train = {}

        if not isinstance(journey, dict):
            journey = {}

        if not isinstance(charting, dict):
            charting = {}

        if not isinstance(passengers, list):
            passengers = []

        source = train.get("source") or {}
        destination = train.get("destination") or {}
        boarding = train.get("boardingPoint") or {}
        reservation = train.get("reservationUpto") or {}

        def station_name(value):
            if isinstance(value, dict):
                return value.get("name") or value.get("code") or ""

            return ""

        clean_passengers = []

        for passenger in passengers:
            if not isinstance(passenger, dict):
                continue

            clean_passengers.append({
                "passenger_number": passenger.get("passengerNumber"),
                "booking_status": passenger.get("bookingStatus"),
                "current_status": passenger.get("currentStatus"),
                "coach": passenger.get("coach"),
                "berth_number": passenger.get("berthNumber"),
                "berth_code": passenger.get("berthCode"),
                "is_confirmed": passenger.get("isConfirmed"),
                "is_rac": passenger.get("isRAC"),
                "is_waitlisted": passenger.get("isWaitlisted"),
                "is_cancelled": passenger.get("isCancelled"),
            })

        result = {
            "success": True,
            "pnr_number": str(data.get("pnrNumber") or pnr_number),
            "train": {
                "number": str(train.get("number") or ""),
                "name": train.get("name") or "Train",
                "source": station_name(source),
                "destination": station_name(destination),
                "boarding_point": station_name(boarding),
                "reservation_upto": station_name(reservation),
            },
            "journey": {
                "date": journey.get("date"),
                "class": journey.get("class"),
                "quota": journey.get("quota"),
                "booking_fare": journey.get("bookingFare"),
            },
            "charting": {
                "is_prepared": charting.get("isPrepared"),
                "status": charting.get("status"),
                "chart_url": charting.get("chartUrl"),
            },
            "passengers": clean_passengers,
            "source": (payload.get("meta") or {}).get(
                "source", "RailRadar"
            ),
            "cached": False,
        }

        cache.set(cache_key, result, 60)

        return JsonResponse(result)

    except RailRadarError as error:
        return JsonResponse({
            "success": False,
            "message": str(error),
        }, status=502)

    except Exception:
        logger.exception("Unexpected PNR status error")

        return JsonResponse({
            "success": False,
            "message": "Unable to fetch PNR status right now.",
        }, status=500)
