"""Standalone, read-only School Trips API check. Defaults to offline mock data."""

import argparse
import os
import re
from collections import Counter
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

import requests
from dotenv import dotenv_values

from trip_normalization import normalize_trip
from trip_pagination import (
    DEFAULT_PAGE_SIZE, SUPPORTED_PAGE_SIZES, TripRetrievalError,
    pagination_integer, retrieve_trips, unpack_trip_response,
)

DEFAULT_DATE = "2026-12-10"
ENV_FILE = Path(__file__).with_name(".env")
PAGINATION_FIELDS = (
    ("pageNumber", "Page number", 1),
    ("pageSize", "Page size", 1),
    ("total", "Total records", 0),
    ("pageCount", "Page count", 0),
)
SCHEMA_FOCUS = (
    "customer_details", "driver_details", "first_location", "dropoff_location",
    "trip_detail", "pickup_time", "driver_payout", "total_price", "trip_status",
)

# Payloads can use personal information as a dictionary key. Only recognisable
# schema labels are displayed. Other keys get numbered labels within each path.
SCHEMA_NAMES = frozenset("""
    code data message trace_id lists pageCount pageNumber pageSize total
    id order_id project_id project_name category customer_details pickup_time
    first_location dropoff_location car_service_tier driver_details driver_payout
    total_price ops_remarks trip_detail trip_status business_vertical created_at
    updated_at start_time trip_no name phone driver_name capacity_id plate_number
    reason source_type sub_source_type trip_id driver_group_name car_type
    trip_progress arrive_time progress_status index trip_progress_status eta_status
    passenger_name passenger_action address actual_arrival_time_format pick_up_time
    driver_eta time status schedule_time_format upcoming_stop suggested_driver_payout
    order_source order_no is_urgent service_type project_no order_status order_payment_status
    order_source_type children total_child_trips trip_review rating content tags
    is_pooling_trip trip_type is_job_bidding_published publish_groups is_picked_up
    is_over in_shift features location_violation_status eds_number bundle_id
    publish_mode bundle_bidding_enabled
    latitude longitude lat lng coordinates location address_line_1 address_line_2
    postal_code street city country stops currency amount
""".split())

JSON_TYPE_NAMES = {
    dict: "object", list: "array", str: "string", int: "integer",
    float: "number", bool: "boolean", type(None): "null",
}

# Fictional examples. Values are never printed, including values in mock mode.
MOCK_TRIPS = [
    {
        "id": "demo-001",
        "trip_detail": {"start_time": "2026-12-10T07:30:00+08:00"},
        "trip_status": "TRIP_STATUS_DRIVER_ASSIGNED",
        "customer_details": {"name": "Fictional Rider A", "phone": None},
        "first_location": "Fictional Pickup A",
        "dropoff_location": "Fictional Drop-off A",
        "pickup_time": "07:30AM",
        "driver_payout": "62.50",
        "total_price": "90.00",
        "business_vertical": "school",
    },
    {
        "id": "demo-002",
        "trip_detail": {"start_time": "2026-12-10T15:00:00+08:00"},
        "driver_details": {"driver_name": "Fictional Driver B"},
        "first_location": None,
        "dropoff_location": "",
        "pickup_time": None,
        "driver_payout": "45.50",
        "total_price": None,
        "trip_status": None,
        "business_vertical": "school",
    },
    {
        "id": "demo-003",
        "trip_detail": {"start_time": "2026-12-11T08:00:00+08:00"},
        "business_vertical": "school",
    },
]


# Round out the default date to 53 fictional trips, including a short final page.
MOCK_TRIPS.extend(
    {
        "id": f"demo-{index:03d}",
        "trip_detail": {"start_time": "2026-12-10T08:00:00+08:00"},
        "trip_status": ("Pending", "Complete", "Void")[index % 3],
        "driver_details": {"driver_name": "Fictional Driver"},
        "driver_payout": "45.50",
        "total_price": "90.00",
        "business_vertical": "school",
    }
    for index in range(4, 55)
)


class ConnectionTestError(TripRetrievalError):
    """An error with a message that is safe to show in the terminal."""


def trip_date(value):
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        parsed = None
    if parsed is None or parsed.isoformat() != value:
        raise argparse.ArgumentTypeError("Use a valid trip date in YYYY-MM-DD format.")
    return value


def build_payload(selected_date, page_size=DEFAULT_PAGE_SIZE):
    return {
        "business_vertical": ["school"],
        "display_swat_trip": False,
        "end_date": selected_date,
        "location_violation_only": False,
        "pageNumber": 1,
        "pageSize": page_size,
        "start_date": selected_date,
        "urgent_only": False,
    }


