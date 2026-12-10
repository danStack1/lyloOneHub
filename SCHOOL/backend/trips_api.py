"""Translate the local JSON request into a provider query."""

from datetime import date

from flask import Blueprint, current_app, jsonify, request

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


@trips_api.post("/trips")
def list_trips():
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
