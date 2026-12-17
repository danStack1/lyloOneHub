"""Exercise cross-date remarks using fictional School Trips schedules."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from SCHOOL.backend import create_app
from SCHOOL.backend.internal_remarks import shared_remark_key


class SharedRemarksTests(TestCase):
    december = "2026-12-10"
    january = "2027-01-04"
    first = "DEMO-005"
    second = "DEMO-030"
    notes = "/api/school/internal-remarks"

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.config = {"TESTING": True, "REMARKS_DIR": Path(directory.name)}
        self.app = create_app(self.config)
        self.client = self.app.test_client()

    def schedule(self, day, client=None):
        response = (client or self.client).get(f"/api/school/trips?date={day}")
        self.assertEqual(response.status_code, 200)
        return {trip["trip_id"]: trip for trip in response.get_json()["records"]}

    def save(self, *edits):
        return self.client.post(self.notes, json={"remarks": [
            {"date": day, "trip_id": trip, "text": text} for day, trip, text in edits
        ]})

    def test_note_follows_project_across_months_and_restart(self):
        before = self.schedule(self.december)
        self.assertEqual(self.save((self.december, self.first, "Fictional shared note")).status_code, 200)
        fresh = create_app(self.config).test_client()
        after = self.schedule(self.january, fresh)
        self.assertEqual(after[self.second]["internal_remark"], "Fictional shared note")
        self.assertEqual(before[self.first]["remark_key"], after[self.second]["remark_key"])
        self.assertEqual(self.schedule(self.december)["DEMO-003"]["internal_remark"], "")

    def test_batch_saves_per_date_and_rejects_duplicate_shared_note(self):
        self.schedule(self.december)
        january = self.schedule(self.january)
        self.assertIn(self.second, january)
        self.assertEqual(self.save(
            (self.december, self.first, "First edit"), (self.january, self.second, "Conflicting edit"),
        ).status_code, 400)
        self.assertEqual(self.schedule(self.january)[self.second]["internal_remark"], "")
        self.assertEqual(self.save(
            (self.december, "DEMO-003", "Trip note"), (self.january, self.second, "Project note"),
        ).get_json(), {"saved": 2})
        self.assertEqual(self.schedule(self.december)["DEMO-003"]["internal_remark"], "Trip note")
        self.assertEqual(self.schedule(self.december)[self.first]["internal_remark"], "Project note")

    def test_existing_trip_note_remains_available_until_shared_note_is_set(self):
        store = self.app.extensions["internal_remarks_store"]
        store.save(self.december, {self.first: "Existing note"})
        self.assertEqual(self.schedule(self.december)[self.first]["internal_remark"], "Existing note")
        self.assertEqual(self.save((self.december, self.first, "Shared note")).status_code, 200)
        self.schedule(self.january)
        self.assertEqual(self.save((self.january, self.second, "")).status_code, 200)
        self.assertEqual(self.schedule(self.december)[self.first]["internal_remark"], "")

    def test_customer_identity_requires_an_id_and_project_takes_priority(self):
        record = {"customer_details": {"name": "Fictional Name"}}
        self.assertIsNone(shared_remark_key(record))
        customer = shared_remark_key({**record, "customer_id": "fictional-id"})
        self.assertEqual(customer, shared_remark_key({"customer_details": {"id": "fictional-id"}}))
        self.assertNotEqual(customer, shared_remark_key({**record, "customer_id": "another-id"}))
        self.assertTrue(shared_remark_key({**record, "customer_id": "fictional-id", "project_id": "fictional-id"}).startswith("project:"))
