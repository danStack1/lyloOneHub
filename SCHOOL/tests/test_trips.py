"""Run from SCHOOL with python -m unittest discover -s tests -v."""

import unittest

from backend import create_app
from backend.trip_provider import TripProviderUnavailable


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
