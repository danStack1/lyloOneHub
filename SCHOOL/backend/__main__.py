"""Start School Operations on this computer only."""

import argparse
from datetime import date

from .cartrack import CartrackError
from .portal_api import ConnectionTestError, trip_date
from .trip_pagination import SUPPORTED_PAGE_SIZES

from . import create_app
from .live_trips import LiveTripScope, WEB_MAX_PAGES
from .passenger_counts import DEFAULT_PAX_REQUESTS_PER_MINUTE
from .vehicle_tracking import DEFAULT_TRACKING_RATE
from .routing import RoutingUnavailable
from .trip_details import PaxError


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Use the approved live portal endpoint.")
    parser.add_argument("--confirm-authorized", action="store_true", help="Legacy confirmation flag for existing live commands.")
    parser.add_argument("--date", type=trip_date, help="The single approved date for live testing.")
    parser.add_argument("--start-date", type=trip_date, help="First approved date of an inclusive live range.")
    parser.add_argument("--end-date", type=trip_date, help="Last approved date of an inclusive live range.")
    parser.add_argument("--confirm-live-remarks-storage", action="store_true",
                        help="Confirm company approval to store live operational notes on this computer.")
    parser.add_argument("--page-size", type=int, choices=SUPPORTED_PAGE_SIZES, help="Live portal page size (default 100).")
    parser.add_argument("--max-pages", type=int, choices=range(1, WEB_MAX_PAGES + 1), help="Maximum portal requests per retrieval (default 1).")
    parser.add_argument("--live-portal-tracking", action="store_true", help="Use School Portal Trip Details for active-trip tracking.")
    parser.add_argument("--live-cartrack", action="store_true", help="Explicitly select the legacy Cartrack source instead.")
    parser.add_argument("--confirm-cartrack-authorized", action="store_true",
                        help="Legacy confirmation flag for existing Cartrack commands.")
    parser.add_argument("--cartrack-max-checks", type=int,
                        help="Optional cap for a deliberately limited test session (1 to 60).")
    parser.add_argument("--cartrack-checks-per-minute", type=int,
                        help=f"Live checks per rolling minute (1 to 60, default {DEFAULT_TRACKING_RATE}).")
    parser.add_argument("--mapbox-preview-routes", action="store_true", help="Request Mapbox routes for fictional trips.")
    parser.add_argument("--live-mapbox", action="store_true", help="Allow sending live portal coordinates to Mapbox Directions.")
    parser.add_argument("--live-onemap", action="store_true", help="Enable external OneMap Search, Routing and map tiles.")
    parser.add_argument("--confirm-onemap-data-transfer", action="store_true",
                        help="Confirm company approval to share the necessary route data with OneMap.")
    parser.add_argument("--onemap-preview-routes", action="store_true",
                        help="Use OneMap streets and routing with fictional trips only.")
    parser.add_argument("--onemap-preview", action="store_true", help="Show OneMap street tiles for fictional trips only.")
    parser.add_argument("--verified-pickup-flag", action="store_true",
                        help="Enable phase selection only once the portal owner has verified is_picked_up semantics.")
    parser.add_argument("--tracking-refresh-seconds", type=int, default=30, help="Driver location refresh interval.")
    parser.add_argument("--route-refresh-seconds", type=int, default=90, help="Driving route and ETA refresh interval.")
    parser.add_argument("--live-pax", action="store_true", help="Enable authorised Trip Details GET requests.")
    parser.add_argument("--confirm-pax-authorized", action="store_true",
                        help="Confirm permission for Trip Details and verified list-to-detail ID mapping.")
    parser.add_argument("--pax-max-requests", type=int, help="Optional total Trip Details request cap per server run.")
    parser.add_argument("--pax-requests-per-minute", type=int,
                        help=f"Trip Details requests per rolling minute (default {DEFAULT_PAX_REQUESTS_PER_MINUTE}).")
    parser.add_argument("--pax-concurrency", type=int, choices=range(1, 5), default=2,
                        help="Parallel Pax requests, between 1 and 4.")
    parser.add_argument("--auto-pax", action="store_true", help="Start Pax loading after each complete daily retrieval.")
    args = parser.parse_args(argv)

    live_scope = None
    scope_values = (args.date, args.start_date, args.end_date, args.page_size, args.max_pages)
    if args.live:
        if not (args.date or args.start_date or args.end_date):
            start, end = None, None
        elif args.date and not (args.start_date or args.end_date):
            start, end = args.date, None
        elif not args.date and args.start_date and args.end_date and args.start_date <= args.end_date:
            start, end = args.start_date, args.end_date
        else:
            parser.error("Use --date or an ordered --start-date and --end-date pair.")
        live_scope = LiveTripScope(
            date.fromisoformat(start) if start else None, args.page_size or 100, args.max_pages or 1, True,
            approved_end_date=date.fromisoformat(end) if end else None,
            remarks_authorized=args.confirm_live_remarks_storage,
        )
    elif args.confirm_authorized or args.confirm_live_remarks_storage or any(value is not None for value in scope_values):
        parser.error("Live scope options require --live.")

    tracking_options = (args.confirm_cartrack_authorized or args.cartrack_max_checks is not None
                        or args.cartrack_checks_per_minute is not None)
    if args.live_cartrack:
        if not live_scope:
            parser.error("Live Cartrack requires --live.")
        if args.cartrack_max_checks is not None and not 1 <= args.cartrack_max_checks <= 60:
            parser.error("Use --cartrack-max-checks between 1 and 60.")
        if args.cartrack_checks_per_minute is not None and not 1 <= args.cartrack_checks_per_minute <= 60:
            parser.error("Use --cartrack-checks-per-minute between 1 and 60.")
    elif tracking_options:
        parser.error("Cartrack approval and limits require --live-cartrack.")

    if args.live_cartrack and args.live_portal_tracking:
        parser.error("Select one live tracking source.")
    if args.live_portal_tracking and (not live_scope or not args.confirm_pax_authorized):
        parser.error("Live School Portal tracking requires --live and --confirm-pax-authorized.")
    if args.live_onemap != args.confirm_onemap_data_transfer or (
        args.live_onemap and not (args.live_cartrack or args.live_portal_tracking)
    ):
        parser.error("Live OneMap requires a live tracking source and --confirm-onemap-data-transfer.")
    if args.live_mapbox and not (args.live and args.live_portal_tracking):
        parser.error("--live-mapbox requires live portal tracking.")
    if args.mapbox_preview_routes and args.live:
        parser.error("Mapbox preview requires fictional trips.")
    if (args.onemap_preview or args.onemap_preview_routes) and args.live:
        parser.error("OneMap preview tiles are for fictional trips only.")
    if args.verified_pickup_flag and not (args.live_onemap or args.live_portal_tracking):
        parser.error("Use --verified-pickup-flag with live portal tracking or authorised live routing.")
    if not 15 <= args.tracking_refresh_seconds <= 300 or not 30 <= args.route_refresh_seconds <= 600:
        parser.error("Use a GPS interval of 15–300 seconds and a route interval of 30–600 seconds.")

    pax_limits = (args.pax_max_requests, args.pax_requests_per_minute)
    if args.live_pax or args.live_portal_tracking:
        if not live_scope or not args.confirm_pax_authorized:
            parser.error("Live Trip Details requires --live and --confirm-pax-authorized.")
        if any(limit is not None and limit < 1 for limit in pax_limits):
            parser.error("Supply positive values for any Pax request limit overrides.")
    elif args.confirm_pax_authorized or any(limit is not None for limit in pax_limits):
        parser.error("Live Trip Details settings require --live-pax or --live-portal-tracking.")
    if args.live and args.auto_pax and not args.live_pax:
        parser.error("Live automatic Pax requires --live-pax.")

    options = {
        "mapbox_directions": args.live_mapbox or args.mapbox_preview_routes,
        "portal": args.live_portal_tracking, "onemap": args.live_onemap, "preview_tiles": args.onemap_preview,
        "preview_routes": args.onemap_preview_routes,
        "verified_pickup_flag": args.verified_pickup_flag,
        "gps_interval": args.tracking_refresh_seconds, "route_interval": args.route_refresh_seconds,
    }
    try:
        app = create_app(
            live_scope=live_scope, cartrack_max_checks=args.cartrack_max_checks,
            cartrack_checks_per_minute=(args.cartrack_checks_per_minute or DEFAULT_TRACKING_RATE) if args.live_cartrack else None,
            tracking_options=options,
            pax_options={"live": args.live_pax, "auto": args.auto_pax, "concurrency": args.pax_concurrency,
                         "max_requests": args.pax_max_requests, "per_minute": args.pax_requests_per_minute},
        )
    except (ConnectionTestError, CartrackError, RoutingUnavailable, PaxError) as error:
        parser.exit(1, f"Live startup failed: {error}\n")
    app.run(host="127.0.0.1", port=5000, debug=False, use_reloader=False, load_dotenv=False)


if __name__ == "__main__":
    main()
