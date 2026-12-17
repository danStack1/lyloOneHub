"""Network-free multi-dashboard checks using the fictional deployment."""
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest import TestCase
from unittest.mock import patch

from SCHOOL.backend.deploy import deployment_app, main

DAY = "2026-12-10"
NEXT = "2027-01-04"
API = "/api/school/"
NOTES = API + "internal-remarks"


def together(first, second):
    gate = Barrier(2, timeout=5)

    def run(action):
        gate.wait()
        return action()

    with ThreadPoolExecutor(max_workers=2) as pool:
        return list(pool.map(run, [first, second]))


def schedule(client, day=DAY, **options):
    response = client.get(API + "trips?date=" + day, **options)
    assert response.status_code == 200
    return response.get_json()


def edit(trip, text, day=DAY, version="0"):
    return dict(date=day, trip_id=trip, text=text, version=version)


def save(client, *edits, **options):
    return client.post(NOTES, json={"remarks": list(edits)}, **options)


class DeploymentTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = tmp.name
        self.app = deployment_app("127.0.0.1", directory=tmp.name)
        self.a, self.b = self.app.test_client(), self.app.test_client()

    @patch("SCHOOL.backend.deploy.serve")
    def test_waitress_defaults(self, serve):
        main([])
        self.assertFalse(serve.call_args.args[0].debug)
        self.assertEqual(serve.call_args.kwargs["host"], "127.0.0.1")
        self.assertEqual(serve.call_args.kwargs["port"], 8080)
        self.assertFalse(serve.call_args.kwargs["expose_tracebacks"])

    def test_private_host_mock_only(self):
        app = deployment_app("10.1.2.3", directory=self.directory)
        client = app.test_client()
        self.assertEqual(client.get("/api/health", base_url="http://10.1.2.3:8080",
                         headers={"X-Forwarded-Host": "external.example"}).json["mode"], "mock")
        self.assertNotIn("daily_live_scope", app.extensions)
        self.assertEqual(client.get("/api/health").status_code, 400)
        for host in ("0.0.0.0", "8.8.8.8"):
            with self.assertRaises(ValueError):
                deployment_app(host)
        with self.assertRaises(ValueError):
            deployment_app("10.1.2.3", "hub.example")

    def test_https_proxy_origin_and_cookie(self):
        client = deployment_app("127.0.0.1", "hub.example", self.directory).test_client()
        origin = "https://hub.example"
        response = client.get(API + "trips?date=" + DAY, base_url=origin)
        for flag in ("Secure", "HttpOnly", "SameSite=Lax"):
            self.assertIn(flag, response.headers["Set-Cookie"])
        for source, status in (("https://other.example", 403), (origin, 200)):
            self.assertEqual(save(client, edit("DEMO-003", "Demo"), base_url=origin,
                                  headers={"Origin": source}).status_code, status)

    def test_parallel_dates_and_shared_project_conflict(self):
        together(lambda: schedule(self.a), lambda: schedule(self.b, NEXT))
        results = together(lambda: save(self.a, edit("DEMO-005", "One")),
                           lambda: save(self.b, edit("DEMO-030", "Two", NEXT)))
        self.assertCountEqual([r.status_code for r in results], [200, 409])
        for client, day, trip in ((self.a, DAY, "DEMO-005"), (self.b, NEXT, "DEMO-030")):
            row = next(t for t in schedule(client, day)["records"] if t["trip_id"] == trip)
            self.assertEqual(row["internal_remark"], "One" if results[0].status_code == 200 else "Two")

    def test_concurrent_trip_writes(self):
        together(lambda: schedule(self.a), lambda: schedule(self.b))
        results = together(lambda: save(self.a, edit("DEMO-003", "One")),
                           lambda: save(self.b, edit("DEMO-003", "Two")))
        self.assertCountEqual([r.status_code for r in results], [200, 409])
        together(lambda: schedule(self.a), lambda: schedule(self.b))
        results = together(lambda: save(self.a, edit("DEMO-004", "Three")),
                           lambda: save(self.b, edit("DEMO-005", "Four")))
        self.assertEqual([r.status_code for r in results], [200, 200])

    def test_clear_and_stale_batch_is_atomic(self):
        schedule(self.a)
        schedule(self.b)
        version = save(self.a, edit("DEMO-003", "Demo")).json["versions"][0]
        self.assertEqual(save(self.a, edit("DEMO-003", "", version=version)).status_code, 200)
        self.assertEqual(save(self.b, edit("DEMO-004", "Other"), edit("DEMO-003", "Old")).status_code, 409)
        self.assertFalse(any(t["internal_remark"] for t in schedule(self.b)["records"]))

    def test_same_day_tracking_and_pax_survive_another_browser(self):
        token = schedule(self.a)["passenger_counts"]["schedule"]
        body = dict(date=DAY, trip_id="DEMO-003")
        fix = self.a.post(API + "vehicle-location", json=body).json["route_fix"]
        schedule(self.b)
        for client, status in [(self.b, 403), (self.a, 200)]:
            route = client.post(API + "vehicle-route", json=dict(body, fix=fix))
            self.assertEqual(route.status_code, status)
        result = self.a.post(API + "trip-pax", json=dict(date=DAY, trip_id="DEMO-004", schedule=token))
        self.assertEqual(result.json, {"pax": 4})

    def test_tabs_do_not_share_schedule_authorisation(self):
        first = {"X-School-Dashboard": "a" * 32}
        second = {"X-School-Dashboard": "b" * 32}
        schedule(self.a, headers=first)
        self.assertEqual(save(self.a, edit("DEMO-003", "Demo"), headers=second).status_code, 409)
        self.assertEqual(save(self.a, edit("DEMO-003", "Demo"), headers=first).status_code, 200)
