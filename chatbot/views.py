import logging
import re
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from bookings.models import Booking, Passenger
from railway.models import RailwayStation
from railway.services import fare as fare_service
from railway.services.railradar import RailRadarClient, RailRadarError

from .ai import ask_gemini
from .models import ChatMessage, Conversation
from .nlp import (
    clean_place, extract_date, extract_route, is_greeting,
    looks_like_new_request, normalise, parse_gender, valid_place,
)

logger = logging.getLogger(__name__)

CANCEL_WORDS = {"cancel", "cancel booking", "stop", "start over", "exit",
                "reset", "quit", "cancel karo", "band karo"}
FLOW_KEYS = ("pending_route", "pending_station", "route", "booking",
             "awaiting", "awaiting_pnr", "doc_mode")

HELP_TEXT = (
    "Main ye sab kar sakta hoon / I can help with:\n"
    "• 🚆 Train search + ticket fare — e.g. **Delhi to Lucknow 15 Dec**\n"
    "• 🎫 Booking preparation — say **book ticket**\n"
    "• 📍 PNR status — send your 10-digit PNR\n"
    "• 🕒 Live status — **live status 12004**\n"
    "• 📋 Schedule — **schedule 12004**\n"
    "• 🎟️ Saved bookings — **my bookings**\n"
    "• 📄 Questions about your uploaded documents\n\n"
    "Try: **Delhi to Lucknow tomorrow**"
)

# City -> main stations first (these exist in the synced station table).
CITY_ALIASES = {
    "delhi": ["NDLS", "DLI", "NZM", "ANVT", "DEE"],
    "new delhi": ["NDLS"], "old delhi": ["DLI"],
    "lucknow": ["LKO", "LJN"],
    "mumbai": ["CSMT", "BCT", "LTT", "BDTS", "DR"],
    "bombay": ["CSMT", "BCT", "LTT", "BDTS", "DR"],
    "kolkata": ["HWH", "SDAH", "KOAA"], "calcutta": ["HWH", "SDAH", "KOAA"],
    "howrah": ["HWH"],
    "chennai": ["MAS", "MS"],
    "bangalore": ["SBC", "YPR"], "bengaluru": ["SBC", "YPR"],
    "hyderabad": ["SC", "HYB", "KCG"], "secunderabad": ["SC"],
    "pune": ["PUNE"], "ahmedabad": ["ADI"], "jaipur": ["JP"],
    "patna": ["PNBE"], "varanasi": ["BSB", "BSBS"], "banaras": ["BSBS", "BSB"],
    "kanpur": ["CNB"], "bhopal": ["BPL", "HBJ"], "agra": ["AGC"],
    "nagpur": ["NGP"], "bhubaneswar": ["BBS"], "guwahati": ["GHY"],
    "jammu": ["JAT"], "amritsar": ["ASR"], "chandigarh": ["CDG"],
    "dehradun": ["DDN"], "haridwar": ["HW"],
    "prayagraj": ["PRYJ"], "allahabad": ["ALD", "PRYJ"],
    "gorakhpur": ["GKP"], "indore": ["INDB"], "ranchi": ["RNC"],
    "gwalior": ["GWL"], "jodhpur": ["JU"],
    "visakhapatnam": ["VSKP"], "vizag": ["VSKP"], "vijayawada": ["BZA"],
    "trivandrum": ["TVC"], "thiruvananthapuram": ["TVC"],
    "ernakulam": ["ERS"], "kochi": ["ERS"], "cochin": ["ERS"],
    "coimbatore": ["CBE"], "madurai": ["MDU"], "solapur": ["SUR"],
    "goa": ["MAO", "VSG", "KRMI", "THVM"], "madgaon": ["MAO"],
    "margao": ["MAO"], "vasco": ["VSG"],
    "kota": ["KOTA"], "surat": ["ST"], "nashik": ["NK"], "nasik": ["NK"],
    "udaipur": ["UDZ"], "mysore": ["MYS"], "mysuru": ["MYS"],
    "mangalore": ["MAQ"], "mangaluru": ["MAQ"], "ajmer": ["AII"],
    "raipur": ["R"], "bilaspur": ["BSP"], "jabalpur": ["JBP"],
    "ujjain": ["UJN"], "siliguri": ["NJP"], "jalandhar": ["JRC", "JUC"],
    "ludhiana": ["LDH"], "ambala": ["UMB"], "dhanbad": ["DHN"],
    "jamshedpur": ["TATA"], "cuttack": ["CTC"], "puri": ["PURI"],
    "bikaner": ["BKN"], "salem": ["SA"], "ratlam": ["RTM"],
    "saharanpur": ["SRE"], "durg": ["DURG"], "asansol": ["ASN"],
}
JUNK_NAME_PARTS = ("siding", "cabin", "cods", "cvds", "yard", "depot",
                   "workshop", "colony", "goods", "halt", "carriage",
                   "shed", "military")


