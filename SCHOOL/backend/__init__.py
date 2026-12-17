"""Flask entry point for the School Operations Hub."""

import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import dotenv_values
from flask import Flask, jsonify, redirect, send_from_directory, url_for

from .dashboard_state import install_dashboard_state
from .internal_remarks import RemarksStore, default_remarks_directory
from .live_trips import LiveTripScope, make_live_reader
from .mapbox_routes import MapboxBudget, MapboxDirections
from .routing import OneMapRouting, RoutingUnavailable
from .passenger_counts import PassengerCounts, pax_api
from .trips_api import trips_api
from .trip_provider import TripProvider, build_provider
from .vehicle_tracking import VehicleTracking, tracking_api

from .config import SCHOOL_DIR, ENV_FILE
# The frontend and local API share an origin. Only public dashboard assets are served.
PUBLIC_FILES = {
    "index.html",
    "style.css",
    "dashboard-ui.js",
    "daily-trips.js",
    "trip-pax.js",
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
               tracking_options: dict | None = None, pax_options: dict | None = None):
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
    install_dashboard_state(app)
    tracking_options = dict(tracking_options or {})
    directions = tracking_options.pop("mapbox_directions", False)
    app.extensions["passenger_counts"] = PassengerCounts(
        live_scope, portal=tracking_options.get("portal", False), **(pax_options or {}),
    )
    app.extensions["vehicle_tracking"] = VehicleTracking(
        live_scope, cartrack_max_checks, cartrack_checks_per_minute,
        details=app.extensions["passenger_counts"], **tracking_options,
    )
    app.register_blueprint(trips_api)
    app.register_blueprint(pax_api)
    app.register_blueprint(tracking_api)

    settings = {} if app.testing else dotenv_values(ENV_FILE, interpolate=False)

    def map_setting(key):
        return (app.config.get(key, os.environ.get(key, settings.get(key))) or "").strip()

    mapbox = map_setting("MAP_PROVIDER").lower() == "mapbox"
    token = map_setting("MAPBOX_PUBLIC_TOKEN") if mapbox else ""
    if not re.fullmatch(r"pk\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", token):
        token = ""
    overlay = map_setting("ONEMAP_MAPBOX_OVERLAY").lower() == "true"
    tracking = app.extensions["vehicle_tracking"]
    tracking.map_budget = None
    if token:
        local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share")
        ledger = local / "LyloOneHub" / "mapbox-usage.sqlite3"
        tracking.map_budget = MapboxBudget(Path(app.config.get("MAPBOX_LEDGER", ledger)), map_setting)
    if directions:
        if not token or not tracking.portal:
            raise RoutingUnavailable("Mapbox Directions requires portal tracking and a Mapbox public token.")
        fallback = tracking.routing if isinstance(tracking.routing, OneMapRouting) else None
        tracking.routing = MapboxDirections(map_setting("MAPBOX_DIRECTIONS_TOKEN") or token,
                                            tracking.map_budget, fallback)
        tracking.route_interval = max(90, min(120, tracking.route_interval))

    @app.get("/api/health")
    def health():
        return jsonify(status="ok", mode="live" if live_scope else "mock"), 200, {"Cache-Control": "no-store"}

    @app.get("/")
    def home():
        return redirect(url_for("school_dashboard"))

    @app.get("/SCHOOL/")
    @app.get("/SCHOOL/index.html")
    def school_dashboard():
        street_tiles = app.extensions["vehicle_tracking"].tiles
        if live_scope is None and not street_tiles and not mapbox:
            return send_from_directory(SCHOOL_DIR, "index.html")
        document = (SCHOOL_DIR / "index.html").read_text(encoding="utf-8")
        if mapbox:
            document = document.replace(
                "</head>", f'<meta name="tracking-mapbox" content="{token}" data-overlay="{int(overlay)}">\n</head>', 1)
        if token:
            tiles = " https://www.onemap.gov.sg/maps/tiles/" if street_tiles else ""
            document = document.replace(
                "img-src 'self'; connect-src 'self';",
                f"img-src 'self' data: blob:{tiles}; worker-src 'self' blob:; "
                "script-src 'self' 'wasm-unsafe-eval' https://api.mapbox.com/mapbox-gl-js/v3.37.0/; "
                "style-src 'self' https://api.mapbox.com/mapbox-gl-js/v3.37.0/; "
                "connect-src 'self' https://api.mapbox.com https://events.mapbox.com;", 1)
        if street_tiles:
            # Leaflet uses a transparent data GIF when discarding an in-flight tile.
            document = document.replace("img-src 'self';", "img-src 'self' data: https://www.onemap.gov.sg/maps/tiles/;", 1)
        if live_scope is None:
            return document, 200, {"Cache-Control": "no-store"}

        # Only a validated ISO date and a fixed mode flag enter the webpage.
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
