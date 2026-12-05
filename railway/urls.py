
from django.urls import path
from . import views

app_name = "railway"

urlpatterns = [
    # Railway search page
    path("", views.railway_search_page, name="home"),
    path("search/", views.railway_search_page, name="search"),

    # Station and train search APIs
    path("api/stations/", views.station_search, name="station_search"),
    path("api/trains/", views.train_search, name="train_search"),
    path("api/route/", views.route_search, name="route_search"),
    path("api/fare/", views.fare_api, name="fare_api"),

    # Train schedule
    path("schedule/", views.train_schedule_page, name="schedule"),
    path("api/schedule/", views.train_schedule_api, name="schedule_api"),

    # Live train status
    path("live-status/", views.live_status_page, name="live_status"),
    path("api/live-status/", views.live_status_api, name="live_status_api"),

    # PNR status
    path("pnr-status/", views.pnr_status_page, name="pnr_status"),
    path("api/pnr-status/", views.pnr_status_api, name="pnr_status_api"),
]
