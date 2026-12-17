"""Vehicle tracking tests using mock trips and fictional upstream responses."""

import os
from contextlib import redirect_stderr
from dataclasses import replace
from datetime import date, datetime, timezone
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

import requests

import cartrack
from SCHOOL.backend import create_app
from SCHOOL.backend.__main__ import main
from SCHOOL.backend.live_trips import LiveTripScope


DATE = "2026-12-10"
TRIPS = f"/api/school/trips?date={DATE}"
TRACK = "/api/school/vehicle-location"


class VehicleTrackingTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.config = {"TESTING": True, "REMARKS_DIR": directory.name}
        self.mock = create_app(self.config, tracking_options={"legacy_mock": True}).test_client()

    def track(self, client, trip_id, **extra):
        return client.post(TRACK, json={"date": DATE, "trip_id": trip_id, **extra})

    def live(self, *, checks=None, rate=None, plate_restriction=True):
        scope = LiveTripScope(date(2026, 12, 10), 100, 1, True)
        schedule = {
            "mode": "live", "date": DATE, "retrieval": {"complete": True},
            "records": [
                {"trip_id": "trip-1", "driver_plate_number": "DEMO-LIVE"},
                {"trip_id": "trip-2", "driver_plate_number": "DEMO-OTHER"},
            ],
        }
        file = Path(self.config["REMARKS_DIR"]) / "fictional.env"
        file.write_text(
            "CARTRACK_BASE_URL=https://fleetapi-sg.cartrack.com/rest\n"
            "CARTRACK_API_USERNAME=fictional-user\nCARTRACK_API_PASSWORD=fictional-secret\n"
            "SCHOOL_PORTAL_BEARER_TOKEN=unrelated-test-setting\n", encoding="utf-8",
        )
        environment = {"CARTRACK_APPROVED_REGISTRATION": "DEMO-LIVE"} if plate_restriction else {}
        with patch("SCHOOL.backend.make_live_reader", return_value=lambda day: (schedule, 200)), \
                patch("SCHOOL.backend.vehicle_tracking.CARTRACK_ENV_FILE", file), \
                patch.dict(os.environ, environment, clear=True):
            app = create_app(self.config, live_scope=scope, cartrack_max_checks=checks, cartrack_checks_per_minute=rate)
        return app.test_client()

    def test_tile_csp_is_enabled_only_for_explicit_street_maps(self):
        with self.mock.get("/SCHOOL/") as page:
            self.assertIn("img-src 'self';", page.get_data(as_text=True))
            self.assertNotIn("https://www.onemap.gov.sg/maps/tiles/", page.get_data(as_text=True))
        preview = create_app(self.config, tracking_options={"preview_tiles": True}).test_client()
        for path in ("/SCHOOL/", "/SCHOOL/index.html"):
            with preview.get(path) as page:
                self.assertIn("img-src 'self' data: https://www.onemap.gov.sg/maps/tiles/;", page.get_data(as_text=True))
                self.assertIn("connect-src 'self';", page.get_data(as_text=True))
                self.assertEqual(page.headers["Cache-Control"], "no-store")

    def test_bearing_uses_only_documented_values(self):
        for bearing, expected in [(0, 0), (90, 90), (360, 360), (361, None), (None, None), (True, None)]:
            doc = {"data": [{"registration": "DEMO-PLATE", "bearing": bearing}]}
            position = cartrack.normalize_location(doc, "DEMO-PLATE").location
            self.assertEqual(position.bearing, expected)

    def test_mock_tracks_three_gps_states_without_live_requests(self):
        self.assertEqual(self.track(self.mock, "DEMO-003").status_code, 403)
        with patch("SCHOOL.backend.vehicle_tracking.retrieve_fleet_vehicle") as live:
            schedule = self.mock.get(TRIPS).get_json()
            self.assertEqual(schedule["vehicle_tracking"]["mode"], "mock")
            self.assertEqual(set(schedule["vehicle_tracking"]["eligible_trip_ids"]), {"DEMO-003", "DEMO-004", "DEMO-006"})
            for trip_id, freshness, has_gps in [
                ("DEMO-003", "recent", True), ("DEMO-004", "unavailable", False), ("DEMO-006", "stale", True),
            ]:
                with self.subTest(trip_id=trip_id):
                    response = self.track(self.mock, trip_id)
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.headers["Cache-Control"], "no-store")
                    payload = response.get_json()
                    self.assertTrue(payload["vehicle_found"])
                    self.assertEqual(payload["freshness"], freshness)
                    self.assertEqual(payload["coordinates"] is not None, has_gps)
                    self.assertEqual(set(payload), {
                        "mode", "vehicle_found", "coordinates", "freshness", "gps_updated", "speed_kmh", "ignition",
                        "registration", "route_fix", "idling", "bearing", "phase",
                    })
            live.assert_not_called()

    def test_rejects_unverified_trip_client_plate_and_cross_origin(self):
        self.mock.get(TRIPS)
        self.assertEqual(self.track(self.mock, "invented").status_code, 403)
        self.assertEqual(self.track(self.mock, "DEMO-003", plate="DEMO-PLATE").status_code, 400)
        self.assertEqual(self.track(self.mock, "DEMO-003", date="2026-12-11").status_code, 403)
        self.assertEqual(self.track(self.mock, "DEMO-003", date="2026-02-30").status_code, 400)
        response = self.mock.post(TRACK, json={"date": DATE, "trip_id": "DEMO-003"},
                                  headers={"Origin": "https://example.invalid"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.mock.get(TRACK).status_code, 405)

    def test_incomplete_retrieval_does_not_enable_tracking(self):
        client = create_app({**self.config, "DAILY_TRIPS_PAGE_SIZE": 20, "DAILY_TRIPS_MAX_PAGES": 1}).test_client()
        result = client.get(TRIPS).get_json()
        self.assertFalse(result["retrieval"]["complete"])
        self.assertEqual(result["vehicle_tracking"]["eligible_trip_ids"], [])
        self.assertEqual(self.track(client, "DEMO-003").status_code, 403)

    def test_live_cartrack_is_disabled_without_separate_startup_approval(self):
        client = self.live()
        with patch("SCHOOL.backend.vehicle_tracking.retrieve_fleet_vehicle") as live:
            result = client.get(TRIPS).get_json()
            self.assertEqual(result["vehicle_tracking"]["mode"], "disabled")
            self.assertEqual(result["vehicle_tracking"]["eligible_trip_ids"], [])
            self.assertEqual(self.track(client, "trip-1").status_code, 403)
            live.assert_not_called()
        with patch("SCHOOL.backend.__main__.create_app") as factory, redirect_stderr(StringIO()):
            with self.assertRaises(SystemExit):
                main(["--live-cartrack", "--confirm-cartrack-authorized", "--cartrack-max-checks", "1"])
        factory.assert_not_called()

    def test_live_only_uses_the_verified_assigned_plate_and_approved_budget(self):
        client = self.live(checks=1)
        fake = cartrack.retrieve_mock(now=datetime.now(timezone.utc))
        fake = replace(fake, location=replace(fake.location, registration="DEMO-LIVE"))
        with patch("SCHOOL.backend.vehicle_tracking.retrieve_fleet_vehicle", return_value=fake) as live:
            self.assertEqual(self.track(client, "trip-1").status_code, 403)
            self.assertEqual(client.get(TRIPS).get_json()["vehicle_tracking"]["eligible_trip_ids"], ["trip-1"])
            self.assertEqual(self.track(client, "trip-2").status_code, 403)
            self.assertEqual(self.track(client, "trip-1", date="2026-12-11").status_code, 403)
            result = self.track(client, "trip-1")
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.get_json()["mode"], "live")
            live.assert_called_once()
            self.assertEqual(live.call_args.args, ("DEMO-LIVE",))
            self.assertEqual(self.track(client, "trip-1").status_code, 429)
            self.assertEqual(live.call_count, 1)

    def test_dotenv_config_tracks_the_assigned_plate_without_manual_plate_entry(self):
        client = self.live(checks=2, plate_restriction=False)
        lookup = Mock(status_code=200, **{"json.return_value": {
            "data": [{"registration": "demo-other", "vehicle_id": 17}],
        }})
        snapshot = Mock(status_code=200, **{"json.return_value": {
            "data": [{"registration": "DEMO-OTHER", "vehicle_id": 17,
                      "location": {"latitude": 1.3, "longitude": 103.8}}],
        }})
        with patch.object(requests.Session, "get", autospec=True, side_effect=[lookup, snapshot]) as get:
            schedule = client.get(TRIPS).get_json()
            self.assertEqual(set(schedule["vehicle_tracking"]["eligible_trip_ids"]), {"trip-1", "trip-2"})
            get.assert_not_called()
            response = self.track(client, "trip-2")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["coordinates"], {"latitude": 1.3, "longitude": 103.8})
        self.assertNotIn("fictional-secret", response.get_data(as_text=True))
        first, second = get.call_args_list
        self.assertEqual(first.kwargs["params"]["filter[registrations]"], "DEMO-OTHER")
        self.assertEqual(second.kwargs["params"]["filter[vehicle_id]"], 17)
        self.assertEqual(first.args[0].auth.username, "fictional-user")
        self.assertEqual(first.args[0].auth.password, "fictional-secret")

    def test_live_tracking_recovers_after_rolling_window(self):
        client = self.live(rate=2)
        client.get(TRIPS)
        fake = cartrack.retrieve_mock()
        with patch("SCHOOL.backend.vehicle_tracking.retrieve_fleet_vehicle", return_value=fake) as live, \
                patch("SCHOOL.backend.vehicle_tracking.monotonic", side_effect=[100, 101, 102, 160, 161]):
            self.assertEqual(self.track(client, "trip-1").status_code, 200)
            self.assertEqual(self.track(client, "trip-1").status_code, 200)
            blocked = self.track(client, "trip-1")
            self.assertEqual(blocked.status_code, 429)
            self.assertEqual(blocked.headers["Retry-After"], "58")
            self.assertEqual(live.call_count, 2)
            self.assertEqual(self.track(client, "trip-1").status_code, 200)
            self.assertEqual(self.track(client, "trip-1").status_code, 200)
            self.assertEqual(live.call_count, 4)

    def test_cartrack_retry_after_blocks_calls_until_cooldown_expires(self):
        client = self.live(rate=30)
        client.get(TRIPS)
        responses = [cartrack.CartrackError("Rate limit", http_status=429, retry_after=15), cartrack.retrieve_mock()]
        with patch("SCHOOL.backend.vehicle_tracking.retrieve_fleet_vehicle", side_effect=responses) as live, \
                patch("SCHOOL.backend.vehicle_tracking.monotonic", side_effect=[100, 101, 105, 116]):
            throttled = self.track(client, "trip-1")
            self.assertEqual(throttled.status_code, 429)
            self.assertEqual(throttled.headers["Retry-After"], "15")
            blocked = self.track(client, "trip-1")
            self.assertEqual(blocked.status_code, 429)
            self.assertEqual(blocked.headers["Retry-After"], "11")
            self.assertEqual(live.call_count, 1)
            self.assertEqual(self.track(client, "trip-1").status_code, 200)
            self.assertEqual(live.call_count, 2)

    def test_live_error_has_no_mock_fallback_and_consumes_attempt_budget(self):
        client = self.live(checks=1)
        client.get(TRIPS)
        with patch("SCHOOL.backend.vehicle_tracking.retrieve_fleet_vehicle",
                   side_effect=cartrack.CartrackError("The Cartrack request timed out.")), \
                patch("SCHOOL.backend.vehicle_tracking.retrieve_mock") as mock:
            response = self.track(client, "trip-1")
            self.assertEqual(response.status_code, 502)
            self.assertNotIn("coordinates", response.get_json())
            self.assertEqual(self.track(client, "trip-1").status_code, 429)
            mock.assert_not_called()

    def test_retrieval_failure_invalidates_previous_assignment(self):
        app = self.mock.application
        self.mock.get(TRIPS)
        with patch("SCHOOL.backend.trips_api.build_daily_schedule", side_effect=ValueError):
            self.assertEqual(self.mock.get(TRIPS).status_code, 500)
        self.assertEqual(self.track(self.mock, "DEMO-003").status_code, 403)
        with self.mock.get("/SCHOOL/singapore-map.json") as response:
            self.assertEqual(response.status_code, 200)
        self.assertEqual(app.test_client().get("/SCHOOL/backend/vehicle_tracking.py").status_code, 404)
