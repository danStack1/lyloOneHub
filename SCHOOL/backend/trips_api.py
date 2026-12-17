"""Local School Trips endpoints for the dashboard and legacy mock clients."""

from datetime import date

from flask import Blueprint, current_app, g, jsonify, request

from .daily_trips import build_daily_schedule
from .internal_remarks import (
    MAX_REMARK_LENGTH, MAX_REMARKS_PER_SAVE, RemarkConflict, RemarksStorageError, note_id, valid_remark, valid_trip_id,
)
from .trip_provider import TripProvider, TripProviderUnavailable, TripQuery

trips_api = Blueprint("trips_api", __name__, url_prefix="/api/school")

# These flags are accepted in the observed request shape. Alternate filter modes
# can be added once their meaning and response fields have been confirmed.
UNSUPPORTED_FLAGS = ("display_swat_trip", "location_violation_only", "urgent_only")


def parse_date(payload, key):
    value = payload.get(key)
    if isinstance(value, str):
        try:
            parsed = date.fromisoformat(value)
        except ValueError:
            pass
        else:
            if parsed.isoformat() == value:
                return parsed
    raise ValueError(f"{key} must be a valid date in YYYY-MM-DD format.")


def parse_query(payload):
    if not isinstance(payload, dict):
        raise ValueError("Send a JSON object with start_date and end_date.")
    if payload.get("business_vertical", ["school"]) != ["school"]:
        raise ValueError("business_vertical must be [school].")
    for flag in UNSUPPORTED_FLAGS:
        if payload.get(flag, False) is not False:
            raise ValueError(f"{flag} must be false in the mock API.")

    start_date = parse_date(payload, "start_date")
    end_date = parse_date(payload, "end_date")
    if start_date > end_date:
        raise ValueError("start_date must be on or before end_date.")

    page_number = payload.get("pageNumber", 1)
    page_size = payload.get("pageSize", 20)
    if type(page_number) is not int or page_number < 1:
        raise ValueError("pageNumber must be a positive integer.")
    if type(page_size) is not int or not 1 <= page_size <= 100:
        raise ValueError("pageSize must be an integer from 1 to 100.")
    return TripQuery(start_date, end_date, page_number, page_size)


@trips_api.after_request
def no_cache(response):
    response.headers["Cache-Control"] = "no-store"
    return response


@trips_api.get("/trips")
def daily_schedule():
    try:
        if len(request.args.getlist("date")) != 1:
            raise ValueError("Supply one date in YYYY-MM-DD format.")
        service_date = parse_date(request.args, "date")
    except ValueError as error:
        return jsonify(error=str(error)), 400

    scope = current_app.extensions.get("daily_live_scope")
    if scope is not None:
        if not scope.allows(service_date):
            return jsonify(error="Live retrieval is limited to the approved date range."), 403
        if request.headers.get("Sec-Fetch-Site") not in (None, "none", "same-origin"):
            return jsonify(error="Open the local School Operations page to retrieve live trips."), 403

    tracking = current_app.extensions["vehicle_tracking"]
    tracking_token = tracking.begin(service_date)
    pax = current_app.extensions["passenger_counts"]
    pax_generation = pax.begin(service_date)
    with g.dashboard.lock:
        g.dashboard.remarks.pop(service_date, None)

    try:
        if scope is not None:
            result, upstream_status = current_app.extensions["daily_live_reader"](service_date)
        else:
            result, upstream_status = build_daily_schedule(
                current_app.extensions["trip_provider"],
                service_date,
                page_size=current_app.config["DAILY_TRIPS_PAGE_SIZE"],
                max_pages=current_app.config["DAILY_TRIPS_MAX_PAGES"],
            )
    except Exception:
        # Keep unexpected provider details and record values out of the response and logs.
        return jsonify(error="The local trip service could not process this request."), 500

    if not result["retrieval"]["complete"] and not result["records"]:
        if upstream_status in (401, 403):
            return jsonify(**result, error="The portal rejected access. Ask the operator to verify the approved credentials and permissions."), 502
        return jsonify(**result, error="Trips could not be retrieved. Try again later."), 503
    result["vehicle_tracking"] = tracking.verify(service_date, tracking_token, result)
    result["passenger_counts"] = pax.verify(service_date, pax_generation, result)
    return jsonify(attach_internal_remarks(result, service_date))


def attach_internal_remarks(result, service_date):
    store = current_app.extensions.get("internal_remarks_store")
    notes, versions = {}, {}
    message = ""
    editable = False
    ids = {trip["trip_id"]: trip.get("remark_key")
           for trip in result["records"] if valid_trip_id(trip["trip_id"])}
    if store is None:
        message = "Company approval for local live note storage is required."
    else:
        try:
            notes, versions = store.read(service_date.isoformat(), ids, with_versions=True)
        except RemarksStorageError:
            message = "Saved internal remarks are unavailable. Editing is disabled for this retrieval."
        else:
            if not result["retrieval"]["complete"]:
                message = "Retrieve a complete trip list before editing internal remarks."
            else:
                with g.dashboard.lock:
                    g.dashboard.remarks[service_date] = ids
                    for trip_id, key in ids.items():
                        identity = note_id(service_date, trip_id, key)
                        g.dashboard.versions[identity] = versions.get(identity, "0")
                editable = bool(ids)

    for trip in result["records"]:
        trip["internal_remark"] = notes.get(trip["trip_id"], "")
        identity = note_id(service_date, trip["trip_id"], trip.get("remark_key"))
        trip["remark_version"] = versions.get(identity, "0")
    result["internal_remarks"] = {"editable": editable, "max_length": MAX_REMARK_LENGTH, "message": message}
    return result