def mock_response(payload):
    selected_date = payload["start_date"]
    matches = [
        trip for trip in MOCK_TRIPS
        if trip["trip_detail"]["start_time"].startswith(selected_date + "T")
    ]
    page_size = payload["pageSize"]
    offset = (payload["pageNumber"] - 1) * page_size
    return {
        "code": 0,
        "message": "Mock response",
        "trace_id": "fictional-trace",
        "data": {
            "lists": matches[offset:offset + page_size],
            "pageNumber": payload["pageNumber"],
            "pageSize": page_size,
            "total": len(matches),
            # Reproduce the reported portal discrepancy on the main mock date.
            "pageCount": 0 if selected_date == DEFAULT_DATE else (len(matches) + page_size - 1) // page_size,
        },
    }


def live_settings():
    # Read only this script's .env. Process variables take precedence.
    try:
        config = dotenv_values(ENV_FILE, interpolate=False)
    except (OSError, UnicodeError):
        raise ConnectionTestError("Could not read the local .env configuration.") from None

    endpoint = os.getenv("SCHOOL_PORTAL_ENDPOINT", config.get("SCHOOL_PORTAL_ENDPOINT") or "").strip()
    token = os.getenv("SCHOOL_PORTAL_BEARER_TOKEN", config.get("SCHOOL_PORTAL_BEARER_TOKEN") or "").strip()
    try:
        url = urlsplit(endpoint)
        valid_endpoint = (
            url.scheme == "https" and bool(url.hostname) and url.path not in {"", "/"}
            and url.username is None and url.password is None and not url.fragment
            and not any(character.isspace() for character in endpoint)
        )
    except ValueError:
        valid_endpoint = False
    if not valid_endpoint:
        raise ConnectionTestError("Set SCHOOL_PORTAL_ENDPOINT to the full approved HTTPS endpoint.")
    if not re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", token):
        raise ConnectionTestError("Set SCHOOL_PORTAL_BEARER_TOKEN to the approved token value only.")
    return endpoint, token


def fetch_live(payload, *, settings=None, show_status=True):
    endpoint, token = live_settings() if settings is None else settings
    try:
        # A new session has no browser cookies. Disable implicit .netrc credentials.
        with requests.Session() as session:
            session.trust_env = False
            response = session.post(
                endpoint,
                headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
                json=payload,
                timeout=(5, 15),
                allow_redirects=False,
            )
    except requests.exceptions.Timeout:
        raise ConnectionTestError("The portal request timed out.") from None
    except requests.exceptions.ConnectionError:
        raise ConnectionTestError("Could not connect securely to the portal.") from None
    except requests.exceptions.RequestException:
        raise ConnectionTestError("The portal request failed before a response could be read.") from None

    status = response.status_code
    if show_status:
        print(f"Response status: HTTP {status}")
    if status == 401:
        raise ConnectionTestError("Authentication failed. Check the approved token and its expiry.", status_code=status)
    if status == 403:
        raise ConnectionTestError("Access forbidden. Check the token's endpoint permissions.", status_code=status)
    if not 200 <= status < 300:
        raise ConnectionTestError("The portal did not return a successful HTTP response.")
    try:
        return response.json()
    except ValueError:
        raise ConnectionTestError("The portal response was not valid JSON.") from None


def collect_schema(document):
    """Combine types across the whole page, using [] for array elements."""
    types_by_path = {}
    unlisted_by_path = {}

    def visit(value, path):
        types_by_path.setdefault(path, set()).add(JSON_TYPE_NAMES[type(value)])
        if isinstance(value, dict):
            for key, nested in value.items():
                if key in SCHEMA_NAMES:
                    child_path = f"{path}.{key}"
                else:
                    labels = unlisted_by_path.setdefault(path, {})
                    number = labels.setdefault(key, len(labels) + 1)
                    child_path = f"{path}[unlisted field {number}]"
                visit(nested, child_path)
        elif isinstance(value, list):
            for item in value:
                visit(item, f"{path}[]")

    visit(document, "$")
    return types_by_path


def show_schema(document):
    types_by_path = collect_schema(document)
    print("Observed JSON schema (field paths and types only):")
    for path, types in sorted(types_by_path.items()):
        print(f"  {path}: {' | '.join(sorted(types))}")
    absent = [name for name in SCHEMA_FOCUS if f"$.data.lists[].{name}" not in types_by_path]
    if absent:
        print(f"Focus fields not observed on this page: {', '.join(absent)}")