# ------------------------------------------------------------------
# generic helpers
# ------------------------------------------------------------------
def chat_url(conversation):
    return reverse("chatbot:chat_detail",
                   kwargs={"conversation_id": conversation.conversation_id})


def get_state(request, conversation):
    return request.session.get(f"travelmate_{conversation.conversation_id}", {})


def save_state(request, conversation, state):
    request.session[f"travelmate_{conversation.conversation_id}"] = state
    request.session.modified = True


def clear_route_flow(state):
    for key in ("pending_route", "pending_station", "route", "awaiting"):
        state.pop(key, None)


def friendly_api_error(error):
    text = str(error)
    if "API_KEY missing" in text:
        return ("⚙️ Railway data is not configured yet. Add "
                "`RAILRADAR_API_KEY` to the project's `.env` file and "
                "restart the server.")
    if "PLAN_UPGRADE_REQUIRED" in text:
        return ("🔒 This feature needs a paid RailRadar plan, so I can't "
                "fetch it on the current free plan.")
    return f"⚠️ Railway service problem: {text}"


# ------------------------------------------------------------------
# stations
# ------------------------------------------------------------------
def get_station_matches(text):
    query = (text or "").strip()
    if not query:
        return []

    key = normalise(query)
    codes = CITY_ALIASES.get(key)
    if codes:
        found = {s.code: s for s in RailwayStation.objects.filter(code__in=codes)}
        ordered = [found[c] for c in codes if c in found]
        if ordered:
            return ordered

    if re.fullmatch(r"[A-Za-z0-9]{1,6}", query):
        by_code = RailwayStation.objects.filter(code=query.upper()).first()
        if by_code:
            return [by_code]

    exact = list(RailwayStation.objects.filter(name__iexact=query)[:5])
    if exact:
        return exact

    candidates = list(
        RailwayStation.objects.filter(
            Q(name__icontains=query) | Q(code__iexact=query)
        ).order_by("name")[:300]
    )
    if not any(part in key for part in JUNK_NAME_PARTS):
        cleaned = [s for s in candidates
                   if not any(p in s.name.lower() for p in JUNK_NAME_PARTS)]
        candidates = cleaned or candidates

    candidates.sort(key=lambda s: (not s.name.lower().startswith(key), len(s.name)))
    return candidates[:6]


def format_station_choices(text, matches):
    rows = "\n".join(
        f"{i}. **{m.name} ({m.code})**" if hasattr(m, "name")
        else f"{i}. **{m['name']} ({m['code']})**"
        for i, m in enumerate(matches, 1)
    )
    return (f"I found these stations for **{text}**:\n\n{rows}\n\n"
            "Reply with the **number** (e.g. 1) or the station code. "
            "Type **cancel** to stop.")


def station_dict(station):
    return {"name": station.name, "code": station.code}


# ------------------------------------------------------------------
# train search
# ------------------------------------------------------------------
def pretty_date(iso_value):
    try:
        return date.fromisoformat(iso_value).strftime("%d %b %Y")
    except (TypeError, ValueError):
        return str(iso_value)


def search_trains(source, destination, journey_date):
    try:
        payload = RailRadarClient().get_trains_between(
            from_code=source["code"], to_code=destination["code"],
            journey_date=journey_date, live=False, by_city=True,
        )
    except RailRadarError as error:
        logger.warning("Train search failed: %s", error)
        return None, friendly_api_error(error)
    except Exception:
        logger.exception("Train search error")
        return None, "Unable to search trains right now. Please try again."

    trains = (payload.get("data") or {}).get("trains") or []
    if not isinstance(trains, list):
        return None, "Unexpected train response from provider."

    results = []
    for item in trains[:20]:
        if not isinstance(item, dict):
            continue
        train = item.get("train") or {}
        start = item.get("from") or {}
        end = item.get("to") or {}
        number = str(train.get("number") or "").strip()
        if not number:
            continue
        results.append({
            "number": number,
            "name": train.get("name") or "Train",
            "type": train.get("type") or "",
            "departure": start.get("departure") or "N/A",
            "arrival": end.get("arrival") or "N/A",
            "duration": fare_service.format_duration(item.get("duration")),
            "distance_km": fare_service.parse_number(item.get("distance")),
        })

    return {
        "from_code": source["code"], "from_name": source["name"],
        "to_code": destination["code"], "to_name": destination["name"],
        "date": journey_date, "trains": results,
    }, None


