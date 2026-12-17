"""Fictional Trip Details tracking and shared request-budget coverage."""

from contextlib import redirect_stderr
from datetime import date, datetime, timedelta
from io import StringIO
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from SCHOOL.backend import create_app
from SCHOOL.backend.__main__ import main
from SCHOOL.backend.live_trips import LiveTripScope
from SCHOOL.backend.portal_tracking import mock_tracking_details, portal_snapshot
from SCHOOL.backend.routing import FictionalRouting, SINGAPORE_TIME
from SCHOOL.backend.trip_details import PaxError


TRIPS = "/api/school/trips"
POSITION = "/api/school/vehicle-location"
ROUTE = "/api/school/vehicle-route"
PAX = "/api/school/trip-pax"
MOCK_DATE = "2026-12-10"


def details(trip_id="trip-1", *, latitude="1.31", longitude="103.78", status="TRIP_STATUS_IN_PROGRESS"):
    return {"code": 0, "data": {"id": trip_id, "trip_status": status, "is_picked_up": True,
            "updated_at": "2026-12-10T01:02:03+00:00",
            "trip_route_detail": {
                "driver_location": {"latitude": latitude, "longitude": longitude},
                "distance": "12.3", "eta_trip_duration": "28", "pickup_time": "07:10", "dropoff_time": "07:40",
                "additional_info": [{"name": "Passengers", "value": "3"}],
            }}}


class PortalTrackingTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.config = {"TESTING": True, "REMARKS_DIR": directory.name}

    def live_client(self, day, reader, *, pax=True, cap=None):
        scope = LiveTripScope(day, 100, 1, True)
        records = [
            {"trip_id": "trip-1", "business_vertical": "school", "trip_status": "TRIP_STATUS_IN_PROGRESS", "pax": None},
            {"trip_id": "trip-2", "business_vertical": "school", "trip_status": "Complete", "pax": None},
            {"trip_id": "trip-3", "business_vertical": "tourism", "trip_status": "Driver Assigned", "pax": None},
        ]
        schedule = {"mode": "live", "date": day.isoformat(), "retrieval": {"complete": True}, "records": records}
        with patch("SCHOOL.backend.make_live_reader", return_value=lambda _: (schedule, 200)), \
                patch("SCHOOL.backend.passenger_counts.make_details_reader", return_value=reader) as factory:
            client = create_app(self.config, live_scope=scope, tracking_options={"portal": True},
                                pax_options={"live": pax, "max_requests": cap}).test_client()
        factory.assert_called_once_with(raw=True)
        return client

    def test_mock_portal_markers_use_sequence_and_skip_geocoding_with_coordinates(self):
        client = create_app(self.config).test_client()
        result = client.get(TRIPS, query_string={"date": MOCK_DATE}).get_json()["vehicle_tracking"]
        self.assertEqual(result["source"], "school_portal")
        self.assertTrue({"DEMO-003", "DEMO-004", "DEMO-005", "DEMO-008"} <= set(result["eligible_trip_ids"]))
        body = {"date": MOCK_DATE, "trip_id": "DEMO-003"}
        with patch("SCHOOL.backend.vehicle_tracking.retrieve_mock", side_effect=AssertionError) as cartrack, \
                patch.object(FictionalRouting, "geocode", side_effect=AssertionError) as geocode:
            response = client.post(POSITION, json=body)
            position = response.get_json()
            self.assertIn("fetched_at", position)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertEqual(position["phase"], "pickup")
            self.assertEqual(position["portal_stops"]["pickup"], [1.292, 103.776])
            self.assertEqual(position["portal_stops"]["dropoff"], [1.325, 103.808])
            self.assertEqual(position["portal_stops"]["via"][0]["sequence"], 2)
            self.assertEqual([node["role"] for node in position["nodes"]], ["pickup", "pickup", "dropoff"])
            self.assertEqual(position["nodes"][0]["name"], "Fictional Juniper Court")
            self.assertEqual(position["nodes"][1]["address"], "Fictional Oak Road community entrance")
            self.assertEqual(position["nodes"][2]["scheduled"], "07:30")
            route = client.post(ROUTE, json={**body, "fix": position["route_fix"]}).get_json()
            itinerary = next(leg for leg in route["legs"] if leg["kind"] == "pickup_dropoff")
            self.assertEqual(itinerary["duration_s"], 1080)
            self.assertEqual(itinerary["segments"], [])
        cartrack.assert_not_called()
        geocode.assert_not_called()

    def test_one_map_preview_routes_each_stop_from_the_driver_without_bridging_lanes(self):
        from SCHOOL.backend.routing import DrivingRoute, OneMapRouting

        provider = OneMapRouting("fictional-token")
        provider.drive = Mock(side_effect=[
            DrivingRoute(130, 25, [[1.30, 103.78], [1.292, 103.776]]),
            DrivingRoute(220, 65, [[1.292, 103.776], [1.3151, 103.791]]),
            DrivingRoute(330, 95, [[1.3152, 103.791], [1.325, 103.808]]),
        ])
        with patch.object(OneMapRouting, "from_environment", return_value=provider):
            client = create_app(self.config, tracking_options={"preview_routes": True}).test_client()
        schedule = client.get(TRIPS, query_string={"date": MOCK_DATE}).get_json()
        self.assertTrue(schedule["vehicle_tracking"]["street_tiles"])
        body = {"date": MOCK_DATE, "trip_id": "DEMO-003"}
        position = client.post(POSITION, json=body).get_json()
        route = client.post(ROUTE, json={**body, "fix": position["route_fix"]}).get_json()
        active, itinerary = route["legs"]
        self.assertTrue(active["active"])
        self.assertEqual(active["duration_s"], 25)
        driver = position["coordinates"]
        self.assertEqual(provider.drive.call_args_list[0].args[0], [driver["latitude"], driver["longitude"]])
        self.assertEqual(provider.drive.call_args_list[1].args[1], [1.315, 103.791])
        self.assertEqual(len(itinerary["segments"]), 2)
        self.assertEqual(itinerary["distance_m"], 550)

    def test_node_labels_omit_known_passenger_names(self):
        document = details()
        route = document["data"]["trip_route_detail"]
        route["trip_node_details"] = [
            {"name": "Pickup for Fictional Passenger", "address": "Fictional Oak Road",
             "current_sequence": "1", "passenger_action": "Pick Up"},
            {"name": "Fictional School", "current_sequence": 2, "passenger_action": "Drop Off"},
        ]
        snapshot = portal_snapshot(document, "trip-1", customer_name="Fictional Passenger")
        first, second = snapshot["stops"]
        self.assertIsNone(first["name"])
        self.assertEqual(first["address"], "Fictional Oak Road")
        self.assertEqual(second["name"], "Fictional School")
        self.assertEqual(snapshot["pax"], 3)

    def test_parse_invalid_or_missing_coordinates_and_unconfirmed_metadata(self):
        for lat, lon in [(0, 0), ("0", "0.000"), ("", ""), (None, 103.78), ("nan", 103.78), (91, 103.78), (True, 103.78), (1, 181)]:
            with self.subTest(lat=lat, lon=lon):
                self.assertIsNone(portal_snapshot(details(latitude=lat, longitude=lon), "trip-1")["point"])
        point = portal_snapshot(details(), "trip-1")
        self.assertEqual(point["point"], (1.31, 103.78))
        self.assertEqual(point["distance"], "12.3")
        self.assertEqual(point["estimated_duration"], "28")
        self.assertIsNone(portal_snapshot({"code": 0, "data": {}}, "trip-1")["point"])
        for invalid in ({"code": 1, "data": {}}, {"code": 0, "data": []}, details("other")):
            with self.assertRaises(PaxError):
                portal_snapshot(invalid, "trip-1")

    def test_tracking_fetches_new_locations_and_reuses_pax_under_the_same_budget(self):
        day = datetime.now(SINGAPORE_TIME).date()
        reader = Mock(side_effect=[details(latitude="1.31"), details(latitude="1.32")])
        client = self.live_client(day, reader, cap=2)
        schedule = client.get(TRIPS, query_string={"date": day.isoformat()}).get_json()
        self.assertEqual(schedule["vehicle_tracking"]["eligible_trip_ids"], ["trip-1", "trip-2"])
        body = {"date": day.isoformat(), "trip_id": "trip-1"}
        first = client.post(POSITION, json=body).get_json()
        self.assertEqual(first["coordinates"]["latitude"], 1.31)
        self.assertIsNone(first["gps_updated"])
        self.assertEqual(first["freshness"], "unknown")
        self.assertEqual(first["phase"], "unknown")
        self.assertNotIn("updated_at", first)
        self.assertNotIn("speed_kmh", first)
        pax = client.post(PAX, json={**body, "schedule": schedule["passenger_counts"]["schedule"]})
        self.assertEqual(pax.get_json(), {"pax": 3})
        second = client.post(POSITION, json=body).get_json()
        self.assertEqual(second["coordinates"]["latitude"], 1.32)
        self.assertEqual(client.post(POSITION, json=body).status_code, 429)
        self.assertEqual(reader.call_count, 2)

    def test_finished_trips_report_latest_location_without_active_eta_or_cartrack(self):
        day = datetime.now(SINGAPORE_TIME).date()
        upstream = Mock(side_effect=[
            details("trip-2", status="TRIP_STATUS_COMPLETED"),
            details("trip-2", status="TRIP_STATUS_COMPLETED", latitude="1.32"),
            PaxError("Fictional disconnect"),
        ])
        client = self.live_client(day, upstream, pax=False)
        body = {"date": day.isoformat(), "trip_id": "trip-2"}
        with patch("SCHOOL.backend.vehicle_tracking.retrieve_fleet_vehicle", side_effect=AssertionError) as cartrack:
            client.get(TRIPS, query_string={"date": day.isoformat()})
            first = client.post(POSITION, json=body).get_json()
            self.assertFalse(first["active"])
            self.assertEqual(first["coordinates"]["latitude"], 1.31)
            self.assertEqual(first["phase"], "inactive")
            self.assertIsNone(first["gps_updated"])
            self.assertIsNone(first["route_fix"])
            second = client.post(POSITION, json=body).get_json()
            self.assertEqual(second["coordinates"]["latitude"], 1.32)
            self.assertIsNone(second["route_fix"])
            self.assertEqual(client.post(POSITION, json=body).status_code, 502)
            self.assertEqual(client.post(POSITION, json={**body, "trip_id": "trip-3"}).status_code, 403)
            self.assertEqual(client.post(POSITION, json=body, headers={"Origin": "https://example.invalid"}).status_code, 403)
        cartrack.assert_not_called()

    def test_block_historical_trips_even_in_approved_date_scope(self):
        day = datetime.now(SINGAPORE_TIME).date() - timedelta(days=1)
        reader = Mock()
        client = self.live_client(day, reader)
        client.get(TRIPS, query_string={"date": day.isoformat()})
        self.assertEqual(client.post(POSITION, json={"date": day.isoformat(), "trip_id": "trip-1"}).status_code, 403)
        reader.assert_not_called()

    def test_missing_coordinates_preserve_stop_markers_and_expire_previous_fix(self):
        client = create_app(self.config).test_client()
        client.get(TRIPS, query_string={"date": MOCK_DATE})
        body = {"date": MOCK_DATE, "trip_id": "DEMO-003"}
        first = client.post(POSITION, json=body).get_json()
        document = mock_tracking_details(body["trip_id"])
        document["data"]["trip_route_detail"]["driver_location"] = None
        with patch("SCHOOL.backend.vehicle_tracking.mock_tracking_details", return_value=document):
            second = client.post(POSITION, json=body).get_json()
        self.assertIsNone(second["coordinates"])
        self.assertTrue(second["portal_stops"]["pickup"])
        self.assertEqual(client.post(ROUTE, json={**body, "fix": first["route_fix"]}).status_code, 409)
        route = client.post(ROUTE, json={**body, "fix": second["route_fix"]}).get_json()
        self.assertTrue(all(not leg["active"] for leg in route["legs"]))

    def test_live_startup_is_explicit_and_sources_are_mutually_exclusive(self):
        with patch("SCHOOL.backend.__main__.create_app") as factory, redirect_stderr(StringIO()):
            for args in (["--live-portal-tracking"], ["--live", "--live-portal-tracking"],
                         ["--live", "--live-portal-tracking", "--confirm-pax-authorized", "--live-cartrack"]):
                with self.assertRaises(SystemExit):
                    main(args)
            factory.assert_not_called()
            main(["--live", "--live-portal-tracking", "--confirm-pax-authorized", "--live-pax",
                  "--live-onemap", "--confirm-onemap-data-transfer"])
        self.assertTrue(factory.call_args.kwargs["tracking_options"]["portal"])
        self.assertIsNone(factory.call_args.kwargs["cartrack_checks_per_minute"])
