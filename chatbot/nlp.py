"""Small, dependency-free text parsing helpers for the TravelMate chatbot."""
import re
from datetime import date, datetime, timedelta

MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}
_MON = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"

GREETING_WORDS = {
    "hi", "hii", "hiii", "hello", "hlo", "helo", "hey", "heyy", "namaste",
    "namaskar", "good", "yo", "sup",
}
INTENT_WORDS = (
    "pnr", "status", "book", "ticket", "schedule", "live", "running",
    "document", "pdf", "fare", "price", "kiraya", "cancel", "booking",
    "help", "bookings", "history",
)
_FILLER = {
    "find", "search", "show", "me", "trains", "train", "book", "ticket",
    "tickets", "for", "i", "want", "need", "to", "travel", "going", "go",
    "please", "plz", "pls", "available", "ke", "liye", "ek", "mujhe",
    "chahiye", "chahie", "from", "on", "by", "a", "an", "the", "my", "is",
    "there", "any", "between", "journey", "trip", "check", "get", "ko",
    "tak", "se", "hai", "kya", "aur", "ticket", "fare", "price", "kitna",
    "kitne", "hoga", "of", "yes", "ok", "okay", "karo", "kar", "do",
}


def normalise(value):
    value = re.sub(r"[^\w\s]", " ", (value or "").lower())
    return re.sub(r"\s+", " ", value).strip()


def is_greeting(text):
    words = normalise(text).split()
    if not words or len(words) > 5 or words[0] not in GREETING_WORDS:
        return False
    if words[0] == "good" and (len(words) < 2 or words[1] not in
                               {"morning", "afternoon", "evening", "night"}):
        return False
    return not any(w in INTENT_WORDS for w in words)


# ------------------------------------------------------------------
# dates
# ------------------------------------------------------------------
def _safe_date(year, month, day):
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _roll(parsed, had_year, today):
    if parsed is None:
        return None
    if parsed < today and not had_year:
        parsed = _safe_date(parsed.year + 1, parsed.month, parsed.day)
    return parsed if parsed and parsed >= today else None


def extract_date(text, today=None):
    """
    Find a journey date inside free text.
    Returns (date | None, text_without_the_date_part).
    Past dates give None.
    """
    today = today or date.today()
    src = text or ""
    low = src.lower()

    simple = {
        r"\bday after tomorrow\b": 2, r"\bparso\b": 2,
        r"\btomorrow\b": 1, r"\btmrw\b": 1, r"\bkal\b": 1,
        r"\btoday\b": 0, r"\baaj\b": 0,
    }
    for pattern, offset in simple.items():
        m = re.search(pattern, low)
        if m:
            return today + timedelta(days=offset), (src[:m.start()] + " " + src[m.end():])

    m = re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", low)
    if m:
        d = _safe_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        rest = src[:m.start()] + " " + src[m.end():]
        return (d if d and d >= today else None), rest

    m = re.search(r"\b(\d{1,2})[/\-.](\d{1,2})(?:[/\-.](\d{2,4}))?\b", low)
    if m:
        year = m.group(3)
        had_year = bool(year)
        y = (int(year) + (2000 if len(year) == 2 else 0)) if year else today.year
        d = _safe_date(y, int(m.group(2)), int(m.group(1)))
        rest = src[:m.start()] + " " + src[m.end():]
        return _roll(d, had_year, today), rest

    m = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+" + _MON + r"(?:\s+(\d{4}))?\b", low)
    if m:
        y = int(m.group(3)) if m.group(3) else today.year
        d = _safe_date(y, MONTHS[m.group(2)], int(m.group(1)))
        rest = src[:m.start()] + " " + src[m.end():]
        return _roll(d, bool(m.group(3)), today), rest

    m = re.search(r"\b" + _MON + r"\s+(\d{1,2})(?:st|nd|rd|th)?(?:\s*,?\s*(\d{4}))?\b", low)
    if m:
        y = int(m.group(3)) if m.group(3) else today.year
        d = _safe_date(y, MONTHS[m.group(1)], int(m.group(2)))
        rest = src[:m.start()] + " " + src[m.end():]
        return _roll(d, bool(m.group(3)), today), rest

    return None, src


def parse_journey_date(value, today=None):
    return extract_date(value, today)[0]


# ------------------------------------------------------------------
# route:  "delhi to lucknow" / "from X to Y" / "delhi se lucknow tak"
# ------------------------------------------------------------------
def _clean_place(chunk):
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z.'-]*|\d+", chunk or "")]
    while words and words[0].lower() in _FILLER:
        words.pop(0)
    while words and words[-1].lower() in _FILLER:
        words.pop()
    return " ".join(words)


def _valid_place(place):
    if not place or len(place) < 2:
        return False
    words = place.lower().split()
    if len(words) > 6:
        return False
    if words[0] in {"how", "what", "why", "where", "when", "which", "who",
                    "can", "should", "is", "are", "do", "does", "will"}:
        return False
    return not any(w in INTENT_WORDS for w in words)


def extract_route(text):
    """Return (source_text, destination_text) or None."""
    _, rest = extract_date(text)
    rest = re.sub(r"[?!,]", " ", rest)
    rest = re.sub(r"\s+", " ", rest).strip()

    patterns = [
        r"\bfrom\s+(.+?)\s+(?:to|till|until)\s+(.+)$",
        r"\b(.+?)\s+se\s+(.+?)(?:\s+(?:tak|ke liye|ja ?na|jana))?$",
        r"^(.+?)\s*(?:->|→|–|—)\s*(.+)$",
        r"\b(.+?)\s+to\s+(.+)$",
    ]
    for pattern in patterns:
        m = re.search(pattern, rest, re.I)
        if not m:
            continue
        src, dst = _clean_place(m.group(1)), _clean_place(m.group(2))
        if _valid_place(src) and _valid_place(dst):
            return src, dst
    return None


# ------------------------------------------------------------------
# small answers
# ------------------------------------------------------------------
GENDER_MAP = {
    "m": "M", "male": "M", "man": "M", "boy": "M", "ladka": "M", "purush": "M",
    "f": "F", "female": "F", "woman": "F", "girl": "F", "ladki": "F", "mahila": "F",
    "o": "O", "other": "O", "others": "O", "transgender": "O",
}


def parse_gender(text):
    return GENDER_MAP.get(normalise(text))


clean_place = _clean_place
valid_place = _valid_place


def looks_like_new_request(text):
    words = normalise(text).split()
    return (
        is_greeting(text)
        or any(w in INTENT_WORDS for w in words)
        or extract_route(text) is not None
    )