def format_train_results(data):
    if not data["trains"]:
        return ("No trains were returned for this route and date. "
                "Please try another date or nearby station.")
    lines = [
        "🚆 **Trains found**",
        f"{data['from_name']} ({data['from_code']}) → "
        f"{data['to_name']} ({data['to_code']})",
        f"📅 {pretty_date(data['date'])}",
        "",
    ]
    for i, t in enumerate(data["trains"][:10], 1):
        fares = fare_service.estimate_all_classes(
            t["distance_km"], "GN", t["type"], t["name"])
        fare_line = " · ".join(f"{f['class_code']} {f['fare_text']}" for f in fares)
        lines.append(
            f"{i}. **{t['number']} – {t['name']}**\n"
            f"🕒 {t['departure']} → {t['arrival']} ({t['duration']})\n"
            f"💰 {fare_line or 'Fare: check IRCTC'}\n"
        )
    lines.append(
        "Fares are **approx. per adult (General quota)**.\n"
        "Send the **train number** (or its list number) to continue "
        "with booking details.")
    return "\n".join(lines)


# ------------------------------------------------------------------
# route flow  (source -> destination -> date -> search)
# ------------------------------------------------------------------
def start_route(state, src_text, dst_text, journey_date=None):
    clear_route_flow(state)
    state["pending_route"] = {"from_text": src_text, "to_text": dst_text}
    if journey_date:
        state["pending_route"]["date"] = journey_date.isoformat()


def resolve_station(state, field):
    route = state["pending_route"]
    text = route.get(f"{field}_text", "")
    matches = get_station_matches(text)
    if not matches:
        route.pop(f"{field}_text", None)
        state["awaiting"] = field
        return (f"I couldn't find **{text}**. Please enter another city, "
                "station name or station code.")
    if len(matches) > 1:
        state.pop("awaiting", None)
        state["pending_station"] = {
            "field": field, "matches": [station_dict(m) for m in matches]}
        return format_station_choices(text, matches)
    route[f"{field}_station"] = station_dict(matches[0])
    return None


def advance_route(state):
    route = state.setdefault("pending_route", {})
    prompts = {
        "from": "Where are you starting from? Enter your **source city or station** (e.g. Delhi).",
        "to": "Great! Now enter your **destination city or station** (e.g. Lucknow).",
    }
    for field in ("from", "to"):
        if not route.get(f"{field}_station"):
            if not route.get(f"{field}_text"):
                state["awaiting"] = field
                return prompts[field]
            message = resolve_station(state, field)
            if message:
                return message

    if route["from_station"]["code"] == route["to_station"]["code"]:
        clear_route_flow(state)
        return "Source and destination must be different. Please start again."

    if not route.get("date"):
        state["awaiting"] = "date"
        return ("When do you want to travel? Enter the **journey date** "
                "(e.g. 15 Dec, 15/12/2026, tomorrow).")

    state.pop("awaiting", None)
    data, error = search_trains(route["from_station"], route["to_station"], route["date"])
    state.pop("pending_route", None)
    state.pop("pending_station", None)
    if error:
        return error
    state["route"] = data
    return format_train_results(data)


