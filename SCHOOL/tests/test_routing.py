"""Fictional tests for OneMap adapters and tracking route authorization."""

from datetime import date, datetime, timezone
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from SCHOOL.backend import create_app
from SCHOOL.backend.daily_trips import ordered_route_stops, routing_address
from SCHOOL.backend.live_trips import LiveTripScope
from SCHOOL.backend.routing import (
    FictionalRouting, OneMapRouting, RoutingUnavailable, decode_geometry, journey_phase, plan_route,
)

DATE = "2026-12-10"
TRIPS = f"/api/school/trips?date={DATE}"
ROUTE = "/api/school/vehicle-route"
GPS = "/api/school/vehicle-location"
NOW = datetime(2026, 12, 10, 1, tzinfo=timezone.utc)


class RoutingTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.client = create_app({"TESTING": True, "REMARKS_DIR": directory.name},
                                 tracking_options={"legacy_mock": True}).test_client()

    def test_search_prefers_exact_postal_and_caches_stop(self):
        provider = OneMapRouting("fictional-token")
        with patch.object(provider, "get_json", return_value={
            "totalNumPages": 1, "found": 2, "results": [
                {"POSTAL": "999998", "LATITUDE": "1.30", "LONGITUDE": "103.88"},
                {"POSTAL": "999999", "LATITUDE": "1.25", "LONGITUDE": "103.76"},
            ],
        }) as lookup:
            for _ in range(2):
                self.assertEqual(provider.geocode("Fictional building, Singapore 999999"), (1.25, 103.76))
        lookup.assert_called_once()
        self.assertEqual(lookup.call_args.args[1]["searchVal"], "999999")

    def test_geocoding_rejects_ambiguous_and_invalid_addresses(self):
        provider = OneMapRouting("fictional-token")
        first = {"POSTAL": "999999", "LATITUDE": "1.3", "LONGITUDE": "103.76"}
        with patch.object(provider, "get_json", return_value={
            "totalNumPages": 1, "found": 2, "results": [first, {**first, "LATITUDE": "1.4"}],
        }) as lookup:
            with self.assertRaisesRegex(RoutingUnavailable, "ambiguous"):
                provider.geocode("Singapore 999999")
            with self.assertRaises(RoutingUnavailable):
                provider.geocode("999999 and 999998")
            lookup.assert_called_once()

    def test_structured_address_requires_exact_match(self):
        provider = OneMapRouting("fictional-token")
        with patch.object(provider, "get_json", return_value={
            "totalNumPages": 1, "found": 1, "results": [{
                "ADDRESS": "12 FICTIONAL ROAD SINGAPORE 999999", "LATITUDE": "1.25", "LONGITUDE": "103.76",
            }],
        }):
            self.assertEqual(provider.geocode("12 Fictional Rd"), (1.25, 103.76))
            with self.assertRaisesRegex(RoutingUnavailable, "No exact"):
                provider.geocode("13 Fictional Rd")

    def test_route_geometry_and_provider_estimates(self):
        # A small encoded line generated from two fictional Singapore points.
        geometry = "_rmG_a{xR??"
        points = decode_geometry(geometry)
        self.assertEqual(len(points), 2)
        provider = OneMapRouting("fictional-token")
        with patch.object(provider, "get_json", return_value={
            "status": 0, "route_summary": {"total_distance": 2750, "total_time": 420}, "route_geometry": geometry,
        }) as get:
            result = provider.drive((1.25, 103.76), (1.30, 103.79))
        self.assertEqual((result.distance_m, result.duration_s, result.points), (2750, 420, points))
        self.assertEqual(get.call_args.args[1], {"start": "1.25,103.76", "end": "1.3,103.79", "routeType": "drive"})
        with self.assertRaises(RoutingUnavailable):
            decode_geometry("~~")

    def test_phase_controls_active_eta_and_estimates(self):
        args = {"pickup": "Juniper Court", "dropoff": "Cedarbridge Academy Gate A",
                "vehicle": (1.25, 103.75), "now": NOW}
        for phase, key in (("pickup", "vehicle_pickup"), ("dropoff", "vehicle_dropoff")):
            result = plan_route(FictionalRouting(), phase=phase, **args)
            active, = [leg for leg in result["legs"] if leg["active"]]
            self.assertEqual(active["kind"], key)
            self.assertEqual(active["arrival"], "2026-12-10T01:09:00+00:00")
        unknown = plan_route(FictionalRouting(), phase="unknown", **args)
        self.assertEqual(len(unknown["legs"]), 3)
        self.assertTrue(all(leg["arrival"] is None for leg in unknown["legs"]))
        self.assertEqual({leg["kind"] for leg in unknown["legs"] if leg["scenario_arrival"]},
                         {"vehicle_pickup", "vehicle_dropoff"})
        for status in ("Complete", "TRIP_STATUS_CANCELLED", "Void"):
            self.assertEqual(journey_phase(status, "yes", DATE, DATE), "inactive")
        self.assertEqual(journey_phase("Pending", "no", DATE, "2026-12-11"), "inactive")
        self.assertEqual(journey_phase("In Progress", None, DATE, DATE), "unknown")
        with patch.object(FictionalRouting, "drive", side_effect=AssertionError) as drive:
            result = plan_route(FictionalRouting(), phase="inactive", **args)
        self.assertFalse(result["legs"])
        drive.assert_not_called()

    def test_route_failure_and_missing_gps_keep_markers_only_or_reference_leg(self):
        provider = FictionalRouting()
        args = {"pickup": "Juniper Court", "dropoff": "Cedarbridge Academy Gate A", "phase": "pickup"}
        with patch.object(provider, "drive", side_effect=RoutingUnavailable("No driving route.")):
            failed = plan_route(provider, vehicle=(1.25, 103.75), **args)
        self.assertEqual(len(failed["stops"]), 2)
        self.assertFalse(failed["legs"])
        self.assertIn("No driving route.", failed["warnings"])
        missing = plan_route(provider, vehicle=None, **args)
        self.assertTrue(all(not leg["active"] for leg in missing["legs"]))

    def test_route_stop_prefers_one_explicit_endpoint_and_rejects_ambiguity(self):
        record = {"trip_progress": {"progress_status": [
            {"passenger_action": "Pick Up", "address": "12 Fictional Road"},
            {"passenger_action": "Drop Off", "address": "14 Fictional Road"},
        ]}}
        stops = list(ordered_route_stops(record))
        self.assertEqual(routing_address(stops, "Pickup", "Fictional Towers"), "12 Fictional Road")
        self.assertIsNone(routing_address(stops + [("Pickup", "13 Fictional Road")], "Pickup", "Fictional Towers"))
        self.assertEqual(routing_address([], "Pickup", "Fictional Towers"), "Fictional Towers")

    def test_signed_fix_cannot_be_forged_or_reused_across_trips(self):
        self.client.get(TRIPS)
        request = {"date": DATE, "trip_id": "DEMO-003"}
        fix = self.client.post(GPS, json=request).get_json()["route_fix"]
        result = self.client.post(ROUTE, json={**request, "fix": fix})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.headers["Cache-Control"], "no-store")
        self.assertEqual(result.get_json()["phase"], "pickup")
        self.assertEqual(self.client.post(ROUTE, json={**request, "fix": None}).status_code, 403)
        self.assertEqual(self.client.post(ROUTE, json={**request, "fix": "tampered"}).status_code, 409)
        self.assertEqual(self.client.post(ROUTE, json={**request, "trip_id": "DEMO-004", "fix": fix}).status_code, 403)
        self.client.get(TRIPS)
        self.assertEqual(self.client.post(ROUTE, json={**request, "fix": fix}).status_code, 403)

    def test_stale_gps_and_completed_trip_never_get_active_eta(self):
        self.client.get(TRIPS)
        for trip_id in ("DEMO-004", "DEMO-006"):
            request = {"date": DATE, "trip_id": trip_id}
            gps = self.client.post(GPS, json=request).get_json()
            route = self.client.post(ROUTE, json={**request, "fix": gps["route_fix"]})
            self.assertEqual(route.status_code, 200)
            self.assertTrue(all(not leg["active"] for leg in route.get_json()["legs"]))

    def test_live_defaults_do_not_load_onemap_or_allow_routing(self):
        scope = LiveTripScope(date.fromisoformat(DATE), 100, 1, True)
        schedule = {"retrieval": {"complete": True}, "records": [{"trip_id": "fictional", "driver_plate_number": "DEMO-PLATE"}]}
        with patch("SCHOOL.backend.make_live_reader", return_value=lambda _: (schedule, 200)), \
                patch("SCHOOL.backend.vehicle_tracking.load_cartrack_settings", return_value=("fictional", None)), \
                patch.object(OneMapRouting, "from_environment", side_effect=AssertionError) as external:
            client = create_app(live_scope=scope, cartrack_checks_per_minute=30).test_client()
            payload = client.get(TRIPS).get_json()["vehicle_tracking"]
            self.assertFalse(payload["routing_enabled"])
            self.assertFalse(payload["street_tiles"])
            self.assertEqual(client.post(ROUTE, json={"date": DATE, "trip_id": "fictional", "fix": None}).status_code, 403)
        external.assert_not_called()

    def test_concurrent_tracking_requests_are_blocked(self):
        self.client.get(TRIPS)
        tracking = self.client.application.extensions["vehicle_tracking"]
        with tracking.request_slot(date.fromisoformat(DATE), "DEMO-003"):
            self.assertEqual(self.client.post(GPS, json={"date": DATE, "trip_id": "DEMO-003"}).status_code, 409)
