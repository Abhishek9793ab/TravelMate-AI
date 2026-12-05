"""Gemini fallback for free-form travel questions (Hindi / English / Hinglish)."""
import logging
import os

import requests

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You are TravelMate AI, a friendly assistant for Indian Railways travellers. "
    "Reply in the same language/style as the user (English, Hindi or Hinglish). "
    "Keep answers short and practical (max ~120 words). "
    "You can explain railway concepts (classes, quotas, Tatkal, RAC/WL, PNR, "
    "refund and cancellation rules, travel tips, packing, destinations). "
    "You do NOT have live data: never invent train timings, fares, seat "
    "availability or PNR status - tell the user to use the TravelMate search, "
    "the chatbot's train search flow or IRCTC for those. "
    "You cannot book or pay for tickets. If the question is unrelated to "
    "travel, politely steer back to travel help."
)


def ask_gemini(question, history=None):
    """Return an answer string, or None if the AI service is unavailable."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None

    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    url = (
        "https://generativelanguage.googleapis.com/v1beta/"
        f"models/{model}:generateContent"
    )

    contents = []
    for role, text in (history or [])[-6:]:
        contents.append({
            "role": "user" if role == "user" else "model",
            "parts": [{"text": text[:800]}],
        })
    contents.append({"role": "user", "parts": [{"text": question[:2000]}]})

    payload = {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.5, "maxOutputTokens": 600},
    }

    try:
        response = requests.post(
            url, json=payload, timeout=25,
            headers={"x-goog-api-key": api_key},
        )
        response.raise_for_status()
        parts = (
            response.json().get("candidates", [{}])[0]
            .get("content", {}).get("parts", [])
        )
        text = "".join(p.get("text", "") for p in parts).strip()
        return text or None
    except Exception as error:
        logger.warning("Gemini request failed: %s", error)
        return None
