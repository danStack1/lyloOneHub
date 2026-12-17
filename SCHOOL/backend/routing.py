"""Address resolution and driving routes for assigned trips."""

import hashlib
import os
import re
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from .config import ENV_FILE
from threading import Lock
from time import monotonic

import requests
from dotenv import dotenv_values

ONEMAP = "https://www.onemap.gov.sg"
SEARCH = "/api/common/elastic/search"
ROUTING = "/api/public/routingsvc/route"
SINGAPORE_TIME = timezone(timedelta(hours=8))
MOCK_SERVICE_DATE = "2026-12-10"
POSTAL = re.compile(r"(?<![0-9])([0-9]{6})(?![0-9])")
TERMINAL = {"complete", "completed", "void", "cancelled", "canceled", "trip_status_completed", "trip_status_cancelled"}
ACTIVE = {"pending", "driver assigned", "in progress", "trip in progress", "trip_status_pending",
          "trip_status_driver_assigned", "trip_status_in_progress"}


class RoutingUnavailable(Exception):
    """Safe provider or input error suitable for the dashboard."""


def coordinate(latitude, longitude):
    try:
        if isinstance(latitude, bool) or isinstance(longitude, bool):
            raise ValueError
        point = float(latitude), float(longitude)
    except (TypeError, ValueError, OverflowError):
        raise RoutingUnavailable("Invalid map coordinates.") from None
    if not (-90 <= point[0] <= 90 and -180 <= point[1] <= 180):
        raise RoutingUnavailable("Invalid map coordinates.")
    return point


def address_text(value):
    return " ".join(re.sub(r"[^0-9A-Za-z ]", " ", value).lower().split())


def search_query(address):
    if not isinstance(address, str) or not address.strip():
        raise RoutingUnavailable("Address missing.")
    if len(address) > 240 or not address.isprintable():
        raise RoutingUnavailable("Address format needs review.")
    postals = set(POSTAL.findall(address))
    if len(postals) > 1:
        raise RoutingUnavailable("Address has multiple postal codes.")
    if postals:
        return next(iter(postals)), True
    # Search only structured street addresses. Exclude units and free-form notes.
    street = address_text(address)
    if not re.fullmatch(
        r"(?:blk |block )?[0-9]+[a-z]? [a-z0-9 ]+"
        r"(?:road|rd|street|st|ave|avenue|drive|crescent|lane|place|way|walk|close|grove|terrace|view|rise)"
        r"(?: [0-9]{1,2})?(?: singapore)?", street,
    ) or re.search(r"[#@;+]", address) or re.search(r"\d{7,}", address):
        raise RoutingUnavailable("A postal code or a complete street address is needed.")
    return street.removesuffix(" singapore"), False


def street_key(value):
    words = address_text(value).split()
    if words and POSTAL.fullmatch(words[-1]):
        words.pop()
    if words and words[-1] == "singapore":
        words.pop()
    if words and words[0] in {"blk", "block"}:
        words.pop(0)
    aliases = {"rd": "road", "st": "street", "ave": "avenue"}
    return " ".join(aliases.get(word, word) for word in words)


def exact_search_match(document, query, postal):
    results = document.get("results")
    pages, found = document.get("totalNumPages"), document.get("found")
    if (not isinstance(results, list) or type(pages) is not int or type(found) is not int
            or pages < 0 or found < 0):
        raise RoutingUnavailable("The address service returned an invalid result.")
    if pages > 1 or found > len(results):
        raise RoutingUnavailable("The address match is ambiguous.")
    matches = set()
    for item in results:
        if not isinstance(item, dict):
            raise RoutingUnavailable("The address service returned an invalid result.")
        source = item.get("POSTAL" if postal else "ADDRESS")
        if isinstance(source, str) and (source.strip() if postal else street_key(source)) == (
            query if postal else street_key(query)
        ):
            matches.add(coordinate(item.get("LATITUDE"), item.get("LONGITUDE")))
    if len(matches) > 1:
        raise RoutingUnavailable("The address match is ambiguous.")
    if not matches:
        raise RoutingUnavailable("No exact address match.")
    return matches.pop()


def decode_geometry(encoded):
    """Decode OneMap's encoded polyline into Leaflet latitude/longitude pairs."""
    if not isinstance(encoded, str) or not 2 <= len(encoded) <= 250000:
        raise RoutingUnavailable("OneMap returned invalid route geometry.")
    cursor, totals, points = 0, [0, 0], []
    while cursor < len(encoded):
        for axis in range(2):
            value, shift = 0, 0
            while True:
                if cursor >= len(encoded) or shift > 30 or not 63 <= ord(encoded[cursor]) <= 126:
                    raise RoutingUnavailable("OneMap returned invalid route geometry.")
                chunk = ord(encoded[cursor]) - 63
                cursor += 1
                value |= (chunk & 31) << shift
                shift += 5
                if chunk < 32:
                    break
            totals[axis] += ~(value >> 1) if value & 1 else value >> 1
        points.append(coordinate(totals[0] / 100000, totals[1] / 100000))
    if len(points) < 2:
        raise RoutingUnavailable("OneMap returned invalid route geometry.")
    return points