def handle_pending_station(question, text, state):
    pending = state.get("pending_station")
    matches, field = pending.get("matches", []), pending.get("field")
    selected = None

    if text.isdigit() and 1 <= int(text) <= len(matches):
        selected = matches[int(text) - 1]
    else:
        for st in matches:
            if text in (normalise(st["code"]), normalise(st["name"])):
                selected = st
                break
        if not selected and text:
            partial = [st for st in matches
                       if text in normalise(st["name"])
                       or normalise(st["code"]).startswith(text)]
            if len(partial) == 1:
                selected = partial[0]
    if not selected:
        # user pasted "New Delhi (NDLS)" from the list
        for token in re.findall(r"[A-Za-z0-9]+", question):
            hit = [st for st in matches if st["code"] == token.upper()]
            if hit and token.isupper():
                selected = hit[0]
                break
    route = state.get("pending_route")
    if selected and route and field in ("from", "to"):
        route[f"{field}_station"] = selected
        state.pop("pending_station", None)
        return advance_route(state)

    given_date = extract_date(question)[0]
    if given_date and route and not extract_route(question):
        route["date"] = given_date.isoformat()
        return ("Date noted ✅ Now please pick the station:\n\n" +
                format_station_choices(route.get(f"{field}_text", ""), matches))

    if looks_like_new_request(question):
        state.pop("pending_station", None)
        state.pop("pending_route", None)
        return None  # let the normal handlers deal with it

    candidate = clean_place(question)
    if route and field in ("from", "to") and valid_place(candidate) and not text.isdigit():
        route[f"{field}_text"] = candidate
        route.pop(f"{field}_station", None)
        state.pop("pending_station", None)
        return advance_route(state)

    return (f"Please reply with a number from **1 to {len(matches)}** "
            "or the station code. Type **cancel** to stop.")


# ------------------------------------------------------------------
# PNR / live status / schedule
# ------------------------------------------------------------------
def get_pnr_response(pnr):
    try:
        payload = RailRadarClient().get_pnr_status(pnr)
    except RailRadarError as error:
        return (f"{friendly_api_error(error)}\n\nYou can also check PNR on:\n"
                "• https://www.irctc.co.in/\n"
                "• https://enquiry.indianrail.gov.in/ntes/")
    data = payload.get("data") or {}
    train = data.get("train") or {}
    journey = data.get("journey") or {}
    lines = [f"🎟️ **PNR {pnr}**", ""]
    lines.append(f"Train: {train.get('number', '')} – {train.get('name', '')}")
    if journey.get("date"):
        lines.append(f"Date: {journey.get('date')}")
    if journey.get("class"):
        lines.append(f"Class: {journey.get('class')}  Quota: {journey.get('quota', '-')}")
    if journey.get("bookingFare"):
        lines.append(f"💰 Booking fare: ₹{journey.get('bookingFare')}")
    for p in data.get("passengers") or []:
        if isinstance(p, dict):
            lines.append(
                f"• Passenger {p.get('passengerNumber', '')}: "
                f"{p.get('currentStatus') or p.get('bookingStatus') or 'N/A'}"
                f" {p.get('coach') or ''} {p.get('berthNumber') or ''}".rstrip())
    return "\n".join(lines)


def place_label(value):
    if isinstance(value, dict):
        return value.get("name") or value.get("code") or ""
    return str(value or "")


def get_live_status_response(number):
    try:
        payload = RailRadarClient().get_live_status(number)
    except RailRadarError as error:
        return friendly_api_error(error)
    data = payload.get("data") or {}
    train = data.get("train") or {}
    cur = data.get("currentLocation") or {}
    nxt = data.get("nextHalt") or {}
    prev = data.get("previousHalt") or {}
    delay = data.get("delayMinutes")
    lines = [f"📍 **{data.get('trainNumber') or number} – "
             f"{data.get('trainName') or train.get('name') or 'Train'}**", ""]
    lines.append(f"Status: {data.get('status', 'unknown')}")
    if delay is not None:
        lines.append(f"Delay: {delay} min" if delay else "Running on time ✅")
    if cur.get("stationCode"):
        lines.append(f"Current: {cur.get('stationCode')} ({cur.get('status', '')})")
    if prev.get("stationName"):
        lines.append(f"Last halt: {prev.get('stationName')}")
    if nxt.get("stationName"):
        lines.append(f"Next halt: {nxt.get('stationName')}")
    return "\n".join(lines)


