"""Exercise trip retrieval and normalization with in-memory fictional pages."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from unittest import TestCase
from unittest.mock import patch

from backend.portal_api import build_payload, main, mock_response
from backend.trip_normalization import normalize_trip
from backend.trip_pagination import TripRetrievalError, retrieve_trips


def fictional_page(number, records, *, total=53, size=20, page_count=0):
    return {"code": 0, "data": {
        "pageNumber": number, "pageSize": size, "total": total,
        "pageCount": page_count, "lists": records,
    }}


class PaginationTests(TestCase):
    def setUp(self):
        self.payload = build_payload("2026-12-10")

    def test_fifty_three_records_with_wrong_reported_page_count(self):
        requests = []

        def fetch(payload):
            requests.append(payload)
            return mock_response(payload)

        result = retrieve_trips(fetch, self.payload, max_pages=5)
        self.assertTrue(result.complete)
        self.assertEqual(result.expected_pages, 3)
        self.assertEqual(result.pages_validated, 3)
        self.assertEqual(result.records_retrieved, 53)
        self.assertEqual(len(result.records), 53)
        self.assertEqual([page.records_received for page in result.page_diagnostics], [20, 20, 13])
        self.assertEqual([page.new_unique_records for page in result.page_diagnostics], [20, 20, 13])
        self.assertEqual([page.duplicates for page in result.page_diagnostics], [0, 0, 0])
        self.assertEqual([request["pageNumber"] for request in requests], [1, 2, 3])
        self.assertTrue(all(request == {**self.payload, "pageNumber": index}
                            for index, request in enumerate(requests, 1)))
        self.assertTrue(any("pageCount differs" in warning for warning in result.warnings))

    def test_fifty_three_records_at_larger_page_sizes(self):
        for size, expected in ((50, [50, 3]), (100, [53])):
            with self.subTest(size=size):
                payload = build_payload("2026-12-10", page_size=size)
                result = retrieve_trips(mock_response, payload, max_pages=3)
                self.assertTrue(result.complete)
                self.assertEqual(result.expected_pages, len(expected))
                self.assertEqual([page.records_received for page in result.page_diagnostics], expected)
                self.assertEqual(result.first_response["data"]["pageSize"], size)
                self.assertEqual(len(result.records), 53)

    def test_more_than_one_hundred_records_requires_additional_pages(self):
        payload = build_payload("2026-12-10", page_size=100)
        fixtures = [
            {"id": f"fictional-{index}", "trip_detail": {"start_time": "2026-12-10T07:00:00"}}
            for index in range(121)
        ]
        with patch("backend.portal_api.MOCK_TRIPS", fixtures):
            result = retrieve_trips(mock_response, payload, max_pages=2)
        self.assertTrue(result.complete)
        self.assertEqual(result.expected_pages, 2)
        self.assertEqual([page.records_received for page in result.page_diagnostics], [100, 21])
        self.assertEqual(len(result.records), 121)

    def test_uses_returned_page_size_if_portal_caps_the_response(self):
        payload = build_payload("2026-12-10", page_size=100)
        request_sizes = []

        def fetch(request):
            request_sizes.append(request["pageSize"])
            return mock_response({**request, "pageSize": 20})

        result = retrieve_trips(fetch, payload, max_pages=3)
        self.assertTrue(result.complete)
        self.assertEqual(result.expected_pages, 3)
        self.assertEqual(request_sizes, [100, 100, 100])

    def test_duplicate_within_a_single_page_marks_retrieval_incomplete(self):
        payload = build_payload("2026-12-10", page_size=100)

        def fetch(request):
            response = mock_response(request)
            records = response["data"]["lists"]
            records[1] = records[0]
            return response

        result = retrieve_trips(fetch, payload, max_pages=1)
        self.assertFalse(result.complete)
        self.assertEqual(result.pages_attempted, 1)
        self.assertEqual(result.records_retrieved, 53)
        self.assertEqual(result.duplicate_ids, 1)
        self.assertEqual(len(result.records), 52)
        self.assertEqual(result.conflicting_duplicates, 0)

    def test_reusable_paginator_rejects_unsupported_request_size(self):
        with self.assertRaises(ValueError):
            retrieve_trips(mock_response, build_payload("2026-12-10", page_size=25), max_pages=1)

    def test_limit_prevents_additional_requests(self):
        result = retrieve_trips(mock_response, self.payload, max_pages=2)
        self.assertEqual(result.pages_attempted, 2)
        self.assertEqual(len(result.records), 40)
        self.assertTrue(result.limit_reached)
        self.assertFalse(result.complete)

    def test_isolated_duplicate_on_page_two_allows_page_three(self):
        def fetch(payload):
            document = mock_response(payload)
            if payload["pageNumber"] == 2:
                document["data"]["lists"][0] = mock_response(self.payload)["data"]["lists"][0]
            return document

        result = retrieve_trips(fetch, self.payload, max_pages=3)
        self.assertFalse(result.complete)
        self.assertEqual(result.pages_attempted, 3)
        self.assertEqual(result.pages_validated, 3)
        self.assertEqual(result.reported_total, 53)
        self.assertEqual(result.records_retrieved, 53)
        self.assertEqual(result.duplicate_ids, 1)
        self.assertEqual(result.conflicting_duplicates, 0)
        self.assertEqual(len(result.records), 52)
        self.assertFalse(result.limit_reached)
        self.assertTrue(any("Final unique record count differs" in warning for warning in result.warnings))
        self.assertEqual([
            (page.records_received, page.new_unique_records, page.duplicates)
            for page in result.page_diagnostics
        ], [(20, 20, 0), (20, 19, 1), (13, 13, 0)])

    def test_conflicting_duplicates_are_flagged_without_overwriting(self):
        first = mock_response(self.payload)["data"]["lists"][0]
        changed = {**first, "trip_status": "Fictional different status"}
        # This copy has the same values in a different object key order.
        reordered = dict(reversed(list(first.items())))

        def fetch(payload):
            document = mock_response(payload)
            if payload["pageNumber"] == 2:
                document["data"]["lists"][:2] = [changed, reordered]
            return document

        result = retrieve_trips(fetch, self.payload, max_pages=3)
        self.assertFalse(result.complete)
        self.assertEqual(result.pages_validated, 3)
        self.assertEqual(result.duplicate_ids, 2)
        self.assertEqual(result.conflicting_duplicates, 1)
        self.assertEqual(result.records[0], first)
        self.assertEqual(len(result.records), 51)
        self.assertTrue(any("conflicting records" in warning for warning in result.warnings))
        self.assertNotIn(first["id"], " ".join(result.warnings))
        self.assertNotIn(changed["trip_status"], " ".join(result.warnings))

    def test_entirely_repeated_page_stops_even_with_correct_page_number(self):
        def fetch(payload):
            document = mock_response(self.payload)
            document["data"]["pageNumber"] = payload["pageNumber"]
            return document

        result = retrieve_trips(fetch, self.payload, max_pages=3)
        self.assertFalse(result.complete)
        self.assertEqual(result.pages_attempted, 2)
        self.assertEqual(result.pages_validated, 1)
        self.assertEqual(result.page_diagnostics[-1].duplicates, 20)
        self.assertEqual(result.page_diagnostics[-1].new_unique_records, 0)
        self.assertTrue(any("repeated page" in warning for warning in result.warnings))

    def test_repeated_page_detected_even_when_reported_page_number_is_wrong(self):
        result = retrieve_trips(lambda _: mock_response(self.payload), self.payload, max_pages=3)
        self.assertFalse(result.complete)
        self.assertEqual(result.duplicate_ids, 20)
        self.assertEqual(len(result.records), 20)
        self.assertTrue(any("repeated page" in warning for warning in result.warnings))

    def test_empty_short_or_changed_page_stops(self):
        cases = (
            (fictional_page(2, []), "empty page", 20),
            (fictional_page(2, [{"id": "demo-new"}]), "fewer records", 21),
            (fictional_page(2, [], total=41), "changed during retrieval", 20),
        )
        for second, expected, unique_count in cases:
            with self.subTest(expected=expected):
                result = retrieve_trips(
                    lambda payload: mock_response(payload) if payload["pageNumber"] == 1 else second,
                    self.payload, max_pages=3,
                )
                self.assertFalse(result.complete)
                self.assertEqual(result.pages_attempted, 2)
                self.assertEqual(len(result.records), unique_count)
                self.assertTrue(any(expected in warning for warning in result.warnings))

    def test_empty_date_is_complete(self):
        result = retrieve_trips(mock_response, build_payload("2026-12-12"), max_pages=3)
        self.assertTrue(result.complete)
        self.assertEqual(result.pages_attempted, 1)
        self.assertEqual(result.records_retrieved, 0)

    def test_missing_id_cannot_be_counted_as_unique(self):
        document = fictional_page(1, [{"id": "demo-valid"}, {}], total=2, page_count=1)
        result = retrieve_trips(lambda _: document, self.payload, max_pages=3)
        self.assertFalse(result.complete)
        self.assertEqual(result.records_retrieved, 2)
        self.assertEqual(len(result.records), 1)
        self.assertEqual(result.missing_ids, 1)

    def test_invalid_or_incomplete_response(self):
        cases = (
            [], {"code": 4}, {"data": {"lists": None}},
            {"data": {"lists": [{}], "total": True, "pageSize": 20, "pageNumber": 1}},
        )
        for document in cases:
            with self.subTest(document=document):
                result = retrieve_trips(lambda _: document, self.payload, max_pages=3)
                self.assertFalse(result.complete)
                self.assertEqual(result.pages_attempted, 1)
                self.assertTrue(result.warnings)

    def test_partial_transport_failure_retains_first_page(self):
        def fetch(payload):
            if payload["pageNumber"] == 2:
                raise TripRetrievalError("The portal request timed out.")
            return mock_response(payload)

        result = retrieve_trips(fetch, self.payload, max_pages=3)
        self.assertFalse(result.complete)
        self.assertEqual(result.pages_attempted, 2)
        self.assertEqual(len(result.records), 20)
        self.assertEqual(result.warnings[-1], "Page 2: The portal request timed out.")


class NormalizationTests(TestCase):
    def test_all_confirmed_fields_and_source_formats_are_preserved(self):
        trip = {
            "id": "demo-1", "order_id": "demo-order", "project_id": "demo-project",
            "project_name": "Fictional school", "customer_details": {"name": "Fictional rider"},
            "category": "individual", "pickup_time": "7:45AM", "first_location": "Fictional pickup",
            "dropoff_location": "Fictional drop-off", "car_service_tier": "Standard",
            "driver_details": {"driver_name": "Fictional driver"}, "driver_payout": " 24.00 ",
            "total_price": "010.50", "ops_remarks": "Fictional note", "trip_status": "Pending",
            "created_at": "2026-12-10", "trip_detail": {"start_time": "2026-12-10T08:00:00"},
        }
        for status in ("Pending", "Complete", "Void", "TRIP_STATUS_DRIVER_ASSIGNED"):
            with self.subTest(status=status):
                trip["trip_status"] = status
                normalized, warnings = normalize_trip(trip)
                self.assertEqual(warnings, [])
                self.assertEqual(normalized, {
                    "trip_id": "demo-1", "order_id": "demo-order", "project_id": "demo-project",
                    "project_name": "Fictional school", "customer_name": "Fictional rider",
                    "category": "individual", "pickup_time": "7:45AM", "first_location": "Fictional pickup",
                    "dropoff_location": "Fictional drop-off", "vehicle_type": "Standard",
                    "driver_name": "Fictional driver", "driver_payout": " 24.00 ",
                    "trip_price": "010.50", "operational_remarks": "Fictional note", "trip_status": status,
                })

    def test_missing_nested_objects_and_empty_money(self):
        record, warnings = normalize_trip({"id": "demo-1", "driver_payout": "", "total_price": None})
        self.assertIsNone(record["driver_name"])
        self.assertIsNone(record["customer_name"])
        self.assertEqual(record["driver_payout"], "")
        self.assertIsNone(record["trip_price"])
        self.assertEqual(len(warnings), 3)

    def test_unexpected_object_shape_and_absent_trip_id(self):
        record, warnings = normalize_trip({"id": "demo-1", "driver_details": [], "first_location": {"address": "Fictional"}})
        self.assertIsNone(record["first_location"])
        self.assertIn("first_location: expected a string.", warnings)
        self.assertIn("driver_name: expected a nested object.", warnings)
        self.assertIsNone(normalize_trip({"id": ""})[0])


class CommandTests(TestCase):
    def test_page_size_argument_can_complete_mock_in_one_request(self):
        output = StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(["--page-size", "100"]), 0)
        self.assertIn("Pages attempted: 1", output.getvalue())
        self.assertIn("Unique records with valid IDs: 53", output.getvalue())

    def test_invalid_page_size_arguments_are_rejected_before_live_setup(self):
        for value in ("0", "25", "101", "not-a-number"):
            with self.subTest(value=value), redirect_stderr(StringIO()), patch("backend.portal_api.live_settings", side_effect=AssertionError):
                with self.assertRaises(SystemExit) as error:
                    main(["--live", "--confirm-authorized", "--page-size", value])
                self.assertEqual(error.exception.code, 2)

    def test_mock_schema_and_summary_do_not_report_trip_values(self):
        output = StringIO()
        with redirect_stdout(output), patch("backend.portal_api.live_settings", side_effect=AssertionError), patch("backend.portal_api.requests.Session", side_effect=AssertionError):
            self.assertEqual(main(["--schema", "--all-pages", "--max-pages", "3"]), 0)
        report = output.getvalue()
        self.assertIn("Successfully normalised records: 53", report)
        self.assertIn("Pages successfully processed: 3", report)
        self.assertIn("Page 3: received 13, new unique records 13, duplicates 0", report)
        self.assertIn("Expected record count: 53", report)
        self.assertIn("$.data.lists[].first_location: null | string", report)
        self.assertNotIn("Fictional Pickup A", report)
        self.assertNotIn("demo-001", report)
        self.assertNotIn("62.50", report)

    def test_live_pagination_requires_authorization_and_a_limit(self):
        for args in (
            ["--live"], ["--live", "--confirm-authorized", "--all-pages"],
        ):
            with redirect_stderr(StringIO()), patch("backend.portal_api.live_settings", side_effect=AssertionError):
                with self.assertRaises(SystemExit) as error:
                    main(args)
            self.assertEqual(error.exception.code, 2)

    def test_all_pages_with_duplicate_reports_incomplete_to_command_caller(self):
        def fetch(payload):
            document = mock_response(payload)
            if payload["pageNumber"] == 2:
                document["data"]["lists"][0] = mock_response(build_payload("2026-12-10"))["data"]["lists"][0]
            return document

        output = StringIO()
        with redirect_stdout(output), patch("backend.portal_api.mock_response", side_effect=fetch):
            self.assertEqual(main(["--all-pages", "--max-pages", "3"]), 1)
        report = output.getvalue()
        self.assertIn("Retrieval status: incomplete", report)
        self.assertIn("Page 2: received 20, new unique records 19, duplicates 1", report)
        self.assertIn("Unique records with valid IDs: 52", report)
        self.assertIn("Expected record count: 53", report)
        self.assertNotIn("demo-001", report)

    def test_single_page_preview_and_limited_full_run_have_different_exit_status(self):
        with redirect_stdout(StringIO()):
            self.assertEqual(main([]), 0)
            self.assertEqual(main(["--all-pages", "--max-pages", "1"]), 1)
