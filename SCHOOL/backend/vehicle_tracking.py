"""Local tracking for assigned, verified Daily Trips vehicles."""

import os
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from math import ceil
from pathlib import Path
from secrets import token_hex
from threading import Lock
from time import monotonic

from dotenv import dotenv_values

from flask import Blueprint, current_app, jsonify, request
from itsdangerous import BadData, URLSafeTimedSerializer

from cartrack import DEFAULT_MAX_GPS_AGE, CartrackError, cartrack_settings, retrieve_fleet_vehicle, retrieve_mock, validate_registration

from .internal_remarks import valid_trip_id
from .trips_api import parse_date
from .routing import (
    FictionalRouting, MOCK_SERVICE_DATE, SINGAPORE_TIME, OneMapRouting, RoutingUnavailable, journey_phase, plan_route,
)

tracking_api = Blueprint("tracking_api", __name__, url_prefix="/api/school")
MOCK_FLEET = {"DEMO-PLATE": "DEMO001", "DEMO-NOFIX": "DEMO002", "DEMO-STALE": "DEMO003"}


DEFAULT_TRACKING_RATE = 30
TRACKING_WINDOW_SECONDS = 60
CARTRACK_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
CARTRACK_ENV_KEYS = ("CARTRACK_BASE_URL", "CARTRACK_API_USERNAME", "CARTRACK_API_PASSWORD")


def load_cartrack_settings():
    """Load only Cartrack's runtime settings. Never export dotenv values to the process."""
    try:
        values = dotenv_values(CARTRACK_ENV_FILE, interpolate=False)
    except (OSError, UnicodeError):
        raise CartrackError("Could not read the local Cartrack configuration.") from None
    return cartrack_settings({key: os.environ.get(key, values.get(key) or "") for key in CARTRACK_ENV_KEYS})


@dataclass(frozen=True, repr=False)
class Assignment:
    plate: str
    pickup: str | None
    dropoff: str | None
    status: str | None
    picked_up: str | None


