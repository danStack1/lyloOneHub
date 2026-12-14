"""Start School Operations on this computer only."""

import argparse
from datetime import date

from cartrack import CartrackError
from test_api import ConnectionTestError, trip_date
from trip_pagination import SUPPORTED_PAGE_SIZES

from . import create_app
from .live_trips import LiveTripScope, WEB_MAX_PAGES
from .vehicle_tracking import DEFAULT_TRACKING_RATE
from .routing import RoutingUnavailable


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
    parser.add_argument("--live-cartrack", action="store_true", help="Enable Cartrack for verified live trip assignments.")
    parser.add_argument("--confirm-cartrack-authorized", action="store_true",
                        help="Legacy confirmation flag for existing Cartrack commands.")
    parser.add_argument("--cartrack-max-checks", type=int,
                        help="Optional cap for a deliberately limited test session (1 to 60).")
    parser.add_argument("--cartrack-checks-per-minute", type=int,
                        help=f"Live checks per rolling minute (1 to 60, default {DEFAULT_TRACKING_RATE}).")
    parser.add_argument("--live-onemap", action="store_true", help="Enable external OneMap Search, Routing and map tiles.")
    parser.add_argument("--confirm-onemap-data-transfer", action="store_true",
                        help="Confirm company approval to share the necessary route data with OneMap.")
    parser.add_argument("--onemap-preview", action="store_true", help="Show OneMap street tiles for fictional trips only.")
    parser.add_argument("--verified-pickup-flag", action="store_true",
                        help="Enable phase selection only once the portal owner has verified is_picked_up semantics.")
    parser.add_argument("--tracking-refresh-seconds", type=int, default=30, help="GPS, speed and ignition interval.")
    parser.add_argument("--route-refresh-seconds", type=int, default=90, help="Driving route and ETA refresh interval.")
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

    if args.live_onemap != args.confirm_onemap_data_transfer or (args.live_onemap and not args.live_cartrack):
        parser.error("Use --live-onemap with --live-cartrack and --confirm-onemap-data-transfer.")
    if args.onemap_preview and args.live:
        parser.error("OneMap preview tiles are for fictional trips only.")
    if args.verified_pickup_flag and not args.live_onemap:
        parser.error("Use --verified-pickup-flag only with the authorised live routing integration.")
    if not 15 <= args.tracking_refresh_seconds <= 300 or not 30 <= args.route_refresh_seconds <= 600:
        parser.error("Use a GPS interval of 15–300 seconds and a route interval of 30–600 seconds.")

    options = {
        "onemap": args.live_onemap, "preview_tiles": args.onemap_preview,
        "verified_pickup_flag": args.verified_pickup_flag,
        "gps_interval": args.tracking_refresh_seconds, "route_interval": args.route_refresh_seconds,
    }
    try:
        app = create_app(
            live_scope=live_scope, cartrack_max_checks=args.cartrack_max_checks,
            cartrack_checks_per_minute=(args.cartrack_checks_per_minute or DEFAULT_TRACKING_RATE) if args.live_cartrack else None,
            tracking_options=options,
        )
    except (ConnectionTestError, CartrackError, RoutingUnavailable) as error:
        parser.exit(1, f"Live startup failed: {error}\n")
    app.run(host="127.0.0.1", port=5000, debug=False, use_reloader=False, load_dotenv=False)


if __name__ == "__main__":
    main()