def get_schedule_response(number):
    try:
        payload = RailRadarClient().get_train_schedule(number, halts_only=True)
    except RailRadarError as error:
        return friendly_api_error(error)
    data = payload.get("data") or {}
    train = data.get("train") or {}
    route = [s for s in (data.get("route") or []) if isinstance(s, dict)]
    total_km = fare_service.parse_number(train.get("distance"))
    lines = [f"📋 **{train.get('number') or number} – {train.get('name') or 'Train'}**"]
    lines.append(f"{place_label(train.get('source'))} → {place_label(train.get('destination'))}")
    if total_km:
        lines.append(f"Distance: {int(total_km)} km")
        fares = fare_service.estimate_all_classes(
            total_km, "GN", train.get("type", ""), train.get("name", ""))
        if fares:
            lines.append("💰 Approx. full-journey fare: " +
                         " · ".join(f"{f['class_code']} {f['fare_text']}" for f in fares))
    lines.append("")
    for stop in route[:15]:
        st = stop.get("station") or {}
        lines.append(f"• {st.get('name') or stop.get('stationName', '')} "
                     f"({st.get('code') or stop.get('stationCode', '')}) – "
                     f"{stop.get('arrival') or '—'} / {stop.get('departure') or '—'}")
    if len(route) > 15:
        lines.append(f"…and {len(route) - 15} more stops "
                     "(see full list on the Schedule page).")
    return "\n".join(lines)


# ------------------------------------------------------------------
# documents (RAG) - imported lazily so a missing chromadb never breaks chat
# ------------------------------------------------------------------
def ask_documents(question, user):
    try:
        from rag.qa import answer_document_question
        result = answer_document_question(question=question, user_id=user.pk, top_k=5)
        return (result.get("answer") or
                "I couldn't find an answer in your uploaded documents."), result.get("sources", [])
    except ImportError:
        return ("📄 Document search is not installed. Run "
                "`pip install -r requirements.txt` and restart the server."), []
    except Exception as error:
        logger.warning("Document QA failed: %s", error)
        return f"📄 Document search is unavailable right now ({error}).", []


# ------------------------------------------------------------------
# booking flow
# ------------------------------------------------------------------
def begin_booking(state, train):
    route = state["route"]
    classes, _, _ = fare_service.train_profile(train["type"], train["name"])
    state["booking"] = {
        "train_number": train["number"], "train_name": train["name"],
        "train_type": train["type"], "distance_km": train["distance_km"],
        "source_code": route["from_code"], "source_name": route["from_name"],
        "destination_code": route["to_code"], "destination_name": route["to_name"],
        "journey_date": route["date"], "classes": classes,
        "passengers": [], "step": "class",
    }
    fares = fare_service.estimate_all_classes(
        train["distance_km"], "GN", train["type"], train["name"])
    fare_lines = "\n".join(
        f"• **{f['class_code']}** – {f['class_name']}: ~{f['fare_text']}" for f in fares)
    return (f"✅ Selected **{train['number']} – {train['name']}**\n"
            f"{route['from_name']} → {route['to_name']} · {pretty_date(route['date'])}\n\n"
            f"Choose your travel class:\n{fare_lines or ', '.join(classes)}\n\n"
            "Reply with the class code (e.g. **" + classes[0] + "**).")


def fare_summary(booking):
    result = fare_service.get_fare(
        booking["train_number"], booking["source_code"], booking["destination_code"],
        booking["journey_date"], booking["travel_class"], booking["quota"],
        distance_km=booking.get("distance_km"), train_type=booking.get("train_type", ""),
        train_name=booking["train_name"],
    )
    booking["fare_per_passenger"] = result["amount"]
    booking["fare_source"] = result["source"]
    if result["amount"] is None:
        return "💰 Fare is not available right now – please check IRCTC."
    tag = "live fare ✅" if result["source"] == "railradar" else "approx. estimate"
    return (f"💰 **Fare per passenger: {fare_service.format_rupees(result['amount'])}** "
            f"({tag})\nClass {booking['travel_class']} · "
            f"{fare_service.QUOTA_NAMES.get(booking['quota'], booking['quota'])} quota")


def booking_review(booking):
    count = booking["count"]
    per = booking.get("fare_per_passenger")
    total = per * count if per is not None else None
    people = "\n".join(
        f"  {i}. {p['name']}, {p['age']}, {dict(M='Male', F='Female', O='Other')[p['gender']]}"
        for i, p in enumerate(booking["passengers"], 1))
    return (
        "📋 **Booking review**\n\n"
        f"Train: {booking['train_number']} – {booking['train_name']}\n"
        f"Route: {booking['source_name']} → {booking['destination_name']}\n"
        f"Date: {pretty_date(booking['journey_date'])}\n"
        f"Class: {booking['travel_class']} · Quota: "
        f"{fare_service.QUOTA_NAMES.get(booking['quota'])}\n"
        f"Passengers ({count}):\n{people}\n"
        f"💰 Total fare: **{fare_service.format_rupees(total) if total is not None else 'check IRCTC'}**"
        + (f" ({count} × {fare_service.format_rupees(per)}, approx.)" if total is not None else "")
        + "\n\nReply **CONFIRM** to save this TravelMate record or **CANCEL** to stop.")


