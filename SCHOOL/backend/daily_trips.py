"""Adapt the existing fictional provider to the reusable trip pipeline."""

from collections import Counter

from trip_normalization import normalize_trip
from trip_pagination import TripRetrievalError, retrieve_trips

from .trip_provider import TripProviderUnavailable, TripQuery


def portal_shaped_mock(record):
    # Only the fictional provider uses these fields. Supply the same field names
    # as the confirmed portal contract before applying the shared normaliser.
    mock = record["mock_details"]
    return {
        **{key: value for key, value in record.items() if key != "mock_details"},
        "pickup_time": mock.get("scheduled_pickup_time"),
        "trip_status": mock.get("trip_status"),
        "driver_details": {"driver_name": mock.get("driver_name")},
        "first_location": mock.get("pickup_location"),
        "dropoff_location": mock.get("dropoff_location"),
        "mock_pax": mock.get("pax"),
        "ops_remarks": record.get("ops_remarks") or "\n".join(mock.get("operational_warnings", [])),
    }


def build_daily_schedule(provider, service_date, *, page_size, max_pages):
    def fetch_page(payload):
        number, size = payload["pageNumber"], payload["pageSize"]
        try:
            page = provider.list_trips(TripQuery(service_date, service_date, number, size))
        except TripProviderUnavailable:
            raise TripRetrievalError("The mock provider could not retrieve this page.") from None

        if not isinstance(page.records, list):
            raise TripRetrievalError("The mock provider returned an invalid page.")
        try:
            records = [portal_shaped_mock(record) for record in page.records]
        except (TypeError, KeyError, AttributeError):
            raise TripRetrievalError("The mock provider returned an invalid trip.") from None

        return {"code": 0, "data": {
            "lists": records, "pageNumber": number, "pageSize": size,
            "total": page.total,
            "pageCount": (page.total + size - 1) // size if type(page.total) is int and page.total >= 0 else None,
        }}

    return report_daily_schedule(fetch_page, {"pageSize": page_size}, service_date, mode="mock", max_pages=max_pages)


def staff_warning(warning):
    prefix, _, message = warning.partition(": ")
    # The paginator emits fixed diagnostics. Keep its implementation labels out of the UI.
    phrases = {
        "reported pageCount": "The page count disagrees with the provider’s total.",
        "duplicate trip IDs": "Duplicate trip entries were counted once.",
        "conflicting records": "Two entries for the same trip disagree. The result needs review.",
        "repeated page": "The provider repeated a page. Retrieval stopped.",
        "missing or inconsistent pagination": "The provider returned inconsistent page information.",
        "total or page size changed": "The total or page size changed during retrieval.",
        "unexpected empty page": "The provider returned an empty page before all trips were retrieved.",
        "fewer records": "The page contained fewer trips than expected.",
        "records with missing or invalid": "Some trips could not be identified.",
        "response contains more": "The page contained more trips than expected.",
        "Authentication failed": "The portal did not accept the approved credentials.",
        "Access forbidden": "The portal denied access to this trip request.",
        "The portal request timed out": "The portal took too long to respond.",
        "Could not connect securely": "The app could not connect securely to the portal.",
    }
    if not message:
        return "The number of unique trips differs from the reported total."
    detail = next((label for start, label in phrases.items() if message.startswith(start)),
                  "The app could not finish reading this page of trips.")
    return f"{prefix}. {detail}"


def display_vehicle_type(record, vehicle_type):
    if vehicle_type and vehicle_type.strip():
        return vehicle_type
    driver = record.get("driver_details")
    car_type = driver.get("car_type") if isinstance(driver, dict) else None
    return car_type if isinstance(car_type, str) and car_type.strip() else None


def route_details(record, trip):
    """Display supplied route stops in source order plus any missing endpoints."""
    progress = record.get("trip_progress")
    stops = progress.get("progress_status") if isinstance(progress, dict) else None
    lines = []
    listed_endpoints = set()
    for stop in stops if isinstance(stops, list) else []:
        if not isinstance(stop, dict):
            continue
        address, action = stop.get("address"), stop.get("passenger_action")
        if not isinstance(address, str) or not address.strip():
            continue
        label = action.strip() if isinstance(action, str) and action.strip() else "Stop"
        action_key = label.casefold().replace(" ", "").replace("-", "")
        label = {"pickup": "Pickup", "dropoff": "Drop-off"}.get(action_key, label)
        lines.append(f"{label}: {address}")
        listed_endpoints.add((label, address.strip()))

    pickup, dropoff = trip["first_location"], trip["dropoff_location"]
    if pickup and pickup.strip() and ("Pickup", pickup.strip()) not in listed_endpoints:
        lines.insert(0, f"Pickup: {pickup}")
    if dropoff and dropoff.strip() and ("Drop-off", dropoff.strip()) not in listed_endpoints:
        lines.append(f"Drop-off: {dropoff}")
    if trip["vehicle_type"] and trip["vehicle_type"].strip():
        lines.append(f"Vehicle: {trip['vehicle_type']}")
    return "\n".join(lines) or None


def report_daily_schedule(fetch_page, payload, service_date, *, mode, max_pages):
    result = retrieve_trips(fetch_page, payload, max_pages=max_pages)
    normalized = []
    field_warnings = Counter()
    for record in result.records:
        trip, warnings = normalize_trip(record)
        field_warnings.update(warnings)
        if trip is not None:
            trip["vehicle_type"] = display_vehicle_type(record, trip["vehicle_type"])
            trip["route_details"] = route_details(record, trip)
            # No portal passenger-count field has been confirmed.
            mock_pax = record.get("mock_pax") if mode == "mock" else None
            trip["pax"] = str(mock_pax) if type(mock_pax) is int and mock_pax >= 0 else None
            normalized.append(trip)

    complete = result.complete and len(normalized) == result.reported_total
    warnings = [staff_warning(warning) for warning in result.warnings]
    if result.limit_reached:
        warnings.append("The request limit was reached before all trips were retrieved.")
    if result.duplicate_ids:
        warnings.append(f"Duplicate entries found: {result.duplicate_ids}.")
    if result.conflicting_duplicates:
        warnings.append(f"Conflicting duplicate entries found: {result.conflicting_duplicates}.")

    for message, count in sorted(field_warnings.items()):
        field, _, reason = message.partition(": ")
        label = {"driver_name": "Driver name", "trip_price": "Trip price", "driver_payout": "Driver payout"}.get(
            field, field.replace("_", " ").capitalize(),
        )
        detail = "missing or blank" if reason == "missing or blank." else "could not be read in the expected format"
        warnings.append(f"{label} {detail} on {count} {'trip' if count == 1 else 'trips'}.")

    response = {
        "mode": mode,
        "date": service_date.isoformat(),
        "records": normalized,
        "retrieval": {
            "expected_records": result.reported_total,
            "retrieved_records": result.records_retrieved,
            "unique_records": len(result.records),
            "complete": complete,
            "page_size": payload["pageSize"],
            "pages_attempted": result.pages_attempted,
            "pages_processed": result.pages_validated,
            "warnings": warnings,
        },
    }
    return response, result.upstream_status
