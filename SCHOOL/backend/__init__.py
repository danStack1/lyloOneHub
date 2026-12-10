"""Flask entry point for the School Operations Hub."""

import os
from pathlib import Path

from flask import Flask, redirect, send_from_directory, url_for

from .trips_api import trips_api
from .trip_provider import TripProvider, build_provider

SCHOOL_DIR = Path(__file__).resolve().parent.parent
# The frontend and local API share an origin. Only public dashboard assets are served.
PUBLIC_FILES = {
    "index.html",
    "style.css",
    "dashboard-ui.js",
    "daily-trips.js",
    "arrangement-data.js",
    "arrangements.js",
    "script.js",
    "schedule-import.js",
    "schedule-mapping.js",
    "sample-schedule.csv",
    "vendor/xlsx.mini.min.js",
    "vendor/LICENSE",
}


def create_app(config=None, *, trip_provider: TripProvider | None = None):
    app = Flask(__name__, static_folder=None)
    app.config.from_mapping(TRIP_PROVIDER=os.getenv("SCHOOL_TRIP_PROVIDER", "mock"))
    if config is not None:
        app.config.update(config)

    app.extensions["trip_provider"] = (
        trip_provider if trip_provider is not None else build_provider(app.config["TRIP_PROVIDER"])
    )
    app.register_blueprint(trips_api)

    @app.get("/")
    def home():
        return redirect(url_for("school_dashboard"))

    @app.get("/SCHOOL/")
    def school_dashboard():
        return send_from_directory(SCHOOL_DIR, "index.html")

    @app.get("/SCHOOL/<path:filename>")
    def school_file(filename):
        if filename not in PUBLIC_FILES:
            return "", 404
        return send_from_directory(SCHOOL_DIR, filename)

    return app
