"""Persistent local Mapbox budgets and traffic-aware Directions for signed trip fixes."""

import sqlite3
from contextlib import closing
from datetime import datetime, timezone, timedelta

import requests

from .routing import DrivingRoute, RoutingUnavailable, coordinate


class MapboxBudget:
    # Include today and 31 prior UTC days to cover any monthly billing boundary.
    ceilings = {"directions": 90000, "loads": 45000}

    def __init__(self, path, settings):
        self.path = path
        self.limits = {}
        for product, ceiling in self.ceilings.items():
            raw = settings("MAPBOX_" + product.upper() + "_LIMIT")
            self.limits[product] = (ceiling if not raw else
                                    min(int(raw), ceiling) if raw.isdecimal() and len(raw) <= 9 else 0)

    def reserve(self, product):
        """Commit before dispatch. Failures and timeouts also consume a reservation."""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("CREATE TABLE IF NOT EXISTS usage (product TEXT, day TEXT, n INTEGER NOT NULL, "
                           "PRIMARY KEY(product, day))")
                today = datetime.now(timezone.utc).date()
                cutoff = (today - timedelta(days=31)).isoformat()
                used, = db.execute("SELECT COALESCE(SUM(n), 0) FROM usage WHERE product=? AND day>=?",
                                   (product, cutoff)).fetchone()
                if used >= self.limits[product]:
                    return False
                db.execute("INSERT INTO usage VALUES (?, ?, 1) ON CONFLICT(product, day) DO UPDATE SET n=n+1",
                           (product, today.isoformat()))
            return True
        except (OSError, sqlite3.Error, TypeError):
            return False


class MapboxDirections:
    label = "Mapbox driving estimate"
    endpoint = "https://api.mapbox.com/directions/v5/mapbox/driving-traffic/"

    def __init__(self, token, budget, fallback=None):
        self.token = token
        self.budget = budget
        self.fallback = fallback

    def geocode(self, address):
        raise RoutingUnavailable("Portal coordinates unavailable.")

    def drive_many(self, points):
        # Send coordinates only. One request includes all ordered intermediate stops.
        coords = []
        for lat, lon in points:
            if not (1.1 <= lat <= 1.56 and 103.5 <= lon <= 104.2):
                raise RoutingUnavailable("Outside the supported routing area.")
            coords.append(f"{lon:.6f},{lat:.6f}")
        if not self.budget.reserve("directions"):
            raise RoutingUnavailable("Mapbox Directions budget exhausted or unavailable.")
        try:
            with requests.Session() as client:
                client.trust_env = False
                response = client.get(self.endpoint + ";".join(coords), params={
                    "access_token": self.token, "geometries": "geojson", "overview": "full",
                }, timeout=(3, 6), allow_redirects=False)
                if response.status_code != 200:
                    raise ValueError
                body = response.json()
                if body["code"] != "Ok":
                    raise ValueError
                route = body["routes"][0]
                distance, duration = route["distance"], route["duration"]
                if any(type(n) not in (int, float) or not 0 <= n <= 1000000 for n in (distance, duration)):
                    raise ValueError
                geometry = route["geometry"]
                line = geometry["coordinates"]
                if geometry["type"] != "LineString" or not isinstance(line, list) or len(line) < 2:
                    raise ValueError
                return DrivingRoute(distance, duration, [coordinate(lat, lon) for lon, lat in line])
        except (requests.RequestException, ValueError, KeyError, IndexError, TypeError, RoutingUnavailable):
            raise RoutingUnavailable("Mapbox Directions unavailable.") from None