def show_response(document, inspect_schema=False):
    data, trips = unpack_trip_response(document)

    print(f"Trips retrieved (page 1): {len(trips)}")
    pagination = {}
    for key, label, minimum in PAGINATION_FIELDS:
        value = data.get(key)
        # These four integer counters are the only JSON values we report.
        pagination[key] = pagination_integer(value, minimum)
        display = pagination[key] if pagination[key] is not None else "unavailable"
        print(f"{label}: {display}")

    total, size = pagination["total"], pagination["pageSize"]
    if total is not None and size is not None:
        estimate = (total + size - 1) // size
        if estimate != pagination["pageCount"]:
            print(f"Estimated page count from total and page size: {estimate}")

    if inspect_schema:
        show_schema(document)
        return

    # Use the same privacy rules when listing direct field names in normal mode.
    for label, keys in (
        ("Response field names", document.keys()),
        ("Data field names", data.keys()),
        ("Trip field names", {key for trip in trips for key in trip}),
    ):
        known = sorted(key for key in keys if key in SCHEMA_NAMES)
        unlisted = len(keys) - len(known)
        if unlisted:
            known.append(f"[{unlisted} unlisted]")
        print(f"{label}: {', '.join(known) or '(none)'}")


def show_retrieval(result):
    normalization_warnings = Counter()
    normalized_count = 0
    for record in result.records:
        normalized, warnings = normalize_trip(record)
        normalization_warnings.update(warnings)
        if normalized is not None:
            normalized_count += 1

    if result.complete:
        status = "complete"
    elif result.limit_reached:
        status = "incomplete (request limit reached)"
    elif result.expected_pages is not None and result.pages_validated == max(1, result.expected_pages):
        status = "incomplete (record validation failed)"
    else:
        status = "incomplete (retrieval stopped)"

    print(f"Retrieval status: {status}")
    print(f"Pages attempted: {result.pages_attempted}")
    print(f"Pages successfully processed: {result.pages_validated}")
    for page in result.page_diagnostics:
        received = page.records_received if page.records_received is not None else "unavailable"
        print(f"  Page {page.number}: received {received}, "
              f"new unique records {page.new_unique_records}, duplicates {page.duplicates}")
    print(f"Records retrieved across pages: {result.records_retrieved}")
    print(f"Unique records with valid IDs: {len(result.records)}")
    expected = result.reported_total if result.reported_total is not None else "unavailable"
    print(f"Expected record count: {expected}")
    print(f"Duplicate trip IDs: {result.duplicate_ids}")
    print(f"Conflicting duplicate records: {result.conflicting_duplicates}")
    print(f"Missing or invalid trip IDs: {result.missing_ids}")
    print(f"Successfully normalised records: {normalized_count}")
    print(f"Validation warnings: {len(result.warnings) + sum(normalization_warnings.values())}")
    for warning in result.warnings:
        print(f"  {warning}")
    for warning, count in sorted(normalization_warnings.items()):
        print(f"  {warning} ({count})")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", type=trip_date, default=DEFAULT_DATE, help="Trip date (YYYY-MM-DD).")
    parser.add_argument("--live", action="store_true", help="Select the approved live endpoint.")
    parser.add_argument("--confirm-authorized", action="store_true", help="Confirm approval for the selected requests.")
    parser.add_argument("--page-size", type=int, choices=SUPPORTED_PAGE_SIZES,
                        default=DEFAULT_PAGE_SIZE, help="Records per request (default: %(default)s).")
    parser.add_argument("--schema", action="store_true", help="Show observed JSON field paths and types on page 1.")
    parser.add_argument("--all-pages", action="store_true", help="Retrieve subsequent pages up to --max-pages.")
    parser.add_argument("--max-pages", type=int, help="Maximum requests, including page 1. Use only an approved limit in live mode.")
    args = parser.parse_args(argv)
    if args.live != args.confirm_authorized:
        parser.error("A live request requires both --live and --confirm-authorized.")
    if args.all_pages and (args.max_pages is None or args.max_pages < 1):
        parser.error("--all-pages requires a positive --max-pages limit.")
    if not args.all_pages and args.max_pages is not None:
        parser.error("--max-pages requires --all-pages.")

    print("Mode: live" if args.live else "Mode: mock")
    if args.live:
        try:
            settings = live_settings()
        except ConnectionTestError as error:
            parser.exit(1, f"Error: {error}\n")

        def fetch_page(payload):
            return fetch_live(payload, settings=settings)
    else:
        print("Response status: 200 (mock)")
        fetch_page = mock_response

    payload = build_payload(args.date, page_size=args.page_size)
    result = retrieve_trips(fetch_page, payload, max_pages=args.max_pages or 1)
    if result.first_response is not None:
        show_response(result.first_response, inspect_schema=args.schema)
    show_retrieval(result)
    # Page 1 is an intentional preview by default. An explicitly requested
    # all-pages run succeeds only if it retrieved the complete record set.
    return 0 if result.complete or (result.limit_reached and not args.all_pages) else 1


if __name__ == "__main__":
    raise SystemExit(main())