class VehicleTracking:
    def __init__(self, live_scope, max_checks, checks_per_minute=None, *, onemap=False, preview_tiles=False,
                 verified_pickup_flag=False, gps_interval=30, route_interval=90):
        self.scope = live_scope
        self.mode = "mock" if live_scope is None else "disabled"
        self.approved_plate = None
        self.settings = None
        if max_checks is not None or checks_per_minute is not None:
            if live_scope is None:
                raise ValueError("Live Cartrack checks require a live trip scope.")
            for limit in (max_checks, checks_per_minute):
                if limit is not None and (type(limit) is not int or not 1 <= limit <= 60):
                    raise ValueError("Cartrack limits must be between 1 and 60.")
            # A process-level plate restriction remains available for older deployments.
            restricted_plate = os.environ.get("CARTRACK_APPROVED_REGISTRATION")
            if restricted_plate:
                try:
                    self.approved_plate = validate_registration(restricted_plate)
                except CartrackError:
                    raise CartrackError("CARTRACK_APPROVED_REGISTRATION contains an invalid plate.") from None
            self.settings = load_cartrack_settings()
            self.mode = "live"
        if onemap and self.mode != "live":
            raise ValueError("Live OneMap requires live vehicle tracking.")
        if preview_tiles and self.mode != "mock":
            raise ValueError("OneMap preview tiles are available with fictional trips only.")
        self.routing = OneMapRouting.from_environment() if onemap else (FictionalRouting() if self.mode == "mock" else None)
        self.tiles = onemap or preview_tiles
        self.verified_pickup_flag = verified_pickup_flag
        self.gps_interval = gps_interval
        self.route_interval = route_interval
        self.signer = URLSafeTimedSerializer(token_hex(32), salt="vehicle-tracking-fix")
        self.remaining_checks = max_checks
        self.checks_per_minute = checks_per_minute or DEFAULT_TRACKING_RATE
        self.attempt_times = deque()
        self.resume_at = 0
        self.schedules = {}
        self.in_flight = set()
        self.lock = Lock()

    def begin(self, service_date):
        """Invalidate old assignments as soon as a new trip retrieval starts."""
        if self.mode == "disabled":
            return None
        token = token_hex(16)
        with self.lock:
            self.schedules[service_date] = (token, {})
        return token

    def verify(self, service_date, token, result):
        plates = {}
        if token is not None and result["retrieval"]["complete"]:
            for trip in result["records"]:
                if not valid_trip_id(trip.get("trip_id")):
                    continue
                try:
                    assigned_plate = trip.get("driver_plate_number")
                    plate = validate_registration(assigned_plate)
                except CartrackError:
                    continue
                if self.mode == "mock" and plate in MOCK_FLEET:
                    tracked_plate = plate
                    picked_up = "no" if plate == "DEMO-PLATE" else None
                elif self.mode == "live" and (self.approved_plate is None or plate == self.approved_plate):
                    tracked_plate = assigned_plate.strip()
                    picked_up = trip.get("portal_pickup_flag") if self.verified_pickup_flag else None
                else:
                    continue
                plates[trip["trip_id"]] = Assignment(
                    tracked_plate, trip.get("routing_pickup", trip.get("first_location")),
                    trip.get("routing_dropoff", trip.get("dropoff_location")),
                    trip.get("trip_status"), picked_up,
                )
        with self.lock:
            current = self.schedules.get(service_date)
            if current is None or current[0] is not token:
                plates = {}
            elif plates:
                self.schedules[service_date] = (token, plates)
            else:
                self.schedules.pop(service_date)
        return {"mode": self.mode, "eligible_trip_ids": list(plates),
                "routing_enabled": self.routing is not None, "street_tiles": self.tiles,
                "gps_interval": self.gps_interval, "route_interval": self.route_interval}

    def assignment(self, service_date, trip_id):
        if self.mode == "disabled" or (self.scope is not None and not self.scope.allows(service_date)):
            raise TrackingUnavailable("Live tracking is unavailable for this service date.", 403)
        with self.lock:
            token, assignments = self.schedules.get(service_date, (None, {}))
            assignment = assignments.get(trip_id)
        if assignment is None:
            raise TrackingUnavailable("This trip has no verified vehicle assignment. Retrieve the trips again.", 403)
        return token, assignment

    @contextmanager
    def request_slot(self, service_date, trip_id):
        key = (service_date, trip_id)
        with self.lock:
            if key in self.in_flight:
                raise TrackingUnavailable("A tracking request is already running for this trip.", 409)
            self.in_flight.add(key)
        try:
            yield
        finally:
            with self.lock:
                self.in_flight.discard(key)

    def locate(self, service_date, trip_id):
        token, assignment = self.assignment(service_date, trip_id)
        plate = assignment.plate
        with self.lock:
            if self.mode == "live":
                self.reserve_live_check()

        if self.mode == "mock":
            result = retrieve_mock(MOCK_FLEET[plate])
        else:
            try:
                result = retrieve_fleet_vehicle(plate, settings=self.settings)
            except CartrackError as error:
                if error.http_status == 429:
                    wait = error.retry_after if error.retry_after is not None else TRACKING_WINDOW_SECONDS
                    with self.lock:
                        self.resume_at = max(self.resume_at, monotonic() + wait)
                    raise TrackingUnavailable(
                        f"Cartrack is rate-limiting requests. Try again in {wait} seconds.", 429, retry_after=wait,
                    ) from None
                raise

        with self.lock:
            current = self.schedules.get(service_date)
            if current is None or current[0] is not token:
                raise TrackingUnavailable("The trip list changed during tracking. Try the current row.", 409)
        return result, token, assignment

    def route_fix(self, service_date, trip_id, generation, result):
        if self.routing is None or not result.vehicle_found:
            return None
        location = result.location
        point, valid_until = None, 0
        if location is not None and location.freshness() == "recent":
            point = [location.latitude, location.longitude]
            valid_until = (datetime.fromisoformat(location.gps_updated) + DEFAULT_MAX_GPS_AGE).timestamp()
        # Proof of the fleet match can still unlock stop markers when GPS is unavailable.
        return self.signer.dumps({
            "date": service_date.isoformat(), "trip": trip_id, "generation": generation,
            "point": point, "until": valid_until,
        })

    def route(self, service_date, trip_id, signed_fix):
        generation, assignment = self.assignment(service_date, trip_id)
        if self.routing is None:
            raise TrackingUnavailable("Live OneMap Search and Routing are disabled.", 403)
        today = MOCK_SERVICE_DATE if self.mode == "mock" else datetime.now(SINGAPORE_TIME).date().isoformat()
        phase = journey_phase(assignment.status, assignment.picked_up, service_date.isoformat(), today)
        if signed_fix is None:
            raise TrackingUnavailable("Verify the vehicle with Cartrack before requesting trip routes.", 403)
        try:
            fix = self.signer.loads(signed_fix, max_age=max(90, self.gps_interval * 2))
        except BadData:
            raise TrackingUnavailable("The GPS snapshot expired. Refresh the vehicle position.", 409) from None
        if (fix["date"], fix["trip"], fix["generation"]) != (service_date.isoformat(), trip_id, generation):
            raise TrackingUnavailable("The GPS snapshot does not match this trip.", 403)
        point = fix["point"] if fix["until"] > datetime.now(timezone.utc).timestamp() else None
        result = plan_route(self.routing, pickup=assignment.pickup, dropoff=assignment.dropoff,
                            vehicle=point, phase=phase)
        if point and fix["until"] <= datetime.now(timezone.utc).timestamp():
            result["legs"] = [leg for leg in result["legs"] if leg["kind"] == "pickup_dropoff"]
            result["warnings"].append("The vehicle GPS position became stale during route calculation.")
        with self.lock:
            current = self.schedules.get(service_date)
            if current is None or current[0] is not generation:
                raise TrackingUnavailable("The trip list changed while routing.", 409)
        return result

    def reserve_live_check(self):
        # The caller holds self.lock so simultaneous clicks share the same budget.
        if self.remaining_checks == 0:
            raise TrackingUnavailable("The optional test-session Cartrack check limit has been reached.", 429)
        now = monotonic()
        if now < self.resume_at:
            wait = ceil(self.resume_at - now)
            raise TrackingUnavailable(f"Cartrack is rate-limiting requests. Try again in {wait} seconds.",
                                      429, retry_after=wait)
        while self.attempt_times and self.attempt_times[0] <= now - TRACKING_WINDOW_SECONDS:
            self.attempt_times.popleft()
        if len(self.attempt_times) >= self.checks_per_minute:
            wait = ceil(self.attempt_times[0] + TRACKING_WINDOW_SECONDS - now)
            raise TrackingUnavailable(f"Tracking is temporarily busy. Try again in {wait} seconds.",
                                      429, retry_after=wait)
        self.attempt_times.append(now)
        if self.remaining_checks is not None:
            self.remaining_checks -= 1


