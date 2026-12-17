"""One-vehicle snapshot retrieval using the documented Cartrack Fleet API."""

import os
import re
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone

import requests


DEFAULT_MOCK_REGISTRATION = "DEMO001"
DEFAULT_MAX_GPS_AGE = timedelta(minutes=15)
REQUEST_TIMEOUT = (3.05, 10)
LIVE_REQUEST_LIMIT = 2
# Accept only official regional HTTPS hosts and the documented API root.
BASE_URL = re.compile(r"https://fleetapi-(?:(?:ke|sa)\.karooooo|(?!(?:ke|sa)\.)[a-z]{2}\.cartrack)\.com/rest/?")
REGISTRATION = re.compile(r"[A-Za-z0-9]+(?:[ -][A-Za-z0-9]+)*")

# Keys from the status/error schemas are safe to show. An unknown JSON key
# could itself be a registration, identifier, address or credential.
SCHEMA_KEYS = frozenset("""
data error code message details meta vehicle_id registration engine_type
chassis_number event_ts speed ignition idling bearing odometer clock altitude
road_speed rpm location updated longitude latitude gps_fix_type
position_description geofence_ids driver driver_id first_name last_name
id_number fuel fuel_level electric battery_percentage_left battery_ts
charging_status charging_status_ts temp1 temp2 temp3 temp4 vext
""".split())
JSON_TYPES = {dict: "object", list: "array", str: "string", int: "integer",
              float: "number", bool: "boolean", type(None): "null"}


class CartrackError(Exception):
    """A fixed, safe diagnostic. Never include upstream text or request details."""

    def __init__(self, message, *, http_status=None, retry_after=None):
        super().__init__(message)
        self.http_status = http_status
        self.retry_after = retry_after


@dataclass(frozen=True, repr=False)
class VehicleLocation:
    registration: str
    latitude: float | None
    longitude: float | None
    speed_kmh: int | None
    gps_updated: str | None
    ignition: bool | None
    idling: bool | None
    bearing: int | None = None

    @property
    def has_coordinates(self):
        return self.latitude is not None and self.longitude is not None

    def freshness(self, *, now=None, max_age=DEFAULT_MAX_GPS_AGE):
        """Assess the update only when Cartrack supplies an explicit time offset."""
        if not self.has_coordinates:
            return "unavailable"
        if self.gps_updated is None:
            return "unknown"
        try:
            updated = datetime.fromisoformat(self.gps_updated)
        except ValueError:
            return "unknown"
        if updated.utcoffset() is None:
            return "unknown"
        age = (now or datetime.now(timezone.utc)) - updated
        if age < timedelta(0):
            return "unknown"
        return "stale" if age > max_age else "recent"


@dataclass(frozen=True)
class LookupResult:
    http_status: int
    location: VehicleLocation | None = field(repr=False)
    schema: tuple[str, ...] = ()
    vehicle_found: bool = False


def validate_registration(value):
    if not isinstance(value, str):
        raise CartrackError("Provide a valid vehicle registration.")
    registration = value.strip()
    if not registration:
        raise CartrackError("Provide a vehicle registration.")
    if len(registration) > 100 or not REGISTRATION.fullmatch(registration):
        raise CartrackError("Use letters, numbers, and optional single spaces or hyphens in the registration.")
    return registration.upper()


def describe_schema(document):
    """Describe JSON paths without printing values or unknown property names."""
    paths = {}
    aliases = {}

    def visit(value, path, depth):
        paths.setdefault(path, set()).add(JSON_TYPES[type(value)])
        if depth >= 16:
            return
        if isinstance(value, dict):
            for key, child in value.items():
                if key in SCHEMA_KEYS:
                    suffix = "." + key
                else:
                    peers = aliases.setdefault(path, {})
                    suffix = f"[unlisted field {peers.setdefault(key, len(peers) + 1)}]"
                visit(child, path + suffix, depth + 1)
        elif isinstance(value, list):
            for child in value:
                visit(child, path + "[]", depth + 1)

    visit(document, "$", 0)
    return tuple(f"{path}: {' | '.join(sorted(types))}" for path, types in sorted(paths.items()))


