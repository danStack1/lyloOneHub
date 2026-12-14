"""Fictional integration tests for the local SQLite remarks feature."""

import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

import requests

from SCHOOL.backend import create_app
from SCHOOL.backend.internal_remarks import MAX_REMARK_LENGTH, RemarksStorageError
from SCHOOL.backend.live_trips import LiveTripScope

DATE = "2026-12-10"
TRIPS = f"/api/school/trips?date={DATE}"
NOTES = "/api/school/internal-remarks"


class InternalRemarksTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.config = {"TESTING": True, "REMARKS_DIR": self.directory}
        self.app = create_app(self.config)
        self.client = self.app.test_client()
        self.schedule = self.client.get(TRIPS).get_json()
        self.trip, self.second = self.schedule["records"][:2]

    def save(self, text, *, client=None, trip_id=None, service_date=DATE):
        return (client or self.client).post(NOTES, json={
            "date": service_date,
            "remarks": [{"trip_id": self.trip["trip_id"] if trip_id is None else trip_id, "text": text}],
        })

    def live(self, *, allowed=False, end=None, max_pages=1):
        with patch("SCHOOL.backend.live_trips.live_settings", return_value=("https://example.invalid/trips", "fictional-token")):
            return create_app(self.config, live_scope=LiveTripScope(
                date(2026, 12, 10), 100, max_pages, True, approved_end_date=end, remarks_authorized=allowed,
            )).test_client()

    def live_reply(self):
        return Mock(status_code=200, **{"json.return_value": {"code": 0, "data": {
            "lists": [{"id": self.trip["trip_id"], "ops_remarks": "Fictional portal note"}],
            "pageNumber": 1, "pageSize": 100, "pageCount": 1, "total": 1,
        }}})

    def test_create_edit_clear_and_preserve_portal_remarks(self):
        self.assertTrue(self.schedule["internal_remarks"]["editable"])
        self.assertEqual(self.trip["internal_remark"], "")
        note = 'Fictional <img src=x onerror=alert(1)> "quotes"\nNext line 🚌'
        self.assertEqual(self.save(note).status_code, 200)
        response = self.client.get(TRIPS).get_json()
        first, second = response["records"][:2]
        self.assertEqual(first["internal_remark"], note)
        self.assertEqual(first["operational_remarks"], self.trip["operational_remarks"])
        self.assertEqual(second["internal_remark"], "")
        self.assertEqual(self.client.get(f"{NOTES}?date={DATE}").get_json()["remarks"], [
            {"trip_id": self.trip["trip_id"], "text": note},
        ])
        self.assertEqual(self.save("Edited fictional note").status_code, 200)
        self.assertEqual(self.client.get(TRIPS).get_json()["records"][0]["internal_remark"], "Edited fictional note")
        self.assertEqual(self.save("").status_code, 200)
        self.assertEqual(self.client.get(f"{NOTES}?date={DATE}").get_json()["remarks"], [])

    def test_persistence_after_app_restart_with_only_required_columns(self):
        self.save("Fictional persisted note")
        fresh = create_app(self.config).test_client()
        self.assertEqual(self.save("Unverified after restart", client=fresh).status_code, 409)
        self.assertEqual(fresh.get(TRIPS).get_json()["records"][0]["internal_remark"], "Fictional persisted note")
        with closing(sqlite3.connect(self.directory / "mock-remarks.sqlite3")) as db, db:
            self.assertEqual([column[1] for column in db.execute("PRAGMA table_info(internal_remarks)")],
                             ["trip_id", "service_date", "remark", "created_at", "updated_at"])

    def test_rejects_invalid_dates_ids_text_and_unverified_trip_date(self):
        for kwargs in ({"trip_id": ""}, {"trip_id": "bad\nID"}, {"service_date": "2026-02-31"}, {"service_date": "20261210"}):
            with self.subTest(kwargs=kwargs):
                self.assertEqual(self.save("Fictional note", **kwargs).status_code, 400)
        self.assertEqual(self.save("Fictional note", trip_id="unverified-id").status_code, 403)
        self.assertEqual(self.save("Fictional note", service_date="2026-12-11").status_code, 409)
        self.client.get("/api/school/trips?date=2026-12-11")
        self.assertEqual(self.save("Fictional note", service_date="2026-12-11").status_code, 403)
        self.assertEqual(self.save("x" * (MAX_REMARK_LENGTH + 1)).status_code, 400)
        self.assertEqual(self.save("disallowed\x00control").status_code, 400)
        self.assertEqual(self.save("disallowed\ud800surrogate").status_code, 400)

    def test_batch_validation_occurs_before_storage(self):
        response = self.client.post(NOTES, json={"date": DATE, "remarks": [
            {"trip_id": self.trip["trip_id"], "text": "Cannot save a partial batch"},
            {"trip_id": "unverified-id", "text": "Unknown"},
        ]})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.get(f"{NOTES}?date={DATE}").get_json()["remarks"], [])

    def test_mock_and_live_storage_are_separate_even_for_the_same_trip(self):
        self.save("Fictional mock-only note")
        live = self.live(allowed=True)
        with patch.object(requests.Session, "post", return_value=self.live_reply()) as portal:
            self.assertEqual(live.get(TRIPS).get_json()["records"][0]["internal_remark"], "")
            self.assertEqual(self.save("Fictional live-only note", client=live).status_code, 200)
            portal.assert_called_once()
            record = live.get(TRIPS).get_json()["records"][0]
            self.assertEqual(record["internal_remark"], "Fictional live-only note")
            self.assertEqual(record["operational_remarks"], "Fictional portal note")
        self.assertEqual(self.client.get(TRIPS).get_json()["records"][0]["internal_remark"], "Fictional mock-only note")
        self.assertTrue((self.directory / "mock-remarks.sqlite3").is_file())
        self.assertTrue((self.directory / "live-remarks.sqlite3").is_file())

    def test_live_persistence_is_disabled_without_separate_approval(self):
        live = self.live()
        with patch.object(requests.Session, "post", return_value=self.live_reply()):
            self.assertFalse(live.get(TRIPS).get_json()["internal_remarks"]["editable"])
        self.assertEqual(self.save("Fictional note", client=live).status_code, 403)
        self.assertEqual(live.get(f"{NOTES}?date={DATE}").status_code, 403)
        self.assertFalse((self.directory / "live-remarks.sqlite3").exists())

    def test_requires_verified_live_id_and_honors_approved_date_range(self):
        live = self.live(allowed=True, end=date(2026, 12, 11))
        self.assertEqual(self.save("Unverified", client=live).status_code, 409)
        second_date = "2026-12-11"
        with patch.object(requests.Session, "post", return_value=self.live_reply()) as portal:
            self.assertEqual(live.get(f"/api/school/trips?date={second_date}").status_code, 200)
            self.assertEqual(portal.call_args.kwargs["json"]["start_date"], second_date)
            self.assertEqual(portal.call_args.kwargs["json"]["end_date"], second_date)
            self.assertEqual(self.save("Fictional note", client=live, service_date=second_date).status_code, 200)
            self.assertEqual(self.save("Unknown", client=live, trip_id="unknown", service_date=second_date).status_code, 403)
            self.assertEqual(self.save("Outside range", client=live, service_date="2026-12-12").status_code, 403)
            portal.assert_called_once()

    def test_multi_page_retrieval_allows_remarks_on_the_second_page(self):
        def page_reply(number, records):
            return Mock(status_code=200, **{"json.return_value": {"code": 0, "data": {
                "lists": records, "pageNumber": number, "pageSize": 100, "pageCount": 0, "total": 101,
            }}})

        first_page = page_reply(1, [{"id": f"fictional-{index}"} for index in range(100)])
        second_page = page_reply(2, [{
            "id": "fictional-100", "first_location": "Fictional first pickup",
            "dropoff_location": "Fictional final drop-off", "car_service_tier": "Minibus",
            "mock_pax": 9, "trip_progress": {"progress_status": [
                {"passenger_action": "Pick Up", "address": "Fictional first pickup", "passenger_name": "Fictional name"},
                None,
                {"passenger_action": "Additional Stop", "address": "Fictional second stop"},
                {"passenger_action": "Drop Off", "address": "Fictional intermediate drop-off"},
                {"passenger_action": "Drop Off", "address": ""},
            ]},
        }])

        limited = self.live(allowed=True, max_pages=1)
        with patch.object(requests.Session, "post", return_value=first_page) as portal:
            result = limited.get(TRIPS).get_json()
            self.assertFalse(result["retrieval"]["complete"])
            self.assertFalse(result["internal_remarks"]["editable"])
            self.assertEqual(self.save("Fictional note", client=limited, trip_id="fictional-0").status_code, 409)
            portal.assert_called_once()

        live = self.live(allowed=True, max_pages=2)
        with patch.object(requests.Session, "post", side_effect=[first_page, second_page]) as portal:
            result = live.get(TRIPS).get_json()
            self.assertTrue(result["retrieval"]["complete"])
            self.assertEqual(result["retrieval"]["unique_records"], 101)
            self.assertTrue(result["internal_remarks"]["editable"])
            self.assertEqual([call.kwargs["json"]["pageNumber"] for call in portal.call_args_list], [1, 2])
            self.assertEqual(self.save("Fictional note", client=live, trip_id="fictional-100").status_code, 200)
            self.assertEqual(portal.call_count, 2)
        last_trip = result["records"][-1]
        self.assertIsNone(last_trip["pax"])
        self.assertEqual(last_trip["route_details"].splitlines(), [
            "Pickup: Fictional first pickup", "Additional Stop: Fictional second stop",
            "Drop-off: Fictional intermediate drop-off", "Drop-off summary: Fictional final drop-off",
            "Vehicle: Minibus",
        ])
        self.assertNotIn("Fictional name", str(last_trip))

    def test_route_can_use_nested_stops_and_driver_car_type(self):
        live = self.live()
        reply = self.live_reply()
        reply.json.return_value["data"]["lists"][0].update({
            "first_location": "", "dropoff_location": None, "car_service_tier": " ",
            "driver_details": {"car_type": "seater_7"},
            "trip_progress": {"progress_status": [
                {"passenger_action": "Pick Up", "address": "Fictional pickup"},
                {"passenger_action": "Drop Off", "address": "Fictional drop-off"},
            ]},
        })
        with patch.object(requests.Session, "post", return_value=reply):
            trip = live.get(TRIPS).get_json()["records"][0]
        self.assertEqual(trip["vehicle_type"], "seater_7")
        self.assertEqual(trip["route_details"].splitlines(), [
            "Pickup: Fictional pickup", "Drop-off: Fictional drop-off", "Vehicle: seater_7",
        ])

    def test_route_distinguishes_summaries_from_stops_and_deduplicates_postal_codes(self):
        live = self.live()
        reply = self.live_reply()
        reply.json.return_value["data"]["lists"][0].update({
            "first_location": "Fictional Towers", "dropoff_location": "123456",
            "car_service_tier": "Standard 5 Seater",
            "driver_details": {
                "driver_name": "Fictional driver", "phone": "0000 0000", "plate_number": "DEMO-PLATE",
                "driver_group_name": "Fictional group", "car_type": "seater_7", "source_type": "private test",
            },
            "trip_progress": {"progress_status": [
                {"passenger_action": "Pick Up", "address": "5 Fictional Way, Singapore 123456"},
                {"passenger_action": "Additional Stop", "address": "6 Fictional Road"},
                {"passenger_action": "Drop Off", "address": "Singapore 123456"},
            ]},
        })
        with patch.object(requests.Session, "post", return_value=reply):
            trip = live.get(TRIPS).get_json()["records"][0]
        self.assertEqual(trip["route_details"].splitlines(), [
            "Pickup: 5 Fictional Way, Singapore 123456", "Additional Stop: 6 Fictional Road",
            "Drop-off: Singapore 123456", "Pickup summary: Fictional Towers", "Vehicle: Standard 5 Seater",
        ])
        self.assertEqual(trip["driver_phone"], "0000 0000")
        self.assertEqual(trip["driver_plate_number"], "DEMO-PLATE")
        self.assertEqual(trip["driver_group_name"], "Fictional group")
        self.assertEqual(trip["driver_car_type"], "seater_7")
        self.assertNotIn("private test", str(trip))
        self.assertIsNone(trip["pax"])

    def test_database_failures_are_safe_and_do_not_erase_notes(self):
        self.save("Fictional original")
        store = self.app.extensions["internal_remarks_store"]
        with patch.object(store, "save", side_effect=RemarksStorageError("private path")):
            response = self.save("Fictional unsaved")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private path", response.get_data(as_text=True))
        self.assertEqual(self.client.get(TRIPS).get_json()["records"][0]["internal_remark"], "Fictional original")
        with patch.object(store, "read", side_effect=RemarksStorageError):
            response = self.client.get(TRIPS)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.get_json()["internal_remarks"]["editable"])

    def test_sqlite_transaction_rolls_back_on_failure(self):
        self.save("Fictional original")
        with closing(sqlite3.connect(self.directory / "mock-remarks.sqlite3")) as db, db:
            db.execute("""CREATE TRIGGER test_abort BEFORE INSERT ON internal_remarks
                          WHEN NEW.remark = 'Fictional forced error'
                          BEGIN SELECT RAISE(ABORT, 'test only'); END""")
        response = self.client.post(NOTES, json={"date": DATE, "remarks": [
            {"trip_id": self.trip["trip_id"], "text": "Fictional changed"},
            {"trip_id": self.second["trip_id"], "text": "Fictional forced error"},
        ]})
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.client.get(TRIPS).get_json()["records"][0]["internal_remark"], "Fictional original")

    def test_database_files_and_cross_origin_writes_are_blocked(self):
        self.save("Fictional private note")
        for path in ("/mock-remarks.sqlite3", "/SCHOOL/mock-remarks.sqlite3", "/SCHOOL/backend/internal_remarks.py",
                     "/SCHOOL/mock-remarks.sqlite3-wal", "/SCHOOL/mock-remarks.sqlite3-journal"):
            self.assertEqual(self.client.get(path).status_code, 404)
        response = self.client.post(NOTES, headers={"Origin": "https://example.invalid"},
                                    json={"date": DATE, "remarks": [{"trip_id": self.trip["trip_id"], "text": ""}]})
        self.assertEqual(response.status_code, 403)
