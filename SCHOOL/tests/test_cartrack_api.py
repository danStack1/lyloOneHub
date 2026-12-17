"""Test Cartrack with fictional fixtures and mocked HTTP calls only."""

import base64
import io
import os
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from unittest import TestCase
from unittest.mock import Mock, patch

import requests

from backend import cartrack
from backend import cartrack_cli as test_cartrack


APPROVED = {
    "CARTRACK_BASE_URL": "https://fleetapi-sg.cartrack.com/rest",
    "CARTRACK_APPROVED_REGISTRATION": "DEMO001",
    "CARTRACK_API_USERNAME": "fictional-login",
    "CARTRACK_API_PASSWORD": "fictional-secret",
}
NOW = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)


class CartrackTests(TestCase):
    def fake_response(self, *, status=200, data=None):
        response = Mock(status_code=status)
        response.json.return_value = {"data": data if data is not None else [{
            "registration": "demo001", "vehicle_id": 12345, "ignition": False, "speed": 0, "idling": None,
            "location": {"longitude": 103.75, "latitude": 1.25, "updated": "2026-12-14 19:55:00+08:00"},
        }]}
        return response

    def plate_reply(self, data=None, meta=None):
        response = self.fake_response(data=data if data is not None else [
            {"registration": "demo001", "vehicle_id": 12345},
        ])
        if meta is not None:
            response.json.return_value["meta"] = meta
        return response

    def live(self, **options):
        with patch.dict(os.environ, APPROVED, clear=True):
            return cartrack.retrieve_live("demo001", confirm_authorized=True, max_requests=2, **options)

    def test_successful_mock_is_offline_and_normalized(self):
        with patch.object(requests.Session, "get") as get:
            result = cartrack.retrieve_mock(inspect_schema=True, now=NOW)
        get.assert_not_called()
        self.assertEqual(result.http_status, 200)
        position = result.location
        self.assertEqual(position.registration, "DEMO001")
        self.assertEqual((position.latitude, position.longitude, position.speed_kmh), (1.25, 103.75, 25))
        self.assertTrue(position.ignition)
        self.assertFalse(position.idling)
        self.assertEqual(position.freshness(now=NOW), "recent")
        self.assertIn("$.data[].location.latitude: number", result.schema)

    def test_unknown_and_missing_gps_are_distinct(self):
        self.assertIsNone(cartrack.retrieve_mock("DEMO404").location)
        result = cartrack.retrieve_mock("DEMO002", now=NOW)
        self.assertIsNotNone(result.location)
        self.assertFalse(result.location.has_coordinates)
        self.assertEqual(result.location.freshness(now=NOW), "unavailable")

    def test_stale_and_unverifiable_timestamps(self):
        location = cartrack.retrieve_mock("DEMO003", now=NOW).location
        self.assertEqual(location.freshness(now=NOW), "stale")
        for timestamp in (None, "2026-12-14 10:00:00", "not a timestamp", "2026-12-15 00:00:00+00:00"):
            with self.subTest(timestamp=timestamp):
                payload = self.fake_response().json.return_value
                payload["data"][0]["location"]["updated"] = timestamp
                location = cartrack.normalize_location(payload, "DEMO001").location
                self.assertEqual(location.freshness(now=NOW), "unknown")
                self.assertEqual(location.gps_updated, timestamp)

    def test_live_resolves_the_exact_plate_before_reading_gps(self):
        with patch.object(requests.Session, "get", autospec=True,
                          side_effect=[self.plate_reply(), self.fake_response()]) as get:
            result = self.live()
        self.assertEqual(get.call_count, 2)
        lookup, status = get.call_args_list
        self.assertEqual(lookup.args[1], APPROVED["CARTRACK_BASE_URL"] + "/vehicles")
        self.assertEqual(lookup.kwargs["params"], {"filter[registrations]": "DEMO001", "page": 1, "limit": 2})
        self.assertEqual(status.args[1], APPROVED["CARTRACK_BASE_URL"] + "/vehicles/status")
        self.assertEqual(status.kwargs["params"], {"filter[vehicle_id]": 12345})
        expected = base64.b64encode(b"fictional-login:fictional-secret").decode()
        for call in (lookup, status):
            session, url = call.args
            request = requests.Request("GET", url, auth=session.auth).prepare()
            self.assertEqual(request.headers["Authorization"], "Basic " + expected)
            self.assertFalse(session.trust_env)
            self.assertTrue(call.kwargs["verify"])
            self.assertFalse(call.kwargs["allow_redirects"])
            self.assertEqual(call.kwargs["timeout"], cartrack.REQUEST_TIMEOUT)
        self.assertTrue(result.vehicle_found)
        self.assertEqual(result.location.freshness(now=NOW), "recent")
        self.assertEqual(result.location.speed_kmh, 0)

    def test_unmatched_plate_skips_gps(self):
        for reply in (self.plate_reply([]), self.fake_response(status=404)):
            with patch.object(requests.Session, "get", return_value=reply) as get:
                result = self.live(inspect_schema=True)
            get.assert_called_once()
            self.assertFalse(result.vehicle_found)
            self.assertIsNone(result.location)

    def test_ambiguous_inexact_or_invalid_lookup_never_requests_gps(self):
        valid_row = {"registration": "demo001", "vehicle_id": 12345}
        for reply in (
            self.plate_reply([valid_row, {**valid_row, "vehicle_id": 67890}]),
            self.plate_reply([valid_row], {"total": 2, "last_page": 2}),
            self.plate_reply([valid_row], {"total": 0}),
            self.plate_reply([{**valid_row, "registration": "DEMO001X"}]),
            self.plate_reply([{**valid_row, "vehicle_id": "12345"}]),
        ):
            with patch.object(requests.Session, "get", return_value=reply) as get:
                with self.assertRaises(cartrack.CartrackError):
                    self.live()
            get.assert_called_once()

    def test_verified_vehicle_without_status_has_no_coordinates(self):
        for reply in (self.fake_response(data=[]), self.fake_response(status=404)):
            with patch.object(requests.Session, "get", side_effect=[self.plate_reply(), reply]) as get:
                result = self.live()
            self.assertEqual(get.call_count, 2)
            self.assertTrue(result.vehicle_found)
            self.assertIsNone(result.location)

    def test_unapproved_requests_never_reach_network(self):
        with patch.object(requests.Session, "get") as get, patch.dict(os.environ, APPROVED, clear=True):
            with self.assertRaisesRegex(cartrack.CartrackError, "explicit authorisation"):
                cartrack.retrieve_live("DEMO001")
            for budget in (None, 1, 3):
                with self.assertRaisesRegex(cartrack.CartrackError, "two-request budget"):
                    cartrack.retrieve_live("DEMO001", confirm_authorized=True, max_requests=budget)
            with self.assertRaisesRegex(cartrack.CartrackError, "Provide a vehicle registration"):
                cartrack.retrieve_live("", confirm_authorized=True, max_requests=2)
            with self.assertRaisesRegex(cartrack.CartrackError, "no matching approved"):
                cartrack.retrieve_live("DEMO999", confirm_authorized=True, max_requests=2)
            with self.assertRaises(cartrack.CartrackError):
                cartrack.retrieve_live("DEMO/../001", confirm_authorized=True, max_requests=2)
            with patch.dict(os.environ, {"CARTRACK_APPROVED_REGISTRATION": ""}):
                with self.assertRaisesRegex(cartrack.CartrackError, "no matching approved"):
                    cartrack.retrieve_live("DEMO001", confirm_authorized=True, max_requests=2)
            for endpoint in ("http://fleetapi-sg.cartrack.com/rest", "https://fleetapi-sg.cartrack.com.example/rest",
                             "https://user@fleetapi-sg.cartrack.com/rest", "https://fleetapi-sg.cartrack.com/rest?secret=x"):
                with self.subTest(endpoint=endpoint), patch.dict(os.environ, {"CARTRACK_BASE_URL": endpoint}):
                    with self.assertRaisesRegex(cartrack.CartrackError, "regional HTTPS base URL"):
                        cartrack.retrieve_live("DEMO001", confirm_authorized=True, max_requests=2)
        get.assert_not_called()

    def test_no_request_without_both_cli_flags(self):
        with patch.object(test_cartrack, "retrieve_live") as live, redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                test_cartrack.main(["--live", "--registration", "DEMO001", "--max-requests", "2"])
            with self.assertRaises(SystemExit):
                test_cartrack.main(["--live", "--confirm-authorized", "--registration", "DEMO001"])
        live.assert_not_called()

    def test_auth_rate_limit_and_unavailable_vehicle(self):
        for status in (401, 403, 429, 503, 302):
            response = self.fake_response(status=status)
            with self.subTest(status=status), patch.object(requests.Session, "get", return_value=response) as get:
                with self.assertRaises(cartrack.CartrackError) as error:
                    self.live()
                self.assertEqual(error.exception.http_status, status)
                get.assert_called_once()
                response.json.assert_not_called()
        limited = self.fake_response(status=429)
        limited.headers = {"Retry-After": "15"}
        with patch.object(requests.Session, "get", return_value=limited) as get:
            with self.assertRaisesRegex(cartrack.CartrackError, "15 seconds"):
                self.live()
            get.assert_called_once()
        with patch.object(requests.Session, "get", return_value=self.fake_response(status=404)):
            self.assertIsNone(self.live().location)

    def test_network_timeout_and_connection_error_are_sanitized(self):
        for error, text in ((requests.Timeout("fictional-secret"), "timed out"),
                            (requests.ConnectionError("fictional-secret"), "securely")):
            with self.subTest(error=type(error)), patch.object(requests.Session, "get", side_effect=error) as get:
                with self.assertRaisesRegex(cartrack.CartrackError, text) as failure:
                    self.live()
                self.assertNotIn("fictional-secret", str(failure.exception))
                get.assert_called_once()

    def test_invalid_json_and_invalid_response_shapes(self):
        response = self.fake_response()
        response.json.side_effect = ValueError("fictional-secret")
        with patch.object(requests.Session, "get", return_value=response):
            with self.assertRaisesRegex(cartrack.CartrackError, "invalid JSON"):
                self.live()
        for document in ([], {"data": {}}, {"data": ["invalid"]},
                         {"data": [{"registration": "DEMO001", "location": "invalid"}]},
                         {"data": [{"registration": "DEMO001", "location": {"latitude": True}}]},
                         {"data": [{"registration": "DEMO001", "location": {"longitude": float("nan")}}]}):
            with self.subTest(document=document):
                with self.assertRaises(cartrack.CartrackError):
                    cartrack.normalize_location(document, "DEMO001")

    def test_scope_mismatch_is_rejected_before_telemetry_is_used(self):
        data = self.fake_response().json.return_value["data"]
        for wrong_rows in ([{**data[0], "vehicle_id": 999}], [{**data[0], "registration": "DEMO999"}], data * 2):
            with self.subTest(count=len(wrong_rows)), patch.object(
                requests.Session, "get", side_effect=[self.plate_reply(), self.fake_response(data=wrong_rows)],
            ):
                with self.assertRaises(cartrack.CartrackError):
                    self.live(inspect_schema=True)

    def test_cli_schema_and_errors_do_not_display_private_values(self):
        response = self.fake_response()
        vehicle = response.json.return_value["data"][0]
        vehicle["driver"] = {"first_name": "Fictional Driver", "fictional-secret": ["private dynamic value"]}
        vehicle["location"]["position_description"] = "Fictional Address"
        args = ["--registration", "DEMO001", "--live", "--confirm-authorized", "--max-requests", "2", "--schema"]
        out = io.StringIO()
        with patch.dict(os.environ, APPROVED, clear=True), redirect_stdout(out):
            with patch.object(requests.Session, "get", side_effect=[self.plate_reply(), response]):
                self.assertEqual(test_cartrack.main(args), 0)
            with patch.object(requests.Session, "get", side_effect=requests.Timeout("fictional-secret")):
                self.assertEqual(test_cartrack.main(args), 1)
        output = out.getvalue()
        self.assertIn("HTTP response status: 200", output)
        self.assertIn("Matching vehicle found: yes", output)
        self.assertIn("GPS coordinates available: yes", output)
        self.assertIn("$.data[].driver.first_name: string", output)
        self.assertIn("$.data[].driver[unlisted field 1][]: string", output)
        for private in ("fictional-login", "fictional-secret", "DEMO001", "demo001", "12345", "1.25", "103.75",
                        "Fictional Driver", "Fictional Address", "private dynamic value"):
            self.assertNotIn(private, output)