def matching_vehicle(document, registration, *, vehicle_id=None):
    """Use a singleton result only when its registration and expected ID match."""
    data = document.get("data") if isinstance(document, dict) else None
    if not isinstance(data, list):
        raise CartrackError("Cartrack returned an invalid response structure.", http_status=200)
    if len(data) > 1:
        raise CartrackError("Cartrack returned multiple vehicles. The result was discarded.", http_status=200)
    if not data:
        return None

    vehicle = data[0]
    if not isinstance(vehicle, dict):
        raise CartrackError("Cartrack returned an invalid vehicle record.", http_status=200)
    try:
        returned_registration = validate_registration(vehicle.get("registration"))
    except CartrackError:
        raise CartrackError("Cartrack returned an invalid vehicle registration field.", http_status=200) from None
    returned_id = vehicle.get("vehicle_id")
    if returned_registration != registration or (
        vehicle_id is not None and (type(returned_id) is not int or returned_id != vehicle_id)
    ):
        raise CartrackError("Cartrack returned a vehicle outside the approved scope.", http_status=200)
    return vehicle


def resolve_vehicle_id(document, registration):
    """Resolve a single permitted registration without scanning additional pages."""
    vehicle = matching_vehicle(document, registration)
    if "meta" in document:
        meta = document["meta"]
        if not isinstance(meta, dict):
            raise CartrackError("Cartrack returned invalid vehicle lookup pagination.", http_status=200)
        total = meta.get("total", int(vehicle is not None))
        last_page = meta.get("last_page", 1)
        if type(total) is not int or type(last_page) is not int or total < 0 or last_page < 0:
            raise CartrackError("Cartrack returned invalid vehicle lookup pagination.", http_status=200)
        if total > 1 or last_page > 1:
            raise CartrackError("The registration lookup was ambiguous. GPS was not requested.", http_status=200)
        if total != int(vehicle is not None):
            raise CartrackError("Cartrack returned inconsistent vehicle lookup pagination.", http_status=200)
    if vehicle is None:
        return None
    vehicle_id = vehicle.get("vehicle_id")
    if type(vehicle_id) is not int or vehicle_id <= 0:
        raise CartrackError("Cartrack did not return a valid vehicle ID for the approved plate.", http_status=200)
    return vehicle_id


def normalize_location(document, registration, *, vehicle_id=None, inspect_schema=False):
    """Keep only the documented telemetry for the matching vehicle."""
    status = 200
    vehicle = matching_vehicle(document, registration, vehicle_id=vehicle_id)
    if vehicle is None:
        return LookupResult(status, None, describe_schema(document) if inspect_schema else ())

    position = vehicle.get("location")
    if position is None:
        position = {}
    if not isinstance(position, dict):
        raise CartrackError("Cartrack returned an invalid location field.", http_status=status)

    def coordinate(name, bound):
        value = position.get(name)
        if value is None:
            return None
        if type(value) not in (int, float) or not -bound <= value <= bound:
            raise CartrackError("Cartrack returned invalid GPS coordinates.", http_status=status)
        return float(value)

    updated = position.get("updated")
    speed = vehicle.get("speed")
    ignition = vehicle.get("ignition")
    idling = vehicle.get("idling")
    bearing = vehicle.get("bearing")
    for value, expected in ((updated, str), (speed, int), (ignition, bool), (idling, bool)):
        if value is not None and type(value) is not expected:
            raise CartrackError("Cartrack returned an invalid telemetry field.", http_status=status)
    location = VehicleLocation(
        registration=registration,
        latitude=coordinate("latitude", 90),
        longitude=coordinate("longitude", 180),
        speed_kmh=speed,
        gps_updated=updated,
        ignition=ignition,
        idling=idling,
        bearing=bearing if type(bearing) is int and 0 <= bearing <= 360 else None,
    )
    return LookupResult(status, location, describe_schema(document) if inspect_schema else (), vehicle_found=True)


def retrieve_mock(registration=DEFAULT_MOCK_REGISTRATION, *, inspect_schema=False, now=None):
    """Create fictional payloads with the same shape as the documented response."""
    registration = validate_registration(registration)
    now = now or datetime.now(timezone.utc)
    data = []
    if registration in {"DEMO001", "DEMO002", "DEMO003"}:
        updated = now - (timedelta(hours=2) if registration == "DEMO003" else timedelta(minutes=1))
        has_fix = registration != "DEMO002"
        data = [{
            "vehicle_id": 1, "registration": registration, "speed": 25, "ignition": True, "idling": False,
            "bearing": 48 if registration == "DEMO001" else None,
            "location": {
                "latitude": 1.25 if has_fix else None, "longitude": 103.75 if has_fix else None,
                "updated": updated.isoformat(sep=" ", timespec="seconds") if has_fix else None,
                "gps_fix_type": 3 if has_fix else 0, "geofence_ids": [],
            },
        }]
    return normalize_location({"data": data}, registration, inspect_schema=inspect_schema)


