"""Start School Operations on this computer only."""

import argparse
from datetime import date

from test_api import ConnectionTestError, trip_date
from trip_pagination import SUPPORTED_PAGE_SIZES

from . import create_app
from .live_trips import LiveTripScope, WEB_MAX_PAGES


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Use the approved live portal endpoint.")
    parser.add_argument("--confirm-authorized", action="store_true", help="Confirm permission for this date and request limit.")
    parser.add_argument("--date", type=trip_date, help="The single approved date for live testing.")
    parser.add_argument("--start-date", type=trip_date, help="First approved date of an inclusive live range.")
    parser.add_argument("--end-date", type=trip_date, help="Last approved date of an inclusive live range.")
    parser.add_argument("--confirm-live-remarks-storage", action="store_true",
                        help="Confirm company approval to store live operational notes on this computer.")
    parser.add_argument("--page-size", type=int, choices=SUPPORTED_PAGE_SIZES, help="The approved live page size.")
    parser.add_argument("--max-pages", type=int, choices=range(1, WEB_MAX_PAGES + 1), help="Maximum portal requests per retrieval.")
    args = parser.parse_args(argv)

    live_scope = None
    scope_values = (args.date, args.start_date, args.end_date, args.page_size, args.max_pages)
    if args.live:
        if not args.confirm_authorized or args.page_size is None or args.max_pages is None:
            parser.error("Live mode requires --confirm-authorized, --page-size and --max-pages.")
        if args.date and not (args.start_date or args.end_date):
            start, end = args.date, None
        elif not args.date and args.start_date and args.end_date and args.start_date <= args.end_date:
            start, end = args.start_date, args.end_date
        else:
            parser.error("Use --date or an ordered --start-date and --end-date pair.")
        live_scope = LiveTripScope(
            date.fromisoformat(start), args.page_size, args.max_pages, args.confirm_authorized,
            approved_end_date=date.fromisoformat(end) if end else None,
            remarks_authorized=args.confirm_live_remarks_storage,
        )
    elif args.confirm_authorized or args.confirm_live_remarks_storage or any(value is not None for value in scope_values):
        parser.error("Live scope options require --live.")

    try:
        app = create_app(live_scope=live_scope) if live_scope else create_app()
    except ConnectionTestError as error:
        parser.exit(1, f"Live startup failed: {error}\n")
    app.run(host="127.0.0.1", port=5000, debug=False, use_reloader=False, load_dotenv=False)


if __name__ == "__main__":
    main()
