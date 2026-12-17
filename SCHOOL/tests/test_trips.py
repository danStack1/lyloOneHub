"""Run from the repository root with python -m unittest discover -s SCHOOL/tests -v."""

import unittest
from contextlib import redirect_stderr
from datetime import date
from io import StringIO
from unittest.mock import Mock, patch

import requests

from SCHOOL.backend import create_app
from SCHOOL.backend.__main__ import main
from SCHOOL.backend.live_trips import LiveTripScope
from SCHOOL.backend.trip_provider import TripProviderUnavailable


class TripApiTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"TESTING": True, "TRIP_PROVIDER": "mock"})
        self.client = self.app.test_client()
        self.payload = {
            "business_vertical": ["school"],
            "display_swat_trip": False,
            "end_date": "2026-12-10",
            "location_violation_only": False,
            "pageNumber": 1,
            "pageSize": 20,
            "start_date": "2026-12-10",
            "urgent_only": False,
        }

    def request_page(self, **overrides):
        return self.client.post("/api/school/trips", json={**self.payload, **overrides})

    def test_paging_keeps_creation_date_distinct_from_trip_date(self):
        first_response = self.request_page()
        self.assertEqual(first_response.status_code, 200)
        self.assertEqual(first_response.headers["Cache-Control"], "no-store")
        first = first_response.get_json()["data"]
        second = self.request_page(pageNumber=2).get_json()["data"]
        self.assertEqual((len(first["lists"]), len(second["lists"])), (20, 4))
        self.assertEqual(first["pagination"]["total"], 24)
        self.assertTrue(first["pagination"]["hasNextPage"])
        self.assertFalse(second["pagination"]["hasNextPage"])
        records = first["lists"] + second["lists"]
        self.assertEqual(len({trip["id"] for trip in records}), 24)
        self.assertEqual({trip["mock_details"]["trip_date"] for trip in records}, {"2026-12-10"})
        self.assertTrue(first["lists"][0]["created_at"].startswith("2026-12-08"))
        self.assertIsNone(records[-1]["mock_details"]["scheduled_pickup_time"])
        beyond = self.request_page(pageNumber=3).get_json()["data"]
        self.assertEqual(beyond["lists"], [])
        self.assertEqual(beyond["pagination"]["total"], 24)

    def test_date_range_is_inclusive_and_empty_ranges_return_no_records(self):
        data = self.request_page(start_date="2026-12-09", end_date="2026-12-11", pageSize=100).get_json()["data"]
        self.assertEqual(data["pagination"]["total"], 29)
        self.assertEqual(data["lists"][0]["mock_details"]["trip_date"], "2026-12-09")
        self.assertEqual(data["lists"][-1]["mock_details"]["trip_date"], "2026-12-11")
        empty = self.request_page(start_date="2026-12-12", end_date="2026-12-12").get_json()["data"]
        self.assertEqual(empty["lists"], [])
        self.assertEqual(empty["pagination"]["total"], 0)

    def test_invalid_queries_return_json_errors(self):
        for overrides in (
            {"start_date": "2026-02-31"}, {"end_date": "2026-12-09"},
            {"pageNumber": 0}, {"pageSize": True}, {"pageSize": 101},
            {"business_vertical": ["other"]}, {"urgent_only": True},
        ):
            with self.subTest(overrides=overrides):
                response = self.request_page(**overrides)
                self.assertEqual(response.status_code, 400)
                self.assertIn("error", response.get_json())
        malformed = self.client.post("/api/school/trips", data="{", content_type="application/json")
        self.assertEqual(malformed.status_code, 400)

    def test_provider_failure_returns_a_safe_retry_message(self):
        class UnavailableProvider:
            def list_trips(self, query):
                raise TripProviderUnavailable("internal provider details")

        client = create_app({"TESTING": True}, trip_provider=UnavailableProvider()).test_client()
        response = client.post("/api/school/trips", json=self.payload)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("internal provider details", response.get_json()["error"])

    def test_only_public_frontend_assets_are_served(self):
        for asset in ("", "daily-trips.js", "dashboard-ui.js", "schedule-import.js", "sample-schedule.csv"):
            with self.subTest(asset=asset), self.client.get(f"/SCHOOL/{asset}") as response:
                self.assertEqual(response.status_code, 200)
        for asset in (".env", "backend/__init__.py", "backend/fixtures/school_trips.json"):
            with self.subTest(asset=asset):
                self.assertEqual(self.client.get(f"/SCHOOL/{asset}").status_code, 404)


class DailyScheduleTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"TESTING": True})
        self.client = self.app.test_client()

    def get_trips(self, date="2026-12-10"):
        return self.client.get("/api/school/trips", query_string={"date": date})

    def test_health_reports_mock_mode(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"status": "ok", "mode": "mock"})

    def test_successful_mock_retrieval_uses_one_page_and_normalized_fields(self):
        response = self.get_trips()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        data = response.get_json()
        self.assertEqual(data["mode"], "mock")
        self.assertEqual(data["date"], "2026-12-10")
        report = data["retrieval"]
        self.assertTrue(report["complete"])
        self.assertEqual(report["page_size"], 100)
        self.assertEqual(report["pages_attempted"], 1)
        for count in ("expected_records", "retrieved_records", "unique_records"):
            self.assertEqual(report[count], 24)
        self.assertEqual(len(data["records"]), 24)
        self.assertEqual(data["records"][0]["pickup_time"], "07:00")
        self.assertEqual(data["records"][0]["pax"], 2)
        self.assertEqual(data["records"][0]["driver_plate_number"], "DEMO-PLATE")
        self.assertEqual(data["records"][0]["route_details"].splitlines(), [
            "Pickup: Juniper Court", "Drop-off: Cedarbridge Academy Gate A", "Vehicle: Minibus",
        ])
        self.assertIsNone(data["records"][1]["pax"])
        self.assertIn("customer_name", data["records"][0])
        self.assertNotIn("mock_details", data["records"][0])
        self.assertNotIn("customer_details", data["records"][0])
        self.assertTrue(any(not row["driver_name"] for row in data["records"]))

    def test_invalid_missing_and_repeated_date_parameters(self):
        for path in (
            "/api/school/trips", "/api/school/trips?date=2026-02-30",
            "/api/school/trips?date=20261210", "/api/school/trips?date=",
            "/api/school/trips?date=2026-12-10&date=2026-12-11",
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 400)
                self.assertIn("error", response.get_json())

    def test_mock_trips_are_available_in_january(self):
        result = self.get_trips("2027-01-04").get_json()
        self.assertTrue(result["retrieval"]["complete"])
        self.assertEqual(result["records"][0]["trip_id"], "DEMO-030")
        self.assertEqual(result["records"][0]["trip_status"], "Driver Assigned")

    def test_empty_date_is_complete(self):
        response = self.get_trips("2026-12-12")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["records"], [])
        report = response.get_json()["retrieval"]
        self.assertTrue(report["complete"])
        self.assertEqual(report["expected_records"], 0)

    def test_incomplete_date_returns_partial_results_with_metadata(self):
        client = create_app({
            "TESTING": True, "DAILY_TRIPS_PAGE_SIZE": 20, "DAILY_TRIPS_MAX_PAGES": 1,
        }).test_client()
        response = client.get("/api/school/trips?date=2026-12-10")
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(len(data["records"]), 20)
        self.assertFalse(data["retrieval"]["complete"])
        self.assertEqual(data["retrieval"]["expected_records"], 24)
        self.assertEqual(data["retrieval"]["unique_records"], 20)

    def test_failed_provider_returns_safe_error(self):
        provider = self.app.extensions["trip_provider"]
        with patch.object(provider, "list_trips", side_effect=TripProviderUnavailable("private provider details")):
            response = self.get_trips()
        self.assertEqual(response.status_code, 503)
        self.assertFalse(response.get_json()["retrieval"]["complete"])
        self.assertNotIn("private provider details", response.get_data(as_text=True))

        with patch.object(provider, "list_trips", side_effect=RuntimeError("private record value")):
            response = self.get_trips()
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("private record value", response.get_data(as_text=True))

    def test_sensitive_paths_are_unavailable(self):
        for path in (
            "/.env", "/.git/config", "/test_api.py", "/SCHOOL/.env",
            "/SCHOOL/backend/trips_api.py", "/SCHOOL/tests/test_trips.py",
            "/SCHOOL/../.env", "/SCHOOL/%2e%2e/.git/config",
            "/SCHOOL/backend/fixtures/school_trips.json", "/README.md",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 404)

    def test_web_app_ignores_live_environment_setting(self):
        with patch.dict("os.environ", {"SCHOOL_TRIP_PROVIDER": "live"}), patch("requests.Session", side_effect=AssertionError):
            client = create_app().test_client()
            response = client.get("/api/school/trips?date=2026-12-10&live=true")
        self.assertEqual(response.get_json()["mode"], "mock")
        with self.assertRaisesRegex(ValueError, "only the fictional mock"):
            create_app({"TRIP_PROVIDER": "live"})

    def test_entry_point_binds_to_loopback_and_disables_dotenv(self):
        with patch("flask.Flask.run") as run:
            main([])
        run.assert_called_once_with(host="127.0.0.1", port=5000, debug=False, use_reloader=False, load_dotenv=False)