def handle_booking_step(request, state, question, text):
    booking = state["booking"]
    step = booking.get("step")

    if step == "class":
        code = text.upper()
        if code not in booking["classes"]:
            return "Please choose one of: **" + ", ".join(booking["classes"]) + "**"
        booking["travel_class"] = code
        booking["step"] = "quota"
        return ("Choose quota: **GENERAL, TATKAL, PREMIUM TATKAL, LADIES** "
                "or **SENIOR CITIZEN**")

    if step == "quota":
        quota = fare_service.QUOTA_ALIASES.get(text.upper())
        if not quota:
            return "Please choose GENERAL, TATKAL, PREMIUM TATKAL, LADIES or SENIOR CITIZEN."
        booking["quota"] = quota
        booking["step"] = "count"
        return fare_summary(booking) + "\n\nHow many passengers? (1 to 6)"

    if step == "count":
        if not text.isdigit() or not 1 <= int(text) <= 6:
            return "Please enter a number between 1 and 6."
        booking["count"] = int(text)
        booking["step"] = "name"
        return "Enter **passenger 1** full name."

    index = len(booking["passengers"]) + 1

    if step == "name":
        if len(question.strip()) < 2:
            return "Please enter a valid passenger name."
        booking["current"] = {"name": question.strip()[:100]}
        booking["step"] = "age"
        return f"Age of passenger {index}?"

    if step == "age":
        if not question.strip().isdigit() or not 1 <= int(question) <= 120:
            return "Enter a valid age between 1 and 120."
        booking["current"]["age"] = int(question)
        booking["step"] = "gender"
        return f"Gender of passenger {index}? (**Male / Female / Other**)"

    if step == "gender":
        gender = parse_gender(text)
        if not gender:
            return "Please enter Male, Female or Other."
        booking["current"]["gender"] = gender
        booking["passengers"].append(booking.pop("current"))
        if len(booking["passengers"]) < booking["count"]:
            booking["step"] = "name"
            return f"Enter **passenger {len(booking['passengers']) + 1}** full name."
        booking["step"] = "confirm"
        return booking_review(booking)

    if step == "confirm":
        if text not in ("confirm", "yes", "confirm booking", "haan", "ok"):
            return "Reply **CONFIRM** to save or **CANCEL** to stop."
        per = booking.get("fare_per_passenger")
        try:
            record = Booking.objects.create(
                user=request.user,
                train_number=booking["train_number"], train_name=booking["train_name"],
                source_code=booking["source_code"], source_name=booking["source_name"],
                destination_code=booking["destination_code"],
                destination_name=booking["destination_name"],
                journey_date=date.fromisoformat(booking["journey_date"]),
                travel_class=booking["travel_class"], quota=booking["quota"],
                total_passengers=booking["count"],
                total_fare=(per * booking["count"]) if per is not None else None,
                booking_status=Booking.BookingStatus.DRAFT,
                remarks="Created through TravelMate chatbot. Not an IRCTC ticket."
                        + (" Fare is an approximate estimate."
                           if booking.get("fare_source") != "railradar" else ""),
            )
            for p in booking["passengers"]:
                Passenger.objects.create(booking=record, full_name=p["name"],
                                         age=p["age"], gender=p["gender"])
        except Exception:
            logger.exception("Booking record creation failed")
            return "Sorry, I couldn't save the booking. Please try again."
        state.pop("booking", None)
        return ("✅ **TravelMate booking record saved!**\n\n"
                f"Train: {record.train_number} – {record.train_name}\n"
                f"Reference: {record.booking_reference}\n\n"
                f"View / download PDF: /bookings/detail/{record.id}/\n\n"
                "This is a saved record only – no payment taken and no IRCTC "
                "ticket issued. Book the real ticket on https://www.irctc.co.in/")

    state.pop("booking", None)
    return "Something went wrong with the booking flow. Please type **book ticket** to start again."


# ------------------------------------------------------------------
# message router
# ------------------------------------------------------------------
BOOK_INTENTS = ("book ticket", "book train", "book a train", "book my ticket",
                "want to book", "book a ticket", "ticket book", "booking karo",
                "search train", "find train", "available train", "show train",
                "train search", "ticket price", "fare", "kiraya", "kitna")
