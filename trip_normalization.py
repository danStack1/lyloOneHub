"""Map portal trip fields to the Hub without interpreting source values."""

FIELD_MAP = {
    "trip_id": ("id",),
    "order_id": ("order_id",),
    "project_id": ("project_id",),
    "project_name": ("project_name",),
    "customer_name": ("customer_details", "name"),
    "category": ("category",),
    "pickup_time": ("pickup_time",),
    "first_location": ("first_location",),
    "dropoff_location": ("dropoff_location",),
    "vehicle_type": ("car_service_tier",),
    "driver_name": ("driver_details", "driver_name"),
    "driver_payout": ("driver_payout",),
    "trip_price": ("total_price",),
    "operational_remarks": ("ops_remarks",),
    "trip_status": ("trip_status",),
}
CHECK_FOR_BLANK = {"driver_name", "driver_payout", "trip_price"}


def trip_identity(record):
    """Validate the ID without trimming or otherwise changing it."""
    value = record.get("id") if isinstance(record, dict) else None
    return value if isinstance(value, str) and value.strip() else None


def normalize_trip(record):
    """Return a normalized record (or None) and warnings that contain no values."""
    if trip_identity(record) is None:
        return None, ["Trip ID is missing or invalid."]

    result = {}
    warnings = []
    for target, path in FIELD_MAP.items():
        value = record
        for key in path:
            if isinstance(value, dict):
                value = value.get(key)
            elif value is not None:
                warnings.append(f"{target}: expected a nested object.")
                value = None
                break

        if value is not None and not isinstance(value, str):
            warnings.append(f"{target}: expected a string.")
            value = None
        elif target in CHECK_FOR_BLANK and (value is None or not value.strip()):
            warnings.append(f"{target}: missing or blank.")
        result[target] = value

    return result, warnings