@dataclass(frozen=True)
class DrivingRoute:
    distance_m: float
    duration_s: float
    points: list


class OneMapRouting:
    label = "OneMap driving estimate"

    def __init__(self, token):
        self.token = token
        self.cache = OrderedDict()
        self.lock = Lock()

    @classmethod
    def from_environment(cls):
        # Invoked only after the explicit external-data transfer opt-in.
        try:
            values = dotenv_values(ENV_FILE, interpolate=False)
        except (OSError, UnicodeError):
            raise RoutingUnavailable("Could not load the OneMap configuration.") from None
        token = os.environ.get("ONEMAP_API_TOKEN", values.get("ONEMAP_API_TOKEN") or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", token):
            raise RoutingUnavailable("Set ONEMAP_API_TOKEN to a valid OneMap access token.")
        return cls(token)

    def get_json(self, endpoint, params):
        try:
            with requests.Session() as session:
                session.trust_env = False
                response = session.get(ONEMAP + endpoint, params=params,
                                       headers={"Authorization": self.token, "Accept": "application/json"},
                                       timeout=(3.05, 8), allow_redirects=False)
        except requests.RequestException:
            raise RoutingUnavailable("OneMap could not be reached.") from None
        if response.status_code in (401, 403):
            raise RoutingUnavailable("OneMap rejected access. Check the server token.")
        if response.status_code == 429:
            raise RoutingUnavailable("OneMap is temporarily rate-limiting requests.")
        if response.status_code != 200:
            raise RoutingUnavailable("OneMap could not complete this request.")
        try:
            document = response.json()
        except (ValueError, RecursionError):
            raise RoutingUnavailable("OneMap returned an invalid response.") from None
        if not isinstance(document, dict) or document.get("error"):
            raise RoutingUnavailable("OneMap returned an invalid response.")
        return document

    def geocode(self, address):
        query, postal = search_query(address)
        key = hashlib.sha256(f"{postal}:{query}".encode()).digest()
        # Cache exact results in memory only. No raw addresses are stored in the cache.
        with self.lock:
            cached = self.cache.get(key)
            if cached and cached[0] > monotonic():
                self.cache.move_to_end(key)
                if isinstance(cached[1], str):
                    raise RoutingUnavailable(cached[1])
                return cached[1]
        document = self.get_json(SEARCH, {"searchVal": query, "returnGeom": "Y", "getAddrDetails": "Y", "pageNum": 1})
        try:
            value = exact_search_match(document, query, postal)
        except RoutingUnavailable as error:
            value = str(error)
        with self.lock:
            self.cache[key] = (monotonic() + 300, value)
            self.cache.move_to_end(key)
            if len(self.cache) > 128:
                self.cache.popitem(last=False)
        if isinstance(value, str):
            raise RoutingUnavailable(value)
        return value

    def drive(self, start, end):
        if start == end:
            return DrivingRoute(0, 0, [start, end])
        for latitude, longitude in (start, end):
            if not (1.1 <= latitude <= 1.5 and 103.5 <= longitude <= 104.2):
                raise RoutingUnavailable("A route point is outside the supported Singapore area.")
        document = self.get_json(ROUTING, {
            "start": f"{start[0]},{start[1]}", "end": f"{end[0]},{end[1]}", "routeType": "drive",
        })
        summary = document.get("route_summary")
        if document.get("status") != 0 or not isinstance(summary, dict):
            raise RoutingUnavailable("OneMap did not return a driving route.")
        distance, duration = summary.get("total_distance"), summary.get("total_time")
        if any(type(n) not in (int, float) or not 0 <= n <= 1000000 for n in (distance, duration)):
            raise RoutingUnavailable("OneMap returned invalid driving estimates.")
        return DrivingRoute(distance, duration, decode_geometry(document.get("route_geometry")))


class FictionalRouting:
    label = "Simulated driving estimate"
    points = {"juniper court": (1.292, 103.776), "cedarbridge academy gate a": (1.325, 103.808)}

    def geocode(self, address):
        point = self.points.get(address_text(address or ""))
        if point is None:
            raise RoutingUnavailable("No fictional address match.")
        return point

    def drive(self, start, end):
        # Fixed illustrative legs, independent of vehicle speed.
        return DrivingRoute(3900, 540, [])


def journey_phase(status, picked_up, service_date, today):
    value = (status or "").strip().lower()
    if service_date != today or value in TERMINAL:
        return "inactive"
    if value not in ACTIVE:
        return "unknown"
    return {"yes": "dropoff", "no": "pickup"}.get(picked_up, "unknown")


def plan_route(provider, *, pickup, dropoff, vehicle, phase, now=None, supplied=None):
    from .mapbox_routes import MapboxDirections

    options = dict(pickup=pickup, dropoff=dropoff, vehicle=vehicle, phase=phase, now=now, supplied=supplied)
    if not isinstance(provider, MapboxDirections):
        return _plan_route(provider, **options)
    try:
        if provider.fallback and supplied and not (supplied.get("pickup") and supplied.get("dropoff")):
            raise RoutingUnavailable("Portal coordinates incomplete.")
        result = _plan_route(provider, **options, directions=True)
        result["route_source"] = "mapbox"
        return result
    except RoutingUnavailable as error:
        warning = str(error)
    if provider.fallback:
        result = _plan_route(provider.fallback, **options)
        result["route_source"] = "onemap-fallback"
        result["warnings"].insert(0, warning + " Using OneMap.")
        return result
    return {"provider": provider.label, "phase": phase, "stops": {}, "legs": [], "warnings": [warning],
            "route_source": "mapbox", "estimated_at": (now or datetime.now(timezone.utc)).isoformat()}


def _plan_route(provider, *, pickup, dropoff, vehicle, phase, now, supplied, directions=False):
    """Build route legs for the current phase. Unknown phases get scenario labels only."""
    now = now or datetime.now(timezone.utc)
    warnings, stops, legs = [], {}, []
    simulated = isinstance(provider, FictionalRouting)
    if simulated:
        warnings.append("Simulated estimates only. Start with --mapbox-preview-routes for road directions.")
    portal = supplied is not None
    supplied = supplied or {}
    via = supplied.get("via", [])
    for key, address, label in (("pickup", pickup, "Pickup"), ("dropoff", dropoff, "Drop-off")):
        if supplied.get(key) is not None:
            stops[key] = supplied[key]
            continue
        if supplied.get("ambiguous"):
            continue
        try:
            stops[key] = provider.geocode(address)
        except RoutingUnavailable as error:
            warnings.append(f"{label}: {error}")
    if phase == "inactive":
        warnings.append("Active ETA is unavailable for a trip outside its service day or with a finished status.")
    else:
        if vehicle is None:
            warnings.append("A reported driver location is required for a vehicle ETA." if portal
                            else "A recent GPS position is required for a vehicle ETA.")
        if supplied.get("ambiguous") or any(point is None for point in via):
            warnings.append("The full multi-stop route is unavailable because the stop order or coordinates are incomplete.")
        if via and phase != "pickup":
            warnings.append("The next drop-off is unverified because intermediate stop progress is unavailable.")
        pickup_point, dropoff_point = stops.get("pickup"), stops.get("dropoff")
        for key, start, end, active in (
            ("vehicle_pickup", vehicle, pickup_point, phase == "pickup"),
            ("pickup_dropoff", pickup_point, dropoff_point, False),
            ("vehicle_dropoff", vehicle, dropoff_point, phase == "dropoff"),
        ):
            if start is None or end is None or (phase == "pickup" and key == "vehicle_dropoff") or (
                phase == "dropoff" and key == "vehicle_pickup"
            ):
                continue
            if supplied.get("ambiguous") or (key == "vehicle_dropoff" and via):
                continue
            waypoints = via if key == "pickup_dropoff" else []
            if any(point is None for point in waypoints):
                continue
            try:
                points = [start, *waypoints, end]
                segments = ([provider.drive_many(points)] if directions else
                            [provider.drive(first, second) for first, second in zip(points, points[1:])])
                if not simulated and any(len(segment.points) < 2 for segment in segments):
                    raise RoutingUnavailable("OneMap returned no usable road geometry.")
                duration = sum(segment.duration_s for segment in segments)
                distance = sum(segment.distance_m for segment in segments)
            except RoutingUnavailable as error:
                if directions:
                    raise
                warnings.append(str(error))
                continue
            legs.append({
                "kind": key, "active": active, "distance_m": distance, "duration_s": duration,
                "arrival": (now + timedelta(seconds=duration)).isoformat() if active else None,
                "scenario_arrival": (now + timedelta(seconds=duration)).isoformat()
                if phase == "unknown" and key in {"vehicle_pickup", "vehicle_dropoff"} else None,
                "segments": [segment.points for segment in segments] if not simulated else [],
            })
    return {"provider": provider.label, "phase": phase, "stops": stops, "legs": legs,
            "warnings": list(dict.fromkeys(warnings)), "estimated_at": now.isoformat()}