DOC_WORDS = ("document", "pdf", "uploaded file", "my file", "according to the file")


def route_message(request, conversation, state, question, text):
    """Return (answer, sources)."""
    sources = []

    if state.get("pending_station"):
        answer = handle_pending_station(question, text, state)
        if answer is not None:
            return answer, sources

    if any(p in text for p in ("my bookings", "show bookings", "booking history",
                               "booking status", "meri booking")):
        records = Booking.objects.filter(user=request.user)[:5]
        if not records:
            return "You don't have saved TravelMate bookings yet. Say **book ticket** to start.", sources
        lines = ["🎟️ **Your recent bookings**", ""]
        for r in records:
            fare = f"₹{r.total_fare:,.0f} (approx.)" if r.total_fare else "fare: check IRCTC"
            lines.append(
                f"• {r.train_number} – {r.train_name}\n"
                f"  {r.source_name} → {r.destination_name} · {r.journey_date:%d %b %Y}\n"
                f"  {r.travel_class or '-'} · {fare} · {r.get_booking_status_display()}\n"
                f"  /bookings/detail/{r.id}/")
        return "\n".join(lines), sources

    pnr = re.search(r"(?<!\d)\d{10}(?!\d)", question)
    if pnr:
        state.pop("awaiting_pnr", None)
        return get_pnr_response(pnr.group()), sources
    if "pnr" in text:
        state["awaiting_pnr"] = True
        return "Please send your **10-digit PNR number**.", sources

    if state.get("booking"):
        return handle_booking_step(request, state, question, text), sources

    if state.get("doc_mode"):
        answer, sources = ask_documents(question, request.user)
        return answer + "\n\n(Type **exit** to leave document mode.)", sources

    awaiting = state.get("awaiting")
    if awaiting in ("from", "to", "date"):
        full = extract_route(question)
        if not full:
            if awaiting == "date":
                journey_date = extract_date(question)[0]
                if journey_date and state.get("pending_route"):
                    state["pending_route"]["date"] = journey_date.isoformat()
                    state.pop("awaiting", None)
                    return advance_route(state), sources
                if not looks_like_new_request(question):
                    return ("Please enter a valid **future** date, e.g. "
                            "15 Dec, 15/12/2026 or tomorrow."), sources
            else:
                place = clean_place(extract_date(question)[1])
                if valid_place(place) and not looks_like_new_request(question):
                    route = state.setdefault("pending_route", {})
                    route[f"{awaiting}_text"] = place
                    route.pop(f"{awaiting}_station", None)
                    state.pop("awaiting", None)
                    return advance_route(state), sources

    # train picked from the latest search
    if state.get("route"):
        trains = state["route"]["trains"]
        number = re.search(r"(?<!\d)(\d{5})(?!\d)", text)
        picked = None
        info_request = any(w in text for w in ("live", "status", "schedule",
                                                "running", "timetable", "route", "where is"))
        if number and not info_request:
            picked = next((t for t in trains if t["number"] == number.group(1)), None)
            if not picked:
                return "That train number is not in your latest search. Pick one from the list.", sources
        elif not number and text.isdigit() and 1 <= int(text) <= min(len(trains), 10):
            picked = trains[int(text) - 1]
        if picked:
            return begin_booking(state, picked), sources

    number = re.search(r"(?<!\d)\d{5}(?!\d)", question)
    if number and ("live" in text or "running" in text or "where is" in text):
        return get_live_status_response(number.group()), sources
    if number and ("schedule" in text or "timetable" in text or "route" in text):
        return get_schedule_response(number.group()), sources
    if number and len(text.split()) <= 3:
        return (f"Do you want **live status {number.group()}** or "
                f"**schedule {number.group()}**?"), sources

    route = extract_route(question)
    if route:
        journey_date = extract_date(question)[0]
        start_route(state, route[0], route[1], journey_date)
        return advance_route(state), sources

    if any(p in text for p in BOOK_INTENTS):
        if state.get("route"):
            return "Send the **train number** (or list number) from the results above to continue.", sources
        clear_route_flow(state)
        state["pending_route"] = {}
        state["awaiting"] = "from"
        return ("Sure! 🚆 Where are you travelling from?\n"
                "Enter source city/station — or type everything at once, "
                "e.g. **Delhi to Lucknow 15 Dec**."), sources

    if any(w in text for w in DOC_WORDS):
        generic = len(text.split()) <= 12 and ("question about" in text or "ask about" in text
                                               or len(text.split()) <= 4)
        if generic:
            state["doc_mode"] = True
            return ("📄 Document mode is ON. Ask me anything about your uploaded "
                    "documents. (Type **exit** to leave.)\n"
                    "Upload files at /rag/documents/upload/"), sources
        return (*ask_documents(question, request.user),)

    history = [(m.role, m.content) for m in
               reversed(list(conversation.messages.order_by("-created_at")[1:7]))]
    ai_answer = ask_gemini(question, history)
    return (ai_answer or HELP_TEXT), sources


