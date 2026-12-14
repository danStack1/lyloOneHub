"""Flask entry point for the School Operations Hub."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

from flask import Flask, jsonify, redirect, send_from_directory, url_for

from .internal_remarks import RemarksStore, default_remarks_directory
from .live_trips import LiveTripScope, make_live_reader
from .trips_api import trips_api
from .trip_provider import TripProvider, build_provider
from .vehicle_tracking import VehicleTracking, tracking_api

SCHOOL_DIR = Path(__file__).resolve().parent.parent
# The frontend and local API share an origin. Only public dashboard assets are served.
PUBLIC_FILES = {
    "index.html",
    "style.css",
    "dashboard-ui.js",
    "daily-trips.js",
    "trip-remarks.js",
    "vehicle-tracking.js",
    "vehicle-map.js",
    "singapore-map.json",
    "vendor/leaflet.js",
    "vendor/leaflet.css",
    "vendor/onemap-logo.png",
    "arrangement-data.js",
    "arrangements.js",
    "script.js",
    "schedule-import.js",
    "schedule-mapping.js",
    "sample-schedule.csv",
    "vendor/xlsx.mini.min.js",
    "vendor/LICENSE",
}


def create_app(config=None, *, trip_provider: TripProvider | None = None, live_scope: LiveTripScope | None = None,
               cartrack_max_checks: int | None = None, cartrack_checks_per_minute: int | None = None,
               tracking_options: dict | None = None):
    app = Flask(__name__, static_folder=None)
    app.config.from_mapping(
        TRIP_PROVIDER="mock", DAILY_TRIPS_PAGE_SIZE=100, DAILY_TRIPS_MAX_PAGES=3,
        TRUSTED_HOSTS=["127.0.0.1", "localhost"],
    )
    if config is not None:
        app.config.update(config)
    if app.config["TRIP_PROVIDER"] != "mock":
        raise ValueError("The web app supports only the fictional mock provider.")

    app.extensions["trip_provider"] = (
        trip_provider if trip_provider is not None else build_provider(app.config["TRIP_PROVIDER"])
    )
    if live_scope is not None:
        if not isinstance(live_scope, LiveTripScope):
            raise ValueError("Supply an explicitly confirmed live testing scope.")
        app.extensions["daily_live_scope"] = live_scope
        app.extensions["daily_live_reader"] = make_live_reader(live_scope)
    if live_scope is None or live_scope.remarks_authorized is True:
        directory = app.config.get("REMARKS_DIR") or default_remarks_directory()
        app.extensions["internal_remarks_store"] = RemarksStore(directory, "live" if live_scope else "mock")
        # Verify against IDs returned for this date during this running server session.
        app.extensions["remarks_verified_trips"] = {}
    app.extensions["vehicle_tracking"] = VehicleTracking(
        live_scope, cartrack_max_checks, cartrack_checks_per_minute, **(tracking_options or {}),
    )
    app.register_blueprint(trips_api)
    app.register_blueprint(tracking_api)

    @app.get("/api/health")
    def health():
        return jsonify(status="ok", mode="live" if live_scope else "mock"), 200, {"Cache-Control": "no-store"}

    @app.get("/")
    def home():
        return redirect(url_for("school_dashboard"))

    @app.get("/SCHOOL/")
    @app.get("/SCHOOL/index.html")
    def school_dashboard():
        if live_scope is None:
            return send_from_directory(SCHOOL_DIR, "index.html")
        # Only a validated ISO date and a fixed mode flag enter the webpage.
        document = (SCHOOL_DIR / "index.html").read_text(encoding="utf-8")
        singapore_today = datetime.now(timezone(timedelta(hours=8))).date()
        start_date = live_scope.approved_date or singapore_today
        end_attribute = f' data-trip-end-date="{live_scope.last_date.isoformat()}"' if live_scope.last_date else ""
        document = document.replace(
            'data-trip-mode="mock" data-trip-date="2026-12-10"',
            f'data-trip-mode="live" data-trip-date="{start_date.isoformat()}"{end_attribute}',
            1,
        )
        return document, 200, {"Cache-Control": "no-store"}

    @app.get("/SCHOOL/<path:filename>")
    def school_file(filename):
        if filename not in PUBLIC_FILES:
            return "", 404
        return send_from_directory(SCHOOL_DIR, filename)

    return app
