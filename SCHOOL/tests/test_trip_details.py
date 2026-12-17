"""Fictional Trip Details and Pax queue tests. No live portal requests."""

from contextlib import redirect_stderr
from io import StringIO
import tempfile
import unittest
from datetime import date
from unittest.mock import Mock, patch

import requests

from SCHOOL.backend import create_app
from SCHOOL.backend.__main__ import main
from SCHOOL.backend.passenger_counts import DEFAULT_PAX_REQUESTS_PER_MINUTE
from SCHOOL.backend.live_trips import LiveTripScope
from SCHOOL.backend.trip_details import PaxError, details_template, extract_pax, fetch_passenger_count

DAY = "2026-12-10"
NEXT_DAY = "2026-12-11"
PAX = "/api/school/trip-pax"
FICT_ID = "90071992547409939"


def detail(entries, **data):
    return {"code": 0, "data": {**data, "trip_route_detail": {"additional_info": entries}}}


class TripDetailsTests(unittest.TestCase):
    def test_extracts_passengers_anywhere_and_accepts_consistent_duplicates(self):
        self.assertEqual(extract_pax(detail([
            {"name": "Fictional baggage", "value": "1"},
            {"name": "Passengers", "value": " 12 "},
            {"name": "Passengers", "value": 12},
        ]), FICT_ID), 12)
        self.assertEqual(extract_pax(detail([{"name": "Passengers", "value": "0"}]), FICT_ID), 0)

    def test_missing_data_is_unavailable(self):
        for document in (
            {"code": 0, "data": {}}, detail(None), detail([]), detail([{"name": "Other"}]),
            detail([{"name": "Passengers", "value": None}]), detail([{"name": "Passengers", "value": " "}]),
        ):
            with self.subTest(document=document):
                self.assertIsNone(extract_pax(document, FICT_ID))

    def test_invalid_and_conflicting_counts_fail(self):
        for value in ("-1", "-0", "1.5", 1.0, "1e3", True, "9007199254740992", "unknown"):
            with self.subTest(value=value), self.assertRaises(PaxError):
                extract_pax(detail([{"name": "Passengers", "value": value}]), FICT_ID)
        with self.assertRaisesRegex(PaxError, "conflicting"):
            extract_pax(detail([{"name": "Passengers", "value": "1"}, {"name": "Passengers", "value": "2"}]), FICT_ID)
        for document in (detail("not an array"), {"code": False, "data": {}}, {"code": 1, "data": {}}):
            with self.subTest(document=document), self.assertRaises(PaxError):
                extract_pax(document, FICT_ID)
        with self.assertRaisesRegex(PaxError, "different trip"):
            extract_pax(detail([], trip_id="different"), FICT_ID)

    def test_get_preserves_long_string_id_and_never_follows_redirects(self):
        url = details_template("https://school.example.invalid/trips/list", "")
        response = Mock(status_code=200, **{"json.return_value": detail([
            {"name": "Passengers", "value": "9"},
        ], trip_id=FICT_ID, addresses=["fictional private address"])})
        with patch.object(requests.Session, "get", return_value=response) as get:
            self.assertEqual(fetch_passenger_count(FICT_ID, template=url, bearer_token="fake-token"), 9)
        self.assertTrue(get.call_args.args[0].endswith("/" + FICT_ID))
        self.assertEqual(get.call_args.kwargs["headers"]["Authorization"], "Bearer fake-token")
        self.assertFalse(get.call_args.kwargs["allow_redirects"])
        for bad in ("https://elsewhere.example.invalid/records/{trip_id}",
                    "http://school.example.invalid/records/{trip_id}",
                    "https://school.example.invalid/api/{trip_id}?query=x"):
            with self.assertRaises(PaxError):
                details_template("https://school.example.invalid/trips/list", bad)

    def test_http_invalid_json_and_timeouts_are_safe(self):
        url = details_template("https://school.example.invalid/trips/list", "")
        for status in (401, 403, 404, 302, 429, 500):
            response = Mock(status_code=status, headers={"Retry-After": "12"})
            with self.subTest(status=status), patch.object(requests.Session, "get", return_value=response) as get:
                with self.assertRaises(PaxError) as error:
                    fetch_passenger_count(FICT_ID, template=url, bearer_token="fictional-private")
                get.assert_called_once()
                response.json.assert_not_called()
                self.assertNotIn(FICT_ID, str(error.exception))
                self.assertNotIn("fictional-private", str(error.exception))
                if status == 429:
                    self.assertEqual(error.exception.retry_after, 12)
        response = Mock(status_code=200)
        response.json.side_effect = ValueError("private")
        with patch.object(requests.Session, "get", return_value=response), self.assertRaisesRegex(PaxError, "invalid"):
            fetch_passenger_count(FICT_ID, template=url, bearer_token="fictional-private")
        with patch.object(requests.Session, "get", side_effect=requests.Timeout("private")), self.assertRaisesRegex(PaxError, "timed out"):
            fetch_passenger_count(FICT_ID, template=url, bearer_token="fictional-private")


class PassengerCountsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.config = {"TESTING": True, "REMARKS_DIR": temp.name}

    def daily(self, client, day=DAY):
        return client.get("/api/school/trips", query_string={"date": day}).get_json()

    def pax(self, client, schedule, trip_id, day=DAY, **kwargs):
        return client.post(PAX, json={"date": day, "schedule": schedule, "trip_id": trip_id}, **kwargs)

    def live(self, reader, *, budget=2, rate=20, enabled=True, bounded=True):
        scope = LiveTripScope(date.fromisoformat(DAY) if bounded else None, 100, 1, True,
                              date.fromisoformat(NEXT_DAY) if bounded else None)

        def read_schedule(day):
            return {
                "mode": "live", "date": day.isoformat(), "retrieval": {"complete": True},
                "records": [{"trip_id": trip_id, "pax": None, "business_vertical": vertical}
                            for trip_id, vertical in ((FICT_ID, "school"), ("fictional-2", "school"),
                                                      ("fictional-3", "tourism"), ("fictional-4", None))],
            }, 200

        with patch("SCHOOL.backend.make_live_reader", return_value=read_schedule), \
                patch("SCHOOL.backend.passenger_counts.make_details_reader", return_value=reader):
            return create_app(self.config, live_scope=scope, pax_options={
                "live": enabled, "max_requests": budget, "per_minute": rate,
            }).test_client()

    def test_combined_live_command_accepts_default_dates_and_limits(self):
        flags = ["--live", "--max-pages", "3", "--confirm-live-remarks-storage",
                 "--live-cartrack", "--live-onemap", "--confirm-onemap-data-transfer",
                 "--live-pax", "--confirm-pax-authorized"]
        with patch("SCHOOL.backend.__main__.create_app") as factory:
            main(flags)
        kw = factory.call_args.kwargs
        self.assertIsNone(kw["live_scope"].approved_date)
        self.assertEqual(kw["live_scope"].max_pages, 3)
        self.assertTrue(kw["live_scope"].remarks_authorized)
        self.assertTrue(kw["tracking_options"]["onemap"])
        self.assertTrue(kw["pax_options"]["live"])
        self.assertFalse(kw["pax_options"]["auto"])
        self.assertIsNone(kw["pax_options"]["max_requests"])
        self.assertIsNone(kw["pax_options"]["per_minute"])
        factory.return_value.run.assert_called_once()

    def test_optional_limits_and_explicit_permission_are_validated(self):
        cases = (["--live", "--live-pax"], ["--live-pax", "--confirm-pax-authorized"],
                 ["--live", "--live-pax", "--confirm-pax-authorized", "--pax-max-requests", "0"],
                 ["--live", "--live-pax", "--confirm-pax-authorized", "--pax-requests-per-minute", "-1"])
        with patch("SCHOOL.backend.__main__.create_app") as factory, redirect_stderr(StringIO()):
            for args in cases:
                with self.subTest(args=args), self.assertRaises(SystemExit):
                    main(args)
            factory.assert_not_called()

    def test_live_pax_defaults_still_require_a_verified_schedule(self):
        reader = Mock(return_value=7)
        client = self.live(reader, budget=None, rate=None, bounded=False)
        pax = client.application.extensions["passenger_counts"]
        self.assertEqual(pax.per_minute, DEFAULT_PAX_REQUESTS_PER_MINUTE)
        self.assertIsNone(pax.remaining)
        self.assertEqual(self.pax(client, "unverified", FICT_ID, NEXT_DAY).status_code, 403)
        reader.assert_not_called()
        schedule = self.daily(client, NEXT_DAY)["passenger_counts"]["schedule"]
        self.assertEqual(self.pax(client, schedule, FICT_ID, NEXT_DAY).get_json(), {"pax": 7})
        reader.assert_called_once_with(FICT_ID)

    def test_mock_progress_counts_and_unavailable_results_are_cached(self):
        client = create_app(self.config).test_client()
        schedule = self.daily(client)["passenger_counts"]["schedule"]
        response = self.pax(client, schedule, "DEMO-004")
        self.assertEqual(response.get_json(), {"pax": 4})
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(self.pax(client, schedule, "DEMO-006").get_json(), {"pax": None})
        reloaded = {row["trip_id"]: row for row in self.daily(client)["records"]}
        self.assertEqual(reloaded["DEMO-004"]["pax_state"], "loaded")
        self.assertEqual(reloaded["DEMO-006"]["pax_state"], "unavailable")

    def test_scope_generation_and_date_must_match_before_an_upstream_request(self):
        reader = Mock(return_value=3)
        client = self.live(reader)
        old = self.daily(client)["passenger_counts"]["schedule"]
        fresh = self.daily(client)["passenger_counts"]["schedule"]
        self.assertEqual(self.pax(client, old, FICT_ID).status_code, 403)
        self.assertEqual(self.pax(client, fresh, FICT_ID, NEXT_DAY).status_code, 403)
        self.assertEqual(self.pax(client, fresh, FICT_ID, "2026-12-12").status_code, 403)
        self.assertEqual(self.pax(client, fresh, "not-in-list").status_code, 403)
        self.assertEqual(self.pax(client, fresh, "fictional-3").status_code, 403)
        self.assertEqual(self.pax(client, fresh, "fictional-4").status_code, 403)
        self.assertEqual(self.pax(client, fresh, FICT_ID, headers={"Origin": "https://untrusted.invalid"}).status_code, 403)
        reader.assert_not_called()
        self.assertEqual(self.pax(client, fresh, FICT_ID).get_json(), {"pax": 3})
        reader.assert_called_once_with(FICT_ID)

    def test_budget_counts_attempts_but_not_cache_hits_or_rejected_requests(self):
        reader = Mock(side_effect=[PaxError("Fictional failure"), 8])
        client = self.live(reader, budget=2)
        schedule = self.daily(client)["passenger_counts"]["schedule"]
        self.assertEqual(self.pax(client, schedule, FICT_ID).status_code, 502)
        self.assertEqual(self.pax(client, schedule, FICT_ID).get_json(), {"pax": 8})
        self.assertEqual(self.pax(client, schedule, FICT_ID).get_json(), {"pax": 8})
        self.assertEqual(self.pax(client, schedule, "fictional-2").status_code, 429)
        self.assertEqual(reader.call_count, 2)

    def test_rate_limit_and_disabled_live_configuration(self):
        reader = Mock(return_value=5)
        disabled = self.live(reader, enabled=False)
        self.assertIsNone(self.daily(disabled)["passenger_counts"]["schedule"])
        self.assertEqual(self.pax(disabled, "made-up", FICT_ID).status_code, 403)
        client = self.live(reader, rate=1)
        schedule = self.daily(client)["passenger_counts"]["schedule"]
        with patch("SCHOOL.backend.passenger_counts.monotonic", side_effect=[100, 101, 160]):
            self.assertEqual(self.pax(client, schedule, FICT_ID).status_code, 200)
            blocked = self.pax(client, schedule, "fictional-2")
            self.assertEqual(blocked.status_code, 429)
            self.assertEqual(blocked.headers["Retry-After"], "59")
            self.assertTrue(blocked.get_json()["pause"])
            self.assertEqual(self.pax(client, schedule, "fictional-2").status_code, 200)
        self.assertEqual(reader.call_count, 2)