class ControlledLiveTests(unittest.TestCase):
    endpoint = "https://example.invalid/trips"
    token = "fake-token-for-offline-tests"
    path = "/api/school/trips?date=2026-12-10"

    def live_client(self, max_pages=1):
        with patch("SCHOOL.backend.live_trips.live_settings", return_value=(self.endpoint, self.token)) as settings:
            client = create_app(
                {"TESTING": True},
                live_scope=LiveTripScope(date(2026, 12, 10), 100, max_pages, True),
            ).test_client()
        settings.assert_called_once_with()
        return client

    def fake_response(self, records, *, status=200, total=None, size=100):
        document = {"code": 0, "trace_id": "fictional-private-trace", "data": {
            "lists": records, "pageNumber": 1, "pageSize": size,
            "total": len(records) if total is None else total, "pageCount": 0,
        }}
        return Mock(status_code=status, **{"json.return_value": document})

    def test_startup_is_opt_in_and_validates_optional_scope(self):
        cases = (
            ["--confirm-authorized"],
            ["--live", "--start-date", "2026-12-10"],
            ["--live", "--confirm-authorized", "--date", "2026-12-10", "--page-size", "100", "--max-pages", "4"],
        )
        with patch("SCHOOL.backend.__main__.create_app", side_effect=AssertionError), redirect_stderr(StringIO()):
            for args in cases:
                with self.subTest(args=args), self.assertRaises(SystemExit):
                    main(args)
        with self.assertRaisesRegex(ValueError, "Explicit authorisation"):
            LiveTripScope(date(2026, 12, 10), 100, 1, False)
        with patch("SCHOOL.backend.__main__.create_app") as factory:
            main(["--live", "--confirm-authorized", "--date", "2026-12-10", "--page-size", "100", "--max-pages", "1"])
            self.assertEqual(factory.call_args.kwargs["live_scope"].approved_date.isoformat(), "2026-12-10")
            factory.return_value.run.assert_called_once_with(host="127.0.0.1", port=5000, debug=False,
                                                            use_reloader=False, load_dotenv=False)

    def test_live_startup_without_dates_loads_only_the_selected_day(self):
        with patch("SCHOOL.backend.__main__.create_app") as factory:
            main(["--live", "--live-cartrack"])
        scope = factory.call_args.kwargs["live_scope"]
        self.assertIsNone(scope.approved_date)
        self.assertEqual((scope.page_size, scope.max_pages), (100, 1))
        self.assertIsNone(factory.call_args.kwargs["cartrack_max_checks"])
        self.assertEqual(factory.call_args.kwargs["cartrack_checks_per_minute"], 30)

        with patch("SCHOOL.backend.live_trips.live_settings", return_value=(self.endpoint, self.token)):
            client = create_app({"TESTING": True}, live_scope=scope).test_client()
        reply = self.fake_response([])
        with patch.object(requests.Session, "post", return_value=reply) as post:
            with client.get("/SCHOOL/") as page:
                text = page.get_data(as_text=True)
                self.assertIn('data-trip-mode="live"', text)
                self.assertNotIn("data-trip-end-date=", text)
            post.assert_not_called()
            for selected in ("2026-12-10", "2027-01-04", "2027-08-17"):
                self.assertEqual(client.get(f"/api/school/trips?date={selected}").status_code, 200)
                payload = post.call_args.kwargs["json"]
                self.assertEqual((payload["start_date"], payload["end_date"]), (selected, selected))
            self.assertEqual(post.call_count, 3)

    def test_live_mode_serves_safe_metadata_and_only_normalized_fields(self):
        trip = {"id": "fictional-1", "trip_status": "PORTAL_CUSTOM", "customer_details": {
            "name": "Fictional person", "phone": "fictional-private-phone",
        }, "pickup_time": "7:15AM", "total_price": "24.00"}
        reply = self.fake_response([trip])
        client = self.live_client()
        with patch.object(requests.Session, "post", return_value=reply) as post:
            html = client.get("/SCHOOL/index.html")
            self.assertIn('data-trip-mode="live"', html.get_data(as_text=True))
            self.assertEqual(html.headers["Cache-Control"], "no-store")
            self.assertEqual(client.get("/api/health").get_json()["mode"], "live")
            post.assert_not_called()
            response = client.get(self.path + "&pageSize=20&mode=mock")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(response.get_json()["mode"], "live")
        self.assertEqual(response.get_json()["records"][0]["trip_status"], "PORTAL_CUSTOM")
        self.assertTrue(response.get_json()["retrieval"]["complete"])
        for private in (self.token, "fictional-private-trace", "fictional-private-phone", self.endpoint):
            self.assertNotIn(private, response.get_data(as_text=True))
            self.assertNotIn(private, html.get_data(as_text=True))
        post.assert_called_once()
        request = post.call_args.kwargs
        self.assertEqual(request["json"]["pageSize"], 100)
        self.assertEqual(request["json"]["start_date"], "2026-12-10")
        self.assertEqual(request["json"]["end_date"], "2026-12-10")
        self.assertFalse(request["allow_redirects"])

    def test_live_scope_and_cross_origin_requests_are_blocked(self):
        client = self.live_client()
        with patch.object(requests.Session, "post", side_effect=AssertionError):
            self.assertEqual(client.get("/api/school/trips?date=2026-12-11").status_code, 403)
            self.assertEqual(client.get(self.path, headers={"Sec-Fetch-Site": "cross-site"}).status_code, 403)
            self.assertEqual(client.post("/api/school/trips", json={}).status_code, 405)
            self.assertEqual(client.get("/SCHOOL/.env").status_code, 404)
            self.assertEqual(client.get(self.path, headers={"Host": "public.example.invalid"}).status_code, 400)

    def test_authentication_errors_stay_in_live_mode_without_retries(self):
        client = self.live_client()
        for status in (401, 403):
            reply = self.fake_response([], status=status)
            with self.subTest(status=status), patch.object(requests.Session, "post", return_value=reply) as post:
                response = client.get(self.path)
                self.assertEqual(response.status_code, 502)
                self.assertEqual(response.get_json()["mode"], "live")
                self.assertEqual(response.get_json()["records"], [])
                self.assertIn("rejected access", response.get_json()["error"])
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                post.assert_called_once()
                reply.json.assert_not_called()

    def test_incomplete_retrieval_respects_request_cap(self):
        records = [{"id": f"fictional-{index}"} for index in range(20)]
        reply = self.fake_response(records, total=21, size=20)
        with patch.object(requests.Session, "post", return_value=reply) as post:
            response = self.live_client().get(self.path)
        self.assertEqual(response.status_code, 200)
        report = response.get_json()["retrieval"]
        self.assertFalse(report["complete"])
        self.assertEqual(report["expected_records"], 21)
        self.assertEqual(report["unique_records"], 20)
        self.assertTrue(any("request limit" in warning for warning in report["warnings"]))
        post.assert_called_once()

    def test_connection_failure_has_no_fallback_or_raw_error_details(self):
        with patch.object(requests.Session, "post", side_effect=requests.ConnectionError("fictional internal details")) as post:
            response = self.live_client().get(self.path)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.get_json()["mode"], "live")
        self.assertFalse(response.get_json()["retrieval"]["complete"])
        self.assertNotIn("fictional internal details", response.get_data(as_text=True))
        post.assert_called_once()