# ------------------------------------------------------------------
# views
# ------------------------------------------------------------------
@login_required
def chat_home(request):
    conversations = Conversation.objects.filter(user=request.user)
    return render(request, "chatbot/chat_home.html", {"conversations": conversations})


@login_required
def new_chat(request):
    conversation = Conversation.objects.create(user=request.user, title="New Conversation")
    return redirect("chatbot:chat_detail", conversation_id=conversation.conversation_id)


@login_required
def chat_detail(request, conversation_id):
    conversation = get_object_or_404(
        Conversation, conversation_id=conversation_id, user=request.user)
    return render(request, "chatbot/chat.html", {
        "conversation": conversation,
        "chat_messages": conversation.messages.all(),
    })


@login_required
@require_POST
def send_message(request, conversation_id):
    conversation = get_object_or_404(
        Conversation, conversation_id=conversation_id, user=request.user)

    question = request.POST.get("question", "").strip()
    if not question or len(question) > 4000:
        messages.error(request, "Please enter a valid message.")
        return redirect(chat_url(conversation))

    ChatMessage.objects.create(conversation=conversation, role="user", content=question)

    if conversation.title == "New Conversation":
        conversation.title = question[:80]
        conversation.save(update_fields=["title", "updated_at"])

    state = get_state(request, conversation)
    text = normalise(question)
    sources = []

    try:
        if text in CANCEL_WORDS:
            for key in FLOW_KEYS:
                state.pop(key, None)
            answer = ("Okay, cancelled ✅ You can start a new train search "
                      "whenever you like — e.g. **Delhi to Lucknow tomorrow**.")
        elif is_greeting(question):
            if state.get("booking"):
                answer = ("Hello! 👋 You have an unfinished booking. Continue "
                          "answering, or type **cancel** to stop.")
            else:
                for key in FLOW_KEYS:
                    state.pop(key, None)
                answer = ("Hello! 👋 Welcome to TravelMate AI.\n\n"
                          "I can search trains with ticket prices, prepare bookings, "
                          "check PNR / live status and answer your travel questions.\n\n"
                          "Try: **Delhi to Lucknow tomorrow**")
        elif text in {"who are you", "what are you", "what is your name", "tum kaun ho"}:
            answer = "I'm TravelMate AI 🚆 — your railway and travel assistant."
        elif text in {"thanks", "thank you", "thankyou", "thanks a lot", "shukriya", "dhanyavad"}:
            answer = "You're welcome! Have a safe journey. 🚆"
        elif text in {"bye", "goodbye", "good bye"}:
            answer = "Goodbye! Have a safe journey. 🚆"
        elif state.get("doc_mode") and text in {"exit", "quit"}:
            state.pop("doc_mode", None)
            answer = "Document mode is OFF."
        elif text in {"help", "menu", "what can you do", "how can you help me"}:
            answer = HELP_TEXT
        else:
            answer, sources = route_message(request, conversation, state, question, text)
    except RailRadarError as error:
        logger.exception("Railway API error")
        answer = friendly_api_error(error)
    except Exception:
        logger.exception("Chatbot processing error")
        answer = "Sorry, I couldn't process that request. Please try again."

    save_state(request, conversation, state)
    ChatMessage.objects.create(
        conversation=conversation, role="assistant", content=answer, sources=sources)
    return redirect(chat_url(conversation))


@login_required
@require_POST
def delete_conversation(request, conversation_id):
    conversation = get_object_or_404(
        Conversation, conversation_id=conversation_id, user=request.user)
    request.session.pop(f"travelmate_{conversation.conversation_id}", None)
    conversation.delete()
    messages.success(request, "Conversation deleted successfully.")
    return redirect("chatbot:chat_home")
