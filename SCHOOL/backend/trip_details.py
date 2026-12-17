"""Shared transport and validation for the authorised School Trip Details API."""

import os
import re
from urllib.parse import quote, urlsplit

import requests
from dotenv import dotenv_values

from .portal_api import ENV_FILE, live_settings

DETAILS_PATH = "/api/concierge/admin/ridehailing/trips/{trip_id}"
ENV_KEY = "SCHOOL_PORTAL_TRIP_DETAILS_URL_TEMPLATE"
MAX_PAX = 2**53 - 1


class PaxError(Exception):
    """A safe diagnostic without upstream values, credentials, or identifiers."""

    def __init__(self, message, *, status=502, retry_after=None, pause_queue=False):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after
        self.pause_queue = pause_queue or status == 429


def valid_details_id(trip_id):
    return isinstance(trip_id, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,256}", trip_id) is not None


def validate_details(document, expected_id):
    code = document.get("code") if isinstance(document, dict) else None
    data = document.get("data") if isinstance(document, dict) else None
    if type(code) is not int or code != 0 or not isinstance(data, dict):
        raise PaxError("The portal did not return valid trip details.")
    # Some response shapes do not echo an ID. Always reject a conflicting echo.
    for key in ("id", "trip_id"):
        if key in data and data[key] is not None and data[key] != expected_id:
            raise PaxError("The portal returned details for a different trip.")
    route = data.get("trip_route_detail")
    if route is None:
        return None
    if not isinstance(route, dict):
        raise PaxError("The portal returned invalid trip route details.")
    return data, route


def extract_pax(document, expected_id):
    details = validate_details(document, expected_id)
    if details is None:
        return None
    _, route = details
    entries = route.get("additional_info")
    if entries is None:
        return None
    if not isinstance(entries, list) or any(not isinstance(entry, dict) for entry in entries):
        raise PaxError("The portal returned invalid passenger information.")

    counts = set()
    for entry in entries:
        if entry.get("name") != "Passengers":
            continue
        value = entry.get("value")
        if isinstance(value, str):
            value = value.strip()
            if not value:
                continue
            if re.fullmatch(r"[0-9]{1,16}", value):
                value = int(value)
        if value is None:
            continue
        if type(value) is not int or not 0 <= value <= MAX_PAX:
            raise PaxError("The portal supplied an invalid passenger count.")
        counts.add(value)
    if len(counts) > 1:
        raise PaxError("The portal supplied conflicting passenger counts.")
    return next(iter(counts), None)


def details_template(list_url, configured):
    """Keep the School Portal bearer token on its existing HTTPS origin."""
    try:
        listing = urlsplit(list_url)
        template = configured or f"{listing.scheme}://{listing.netloc}{DETAILS_PATH}"
        endpoint = urlsplit(template)
        valid = (
            listing.scheme == endpoint.scheme == "https" and listing.hostname == endpoint.hostname
            and (listing.port or 443) == (endpoint.port or 443)
            and endpoint.username is None and endpoint.password is None
            and not endpoint.query and not endpoint.fragment
            and re.fullmatch(r"(?:/[A-Za-z0-9_-]+)+/\{trip_id\}", endpoint.path)
            and not any(char.isspace() for char in template)
        )
    except ValueError:
        valid = False
    if not valid:
        raise PaxError("Configure a Trip Details HTTPS template on the School Portal origin ending in /{trip_id}.")
    return template


def fetch_trip_details(trip_id, *, template, bearer_token):
    if not valid_details_id(trip_id):
        raise PaxError("The trip does not have a usable identifier.", status=400)
    try:
        with requests.Session() as session:
            session.trust_env = False
            response = session.get(
                template.replace("{trip_id}", quote(trip_id, safe="")),
                headers={"Authorization": f"Bearer {bearer_token}", "Accept": "application/json"},
                timeout=(5, 15), allow_redirects=False,
            )
    except requests.Timeout:
        raise PaxError("The Trip Details request timed out.") from None
    except requests.RequestException:
        raise PaxError("Could not connect securely to the Trip Details API.") from None

    if response.status_code in (401, 403):
        raise PaxError("The portal rejected Trip Details access. Check endpoint permissions.", pause_queue=True)
    if response.status_code == 429:
        wait = response.headers.get("Retry-After")
        seconds = int(wait) if isinstance(wait, str) and re.fullmatch(r"[0-9]{1,8}", wait) else 60
        raise PaxError("The portal limited Trip Details requests. Wait before trying again.", status=429, retry_after=seconds)
    if response.status_code != 200:
        raise PaxError("The portal did not return trip details for this request.")
    try:
        return response.json()
    except (ValueError, RecursionError):
        raise PaxError("The portal returned invalid Trip Details JSON.") from None


def fetch_passenger_count(trip_id, *, template, bearer_token):
    return extract_pax(fetch_trip_details(trip_id, template=template, bearer_token=bearer_token), trip_id)


def make_details_reader(*, raw=False):
    endpoint, token = live_settings()
    try:
        values = dotenv_values(ENV_FILE, interpolate=False)
    except (OSError, UnicodeError):
        raise PaxError("Could not read the local Trip Details configuration.") from None
    template = details_template(endpoint, os.environ.get(ENV_KEY, values.get(ENV_KEY) or "").strip())

    def read(trip_id):
        fetch = fetch_trip_details if raw else fetch_passenger_count
        return fetch(trip_id, template=template, bearer_token=token)

    return read


def mock_passenger_entries(trip_id):
    entries = {
        "DEMO-004": [{"name": "Equipment", "value": "Bag"}, {"name": "Passengers", "value": "4"}],
        "DEMO-005": [{"name": "Passengers", "value": "10"}],
        "DEMO-006": [{"name": "Passengers", "value": ""}],
    }
    if trip_id == "DEMO-007":
        raise PaxError("The fictional Trip Details request failed.")
    return entries.get(trip_id, [])


def read_mock_details(trip_id):
    return extract_pax({"code": 0, "data": {"trip_route_detail": {"additional_info": mock_passenger_entries(trip_id)}}}, trip_id)
