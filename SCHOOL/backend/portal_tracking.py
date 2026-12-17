"""Select the portal fields needed by the map without retaining its raw response."""

import re
from math import isfinite
from time import monotonic

from .routing import RoutingUnavailable, coordinate
from .trip_details import PaxError, extract_pax, mock_passenger_entries, validate_details

ACTIONS = {"pickup": "pickup", "dropoff": "dropoff", "additionalstop": "stop"}
MAX_ROUTE_STOPS = 8


def point(value):
    if isinstance(value, dict):
        try:
            location = coordinate(value.get("latitude"), value.get("longitude"))
            # A zero pair is a missing fix for Singapore trips.
            return None if location == (0, 0) else location
        except RoutingUnavailable:
            pass
    return None


def display_value(value):
    if type(value) in (float, int):
        return value if -1e15 <= value <= 1e15 and isfinite(value) else None
    if isinstance(value, str) and value.strip() and len(value) <= 80:
        return value.strip()
    return None


def location_text(value):
    return value.strip() if isinstance(value, str) and 0 < len(value.strip()) <= 512 else None


def ordered_stops(nodes, passenger_names=()):
    """A stop has a role only when passenger_action supplies a recognised label."""
    if not isinstance(nodes, list):
        return []
    stops = []
    for node in nodes:
        if not isinstance(node, dict):
            continue
        action = node.get("passenger_action")
        role = ACTIONS.get("".join(char for char in action.lower() if char.isalpha())) if isinstance(action, str) else None
        sequence = node.get("current_sequence")
        if isinstance(sequence, str) and sequence.isascii() and sequence.isdecimal() and len(sequence) <= 8:
            sequence = int(sequence)
        sequence = sequence if type(sequence) is int and 0 <= sequence <= 100000000 else None
        private_names = (*passenger_names, node.get("passenger_name"), node.get("customer_name"))
        private = {" ".join(name.casefold().split()) for name in private_names if location_text(name)}
        address = location_text(node.get("address"))
        name = location_text(node.get("name"))
        if name and any(re.search(r"(?<!\w)" + re.escape(value) + r"(?!\w)", " ".join(name.casefold().split()))
                        for value in private):
            name = None
        if address and " ".join(address.casefold().split()) in private:
            address = None
        stops.append({
            "role": role, "sequence": sequence, "point": point(node) or point(node.get("location")),
            "address": address, "name": name, "scheduled": display_value(node.get("schedule_time_format")),
        })
    order = [stop["sequence"] for stop in stops]
    if None not in order and len(set(order)) == len(order):
        stops.sort(key=lambda stop: stop["sequence"])
    return stops


def portal_snapshot(document, trip_id, *, customer_name=None):
    details = validate_details(document, trip_id)
    data, route = details if details is not None else (document["data"], {})
    flag = data.get("is_picked_up")
    customer = data.get("customer_details")
    portal_customer_name = customer.get("name") if isinstance(customer, dict) else None
    try:
        pax = extract_pax(document, trip_id)
    except PaxError:
        pax = None
    return {
        "point": point(route.get("driver_location")),
        "stops": ordered_stops(route.get("trip_node_details"), (customer_name, portal_customer_name)),
        "pax": pax,
        "pickup_time": display_value(route.get("pickup_time")),
        "dropoff_time": display_value(route.get("dropoff_time")),
        "distance": display_value(route.get("distance")),
        "estimated_duration": display_value(route.get("eta_trip_duration")),
        "picked_up": "yes" if flag is True else "no" if flag is False else None,
        "status": data.get("trip_status") if isinstance(data.get("trip_status"), str) else None,
    }


def mock_tracking_details(trip_id):
    # Fictional positions move between refreshes, without storing location history.
    offset = int(monotonic() // 5) % 8 * 0.0001
    return {"code": 0, "data": {"is_picked_up": False, "trip_route_detail": {
        "driver_location": {"latitude": str(1.30 + offset), "longitude": "103.78"},
        "trip_node_details": [
            {"current_sequence": 3, "passenger_action": "Drop Off", "latitude": 1.325, "longitude": 103.808,
             "name": "Fictional Cedarbridge Academy", "address": "Cedarbridge Academy Gate A", "schedule_time_format": "07:30"},
            {"current_sequence": 1, "passenger_action": "Pick Up", "latitude": 1.292, "longitude": 103.776,
             "name": "Fictional Juniper Court", "address": "Juniper Court", "schedule_time_format": "07:00"},
            {"current_sequence": 2, "passenger_action": "Pick Up", "latitude": 1.315, "longitude": 103.791,
             "address": "Fictional Oak Road community entrance", "schedule_time_format": "07:15"},
        ],
        "pickup_time": "07:00", "dropoff_time": "07:30",
        "additional_info": mock_passenger_entries(trip_id),
    }}}