def get_document(session, url, params):
    try:
        response = session.get(url, params=params, timeout=REQUEST_TIMEOUT, verify=True, allow_redirects=False)
    except requests.Timeout:
        raise CartrackError("The Cartrack request timed out.") from None
    except requests.RequestException:
        raise CartrackError("Could not connect securely to Cartrack.") from None

    status = response.status_code
    if status == 404:
        return status, None
    if status != 200:
        messages = {
            401: "Cartrack rejected the API credentials.",
            403: "Cartrack denied access for this API user.",
            429: "Cartrack rate limit reached. Follow the provider's retry interval before another approved test.",
            503: "The Cartrack service is temporarily unavailable.",
        }
        message = messages.get(status, "Cartrack did not return a successful response.")
        retry_after = None
        if status == 429:
            for header in ("Retry-After", "X-RateLimit-Retry-After-Seconds"):
                wait = response.headers.get(header)
                if isinstance(wait, str) and re.fullmatch(r"[0-9]{1,8}", wait):
                    retry_after = max(retry_after or 0, int(wait))
            if retry_after is not None:
                message = f"Cartrack rate limit reached. Wait at least {retry_after} seconds."
        raise CartrackError(message, http_status=status, retry_after=retry_after)
    try:
        document = response.json()
    except (ValueError, RecursionError):
        raise CartrackError("Cartrack returned invalid JSON.", http_status=status) from None
    return status, document


def retrieve_live(registration, *, confirm_authorized=False, max_requests=None, inspect_schema=False):
    """Look up the approved plate, then fetch one status by its resolved ID."""
    if confirm_authorized is not True:
        raise CartrackError("Live access requires explicit authorisation.")
    if type(max_requests) is not int or max_requests != LIVE_REQUEST_LIMIT:
        raise CartrackError("Explicitly approve a two-request budget for lookup and GPS status.")
    registration = validate_registration(registration)
    approved_plate = os.environ.get("CARTRACK_APPROVED_REGISTRATION", "")
    try:
        permitted = registration == validate_registration(approved_plate)
    except CartrackError:
        permitted = False
    if not permitted:
        raise CartrackError("The requested vehicle has no matching approved registration.")

    settings = cartrack_settings(os.environ)
    return retrieve_fleet_vehicle(approved_plate, settings=settings, inspect_schema=inspect_schema)


def cartrack_settings(values):
    """Validate the three runtime settings without putting their values in errors."""
    base_url = values.get("CARTRACK_BASE_URL", "").strip()
    username = values.get("CARTRACK_API_USERNAME", "")
    password = values.get("CARTRACK_API_PASSWORD", "")
    if not BASE_URL.fullmatch(base_url):
        raise CartrackError("Configure a documented Cartrack regional HTTPS base URL ending in /rest.")
    if ":" in username or any(
        not value.strip() or not value.isprintable() or any(ord(char) > 255 for char in value)
        for value in (username, password)
    ):
        raise CartrackError("Configure valid CARTRACK_API_USERNAME and CARTRACK_API_PASSWORD settings.")

    return base_url.rstrip("/"), requests.auth.HTTPBasicAuth(username, password)


def retrieve_fleet_vehicle(plate, *, settings, inspect_schema=False):
    """Get one verified plate's status within the permissions of the API account."""
    registration = validate_registration(plate)
    root, auth = settings
    with requests.Session() as session:
        # Keep TLS validation on and avoid implicit proxies or .netrc credentials.
        session.trust_env = False
        session.auth = auth
        session.headers["Accept"] = "application/json"
        status, document = get_document(
            session, root + "/vehicles", {"filter[registrations]": plate.strip(), "page": 1, "limit": 2},
        )
        vehicle_id = resolve_vehicle_id(document, registration) if status == 200 else None
        if vehicle_id is None:
            schema = describe_schema(document) if inspect_schema and status == 200 else ()
            return LookupResult(status, None, schema)
        status, document = get_document(session, root + "/vehicles/status", {"filter[vehicle_id]": vehicle_id})

    if status == 404:
        return LookupResult(status, None, vehicle_found=True)
    result = normalize_location(document, registration, vehicle_id=vehicle_id, inspect_schema=inspect_schema)
    return replace(result, vehicle_found=True) if result.location is None else result
