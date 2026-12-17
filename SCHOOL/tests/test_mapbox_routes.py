import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch, Mock

import requests

from backend import create_app
from backend.mapbox_routes import MapboxBudget
from backend.routing import DrivingRoute, OneMapRouting


class TestDirections(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "usage.sqlite3"
        self.config = dict(TESTING=True, REMARKS_DIR=directory.name, MAP_PROVIDER="mapbox",
                           MAPBOX_PUBLIC_TOKEN="pk.mock.signature", MAPBOX_LEDGER=self.path,
                           MAPBOX_DIRECTIONS_TOKEN="backend-only", MAPBOX_LOADS_LIMIT="1")
        self.body = {"date": "2026-12-10", "trip_id": "DEMO-003"}
        session = patch("backend.mapbox_routes.requests.Session")
        self.get = session.start().return_value.__enter__.return_value.get
        self.addCleanup(session.stop)
        self.get.return_value.status_code = 200
        self.get.return_value.json.return_value = {"code": "Ok", "routes": [{
            "distance": 870, "duration": 126.5, "geometry": {"type": "LineString",
            "coordinates": [[103.78, 1.30], [103.779, 1.298], [103.776, 1.292]]}}]}

    def start(self, limit="5", fallback=False):
        self.config["MAPBOX_DIRECTIONS_LIMIT"] = limit
        self.one = OneMapRouting("dummy")
        self.one.drive = Mock(return_value=DrivingRoute(300, 50, [[1.30, 103.78], [1.29, 103.77]]))
        with patch.object(OneMapRouting, "from_environment", return_value=self.one):
            app = create_app(self.config, tracking_options={"mapbox_directions": True, "preview_routes": fallback})
        self.client = app.test_client()
        self.assertNotIn(b"backend-only", self.client.get("/SCHOOL/").data)
        self.client.get("/api/school/trips?date=2026-12-10")
        self.fix = self.client.post("/api/school/vehicle-location", json=self.body).json["route_fix"]

    def route(self, **kwargs):
        response = self.client.post("/api/school/vehicle-route", json={**self.body, "fix": self.fix}, **kwargs)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(b"backend-only", response.data)
        return response.json

    def test_mock_portal_multistop(self):
        self.start(fallback=True)
        route = self.route()
        self.assertEqual(route["route_source"], "mapbox")
        active = next(leg for leg in route["legs"] if leg["active"])
        self.assertTrue(active["arrival"])
        self.assertEqual(active["duration_s"], 126.5)
        self.assertEqual(active["segments"][0][1], [1.298, 103.779])
        self.assertEqual(self.get.call_count, 2)
        self.assertIn("driving-traffic/103.776000,1.292000;103.791000,1.315000;103.808000,1.325000",
                      self.get.call_args.args[0])
        self.one.drive.assert_not_called()
        self.route(headers={"X-Tracking-Map": "leaflet"})
        self.one.drive.assert_called()
        self.assertEqual(self.get.call_count, 2)

    def test_timeout_charged_once_and_persistent_caps(self):
        self.start("1", True)
        self.get.side_effect = requests.Timeout("backend-only")
        url = "/api/school/vehicle-map-load"
        self.assertTrue(self.client.post(url, json=self.body).json["allowed"])
        self.assertIn("OneMap", self.route()["provider"])
        self.start("1", True)
        self.assertFalse(self.client.post(url, json=self.body).json["allowed"])
        self.assertIn("budget", self.route()["warnings"][0])
        self.assertEqual(self.get.call_count, 1)

    def test_no_budget_or_bad_geometry(self):
        self.start("0")
        self.assertEqual(self.route()["legs"], [])
        self.get.assert_not_called()
        self.start()
        self.get.return_value.json.return_value = {"code": "NoRoute"}
        self.assertEqual(self.route()["legs"], [])

    def test_concurrent_limit_rollover_and_database_failure(self):
        budget = MapboxBudget(self.path, lambda key: "3")
        with ThreadPoolExecutor(6) as pool:
            self.assertEqual(sum(pool.map(budget.reserve, ["directions"] * 12)), 3)
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE usage SET day='2000-01-01'")
        db.close()
        self.assertTrue(budget.reserve("directions"))
        self.assertFalse(MapboxBudget(self.path.parent, lambda key: "4").reserve("loads"))
