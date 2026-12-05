
# TravelMate AI

Django app for Indian Railways: train search with ticket prices, schedule,
live status, PNR, booking records (PDF) and an AI chatbot.

## Run
```
python -m venv .venv && .venv\Scripts\activate     # Windows
pip install -r requirements.txt
copy .env.example .env      # then add RAILRADAR_API_KEY and GEMINI_API_KEY
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

## Ticket prices
* `railway/services/fare.py` – fare engine.
* Tap a class chip on the search page → live fare from RailRadar when your plan
  allows it, otherwise an **approximate** distance-based estimate (clearly
  labelled "approx."). Final fare is always on IRCTC.
* Fares also appear in: schedule page, booking form (live total), booking
  detail / history / PDF and the chatbot.

## Chatbot
* Understands "Delhi to Lucknow 15 Dec", "delhi se lucknow kal", "book ticket".
* Type **cancel** anytime to leave a flow.
* Free-form travel questions go to Gemini (needs `GEMINI_API_KEY`).