@trips_api.route("/internal-remarks", methods=["GET", "POST"])
def internal_remarks():
    if request.headers.get("Sec-Fetch-Site") not in (None, "none", "same-origin"):
        return jsonify(error="Open the local School Operations page to access internal remarks."), 403
    origin = request.headers.get("Origin")
    if origin is not None and origin != request.host_url.rstrip("/"):
        return jsonify(error="Open the local School Operations page to access internal remarks."), 403

    store = current_app.extensions.get("internal_remarks_store")
    if store is None:
        return jsonify(error="Local storage of live internal remarks is not authorised."), 403

    writing = request.method == "POST"
    payload = request.get_json(silent=True) if writing else request.args
    if writing and not isinstance(payload, dict):
        return jsonify(error="Send a JSON object with a date and remarks."), 400
    if not writing and len(request.args.getlist("date")) != 1:
        return jsonify(error="Supply one date in YYYY-MM-DD format."), 400
    scope = current_app.extensions.get("daily_live_scope")
    with g.dashboard.lock:
        schedules = g.dashboard.remarks.copy()
        baseline = g.dashboard.versions.copy()
    try:
        default_date = parse_date(payload, "date") if not writing or "date" in payload else None
        if default_date and scope is not None and not scope.allows(default_date):
            return jsonify(error="The date is outside the approved live range."), 403
        if not writing:
            verified = schedules.get(default_date)
            if verified is None:
                return jsonify(error="Retrieve a complete trip list for this date first."), 409
            iso = default_date.isoformat()
            notes = store.read(iso, verified)
            return jsonify(date=iso, remarks=[{"trip_id": trip_id, "text": text} for trip_id, text in notes.items()])

        edits = payload.get("remarks")
        if not isinstance(edits, list) or not 1 <= len(edits) <= MAX_REMARKS_PER_SAVE:
            return jsonify(error="Supply one or more remarks from the retrieved schedule."), 400
        changes = {}
        shared = {}
        expected = {}
        for edit in edits:
            if not isinstance(edit, dict) or not valid_trip_id(edit.get("trip_id")):
                return jsonify(error="Each remark must have a valid trip ID."), 400
            trip_id, text = edit["trip_id"], edit.get("text")
            if not valid_remark(text):
                return jsonify(error=f"Each remark must be plain text up to {MAX_REMARK_LENGTH} characters."), 400
            service_date = parse_date(edit, "date") if "date" in edit or default_date is None else default_date
            if scope is not None and not scope.allows(service_date):
                return jsonify(error="The date is outside the approved live range."), 403
            verified = schedules.get(service_date)
            if verified is None:
                return jsonify(error="Retrieve a complete trip list for this date first."), 409
            if trip_id not in verified:
                return jsonify(error="One or more trips are not verified for this date."), 403
            key = verified[trip_id]
            target, identity = (shared, key) if key else (changes.setdefault(service_date.isoformat(), {}), trip_id)
            if identity in target:
                return jsonify(error="Each internal remark may appear only once per save."), 400
            target[identity] = text
            logical_id = note_id(service_date, trip_id, key)
            version = edit.get("version", baseline.get(logical_id))
            if not isinstance(version, str) or len(version) > 64:
                return jsonify(error="Retrieve the schedule again to check the current remark."), 409
            expected[logical_id] = version
        if len(changes) == 1 and not shared:
            iso, notes = next(iter(changes.items()))
            revisions = store.save(iso, notes, expected)
        else:
            revisions = store.save_batch(changes, shared, expected)
        with g.dashboard.lock:
            g.dashboard.versions.update(revisions)
    except RemarkConflict:
        return jsonify(error="Someone else changed a remark. Copy your drafts, reload the trips and review the latest notes before saving again."), 409
    except ValueError as error:
        return jsonify(error=str(error)), 400
    except RemarksStorageError:
        message = "Internal remarks could not be saved. Please try again." if writing else "Saved internal remarks are unavailable."
        return jsonify(error=message), 503
    if any("version" in edit for edit in edits):
        return jsonify(saved=len(edits), versions=[revisions[key] for key in expected])
    return jsonify(saved=len(edits))


@trips_api.post("/trips")
def list_trips():
    if "daily_live_scope" in current_app.extensions:
        return jsonify(error="Use Daily Trips to retrieve records in live mode."), 405
    try:
        query = parse_query(request.get_json(silent=True))
    except ValueError as error:
        return jsonify(error=str(error)), 400

    provider: TripProvider = current_app.extensions["trip_provider"]
    try:
        page = provider.list_trips(query)
    except TripProviderUnavailable:
        return jsonify(error="Trips are temporarily unavailable. Try again later."), 503

    return jsonify(data={
        "lists": page.records,
        "pagination": {
            "pageNumber": query.page_number,
            "pageSize": query.page_size,
            "total": page.total,
            "hasNextPage": query.page_number * query.page_size < page.total,
        },
    })