class TrackingUnavailable(Exception):
    def __init__(self, message, status, *, retry_after=None):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


@tracking_api.after_request
def no_cache(response):
    response.headers["Cache-Control"] = "no-store"
    return response


def local_tracking_request(*, route=False):
    # A POST keeps identifiers out of the URL/access log and requires a local JSON caller.
    if request.headers.get("Sec-Fetch-Site") not in (None, "none", "same-origin"):
        return None, (jsonify(error="Open the local School Operations page to track a vehicle."), 403)
    origin = request.headers.get("Origin")
    if origin is not None and origin != request.host_url.rstrip("/"):
        return None, (jsonify(error="Open the local School Operations page to track a vehicle."), 403)
    payload = request.get_json(silent=True)
    fields = {"date", "trip_id", "fix"} if route else {"date", "trip_id"}
    if not isinstance(payload, dict) or set(payload) != fields or not valid_trip_id(payload.get("trip_id")):
        return None, (jsonify(error="Supply a valid tracking request for this trip."), 400)
    if route and payload["fix"] is not None and (not isinstance(payload["fix"], str) or len(payload["fix"]) > 4096):
        return None, (jsonify(error="Supply a valid GPS snapshot."), 400)
    try:
        service_date = parse_date(payload, "date")
    except ValueError as error:
        return None, (jsonify(error=str(error)), 400)
    return (service_date, payload), None


@tracking_api.post("/vehicle-route")
def vehicle_route():
    parsed, error = local_tracking_request(route=True)
    if error is not None:
        return error
    service_date, payload = parsed
    tracking = current_app.extensions["vehicle_tracking"]
    try:
        with tracking.request_slot(service_date, payload["trip_id"]):
            return jsonify(tracking.route(service_date, payload["trip_id"], payload["fix"]))
    except TrackingUnavailable as error:
        return jsonify(error=str(error)), error.status
    except Exception:
        return jsonify(error="Driving routes are temporarily unavailable."), 502


@tracking_api.post("/vehicle-location")
def vehicle_location():
    parsed, error = local_tracking_request()
    if error is not None:
        return error
    service_date, payload = parsed
    tracking = current_app.extensions["vehicle_tracking"]
    try:
        with tracking.request_slot(service_date, payload["trip_id"]):
            result, generation, assignment = tracking.locate(service_date, payload["trip_id"])
    except TrackingUnavailable as error:
        response = jsonify(error=str(error))
        if error.retry_after is not None:
            response.headers["Retry-After"] = str(error.retry_after)
        return response, error.status
    except CartrackError as error:
        return jsonify(error=str(error)), 429 if error.http_status == 429 else 502
    except Exception:
        return jsonify(error="Vehicle tracking is temporarily unavailable."), 500

    location = result.location
    coordinates = (
        {"latitude": location.latitude, "longitude": location.longitude}
        if location and location.has_coordinates else None
    )
    return jsonify(
        mode=tracking.mode,
        registration=assignment.plate,
        route_fix=tracking.route_fix(service_date, payload["trip_id"], generation, result),
        vehicle_found=result.vehicle_found,
        coordinates=coordinates,
        gps_updated=location.gps_updated if location else None,
        freshness=location.freshness() if location else "unavailable",
        speed_kmh=location.speed_kmh if location else None,
        ignition=location.ignition if location else None,
        idling=location.idling if location else None,
    )
