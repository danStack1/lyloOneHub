"""Bounded, session-only Pax retrieval for verified Daily Trips rows."""

from collections import deque
from math import ceil
from secrets import token_urlsafe
from threading import Lock
from time import monotonic

from flask import Blueprint, current_app, g, jsonify, request

from .trip_details import PaxError, extract_pax, make_details_reader, read_mock_details, valid_details_id
from .trips_api import parse_date

DEFAULT_PAX_REQUESTS_PER_MINUTE = 30
pax_api = Blueprint("pax_api", __name__, url_prefix="/api/school")


class PassengerCounts:
    def __init__(self, scope, *, live=False, portal=False, auto=False, concurrency=2, max_requests=None, per_minute=None):
        if not 1 <= concurrency <= 4:
            raise ValueError("Use a Pax concurrency of 1 to 4.")
        if live and scope is None:
            raise ValueError("Live Pax requires live School Trips.")
        for limit in (max_requests, per_minute):
            if limit is not None and (type(limit) is not int or limit < 1):
                raise ValueError("Pax request limits must be positive integers.")
        self.scope = scope
        self.details_reader = make_details_reader(raw=True) if scope is not None and portal else None
        self.reader = read_mock_details if scope is None else None
        if live:
            self.reader = self.read_count if self.details_reader else make_details_reader()
        self.auto = auto
        self.concurrency = concurrency
        bounded = scope is not None and (live or portal)
        self.remaining = max_requests if bounded else None
        self.per_minute = (per_minute or DEFAULT_PAX_REQUESTS_PER_MINUTE) if bounded else None
        self.in_flight = set()
        self.attempts = deque()
        self.resume_at = 0
        self.lock = Lock()

    def read_count(self, trip_id):
        return extract_pax(self.details_reader(trip_id), trip_id)

    def fresh_details(self, day, trip_id):
        # Tracking never uses the Pax cache. Both consumers share one budget and in-flight set.
        key = (day, trip_id)
        with self.lock:
            self.reserve(key)
        try:
            document = self.details_reader(trip_id)
            self.remember_pax(day, trip_id, document)
            return document
        except PaxError as error:
            self.record_limit(error)
            raise
        finally:
            with self.lock:
                self.in_flight.discard((g.dashboard, key))

    def remember_pax(self, day, trip_id, document):
        if not self.reader:
            return
        try:
            count = extract_pax(document, trip_id)
        except PaxError:
            return
        if count is not None:
            with self.lock:
                g.dashboard.pax_cache[(day, trip_id)] = count

    def record_limit(self, error):
        if isinstance(error, PaxError) and error.status == 429 and error.retry_after is not None:
            with self.lock:
                self.resume_at = max(self.resume_at, monotonic() + error.retry_after)

    def begin(self, day):
        if not self.reader:
            return None
        generation = token_urlsafe(18)
        with self.lock:
            g.dashboard.pax_schedules[day] = (generation, frozenset())
        return generation

    def verify(self, day, generation, result):
        ids = []
        with self.lock:
            current = g.dashboard.pax_schedules.get(day)
            if current and current[0] == generation and result["retrieval"]["complete"]:
                for trip in result["records"]:
                    trip_id = trip["trip_id"]
                    if not valid_details_id(trip_id) or trip.get("business_vertical") != "school":
                        continue
                    ids.append(trip_id)
                    key = (day, trip_id)
                    if trip["pax"] is not None:
                        g.dashboard.pax_cache[key] = trip["pax"]
                    if key in g.dashboard.pax_cache:
                        trip["pax"] = g.dashboard.pax_cache[key]
                        trip["pax_state"] = "loaded" if trip["pax"] is not None else "unavailable"
                g.dashboard.pax_schedules[day] = (generation, frozenset(ids))
        return {"schedule": generation if ids else None, "eligible_trip_ids": ids,
                "auto": self.auto, "concurrency": self.concurrency}

    def reserve(self, key):
        # The caller holds the shared lock. Retries count only if an upstream request starts.
        if self.remaining == 0:
            raise PaxError("The approved Trip Details request budget is exhausted.", status=429)
        now = monotonic()
        if now < self.resume_at:
            wait = ceil(self.resume_at - now)
            raise PaxError("Trip Details requests are paused. Try again later.", status=429, retry_after=wait)
        while self.attempts and self.attempts[0] <= now - 60:
            self.attempts.popleft()
        if self.per_minute is not None and len(self.attempts) >= self.per_minute:
            wait = ceil(self.attempts[0] + 60 - now)
            raise PaxError("The Trip Details request rate limit was reached.", status=429, retry_after=wait)
        if (g.dashboard, key) in self.in_flight or len(self.in_flight) >= self.concurrency:
            raise PaxError("A Trip Details request is already running. Try again shortly.", status=409)
        self.in_flight.add((g.dashboard, key))
        if self.per_minute is not None:
            self.attempts.append(now)
        if self.remaining is not None:
            self.remaining -= 1

    def load(self, day, generation, trip_id):
        if not self.reader or (self.scope and not self.scope.allows(day)):
            raise PaxError("Passenger count retrieval is unavailable for this date.", status=403)
        key = (day, trip_id)
        with self.lock:
            current = g.dashboard.pax_schedules.get(day)
            if not current or current[0] != generation or trip_id not in current[1]:
                raise PaxError("Retrieve a complete schedule containing this trip first.", status=403)
            if key in g.dashboard.pax_cache:
                return g.dashboard.pax_cache[key]
            self.reserve(key)
        try:
            count = self.reader(trip_id)
        except Exception as error:
            with self.lock:
                self.in_flight.discard((g.dashboard, key))
            self.record_limit(error)
            raise
        with self.lock:
            g.dashboard.pax_cache[key] = count
            self.in_flight.discard((g.dashboard, key))
            current = g.dashboard.pax_schedules.get(day)
            if not current or current[0] != generation:
                raise PaxError("The trip schedule changed during retrieval.", status=409)
        return count


@pax_api.post("/trip-pax")
def trip_pax():
    # A JSON POST avoids trip identifiers in the local access log.
    origin = request.headers.get("Origin")
    if request.headers.get("Sec-Fetch-Site") not in (None, "none", "same-origin") or (
        origin is not None and origin != request.host_url.rstrip("/")
    ):
        return jsonify(error="Open the local Daily Trips page to load passenger counts."), 403
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or set(payload) != {"date", "trip_id", "schedule"} or (
        not valid_details_id(payload.get("trip_id")) or not isinstance(payload.get("schedule"), str)
        or len(payload["schedule"]) > 64
    ):
        return jsonify(error="Supply a valid passenger count request."), 400
    try:
        day = parse_date(payload, "date")
    except ValueError as error:
        return jsonify(error=str(error)), 400

    try:
        count = current_app.extensions["passenger_counts"].load(day, payload["schedule"], payload["trip_id"])
    except PaxError as error:
        response = jsonify(error=str(error), pause=error.pause_queue)
        if error.retry_after is not None:
            response.headers["Retry-After"] = str(error.retry_after)
        return response, error.status
    except Exception:
        return jsonify(error="Passenger count retrieval failed."), 502
    return jsonify(pax=count)


@pax_api.after_request
def no_cache(response):
    response.headers["Cache-Control"] = "no-store"
    return response
