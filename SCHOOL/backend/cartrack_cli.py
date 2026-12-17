"""Standalone Cartrack connection test. Defaults to fictional offline data."""

import argparse

from .cartrack import CartrackError, DEFAULT_MOCK_REGISTRATION, LIVE_REQUEST_LIMIT, retrieve_live, retrieve_mock


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registration", help="Vehicle registration. Omit in mock mode to use the sample vehicle.")
    parser.add_argument("--schema", action="store_true", help="Show safe JSON field paths and types.")
    parser.add_argument("--live", action="store_true", help="Look up one approved vehicle and read its GPS status.")
    parser.add_argument("--confirm-authorized", action="store_true",
                        help="Confirm approval for the vehicle, credentials and request budget.")
    parser.add_argument("--max-requests", type=int, choices=[LIVE_REQUEST_LIMIT],
                        help="Approved live request budget: one plate lookup and one GPS status read.")
    args = parser.parse_args(argv)
    if args.live != args.confirm_authorized or (args.live and not args.registration):
        parser.error("Live mode requires --live, --confirm-authorized, and --registration.")

    if args.live != (args.max_requests is not None):
        parser.error("Live mode requires --max-requests 2 for the plate lookup and GPS status read.")

    print("Mode: live" if args.live else "Mode: mock (offline)")
    try:
        if args.live:
            result = retrieve_live(args.registration, confirm_authorized=True, max_requests=args.max_requests,
                                   inspect_schema=args.schema)
        else:
            result = retrieve_mock(args.registration if args.registration is not None else DEFAULT_MOCK_REGISTRATION,
                                   inspect_schema=args.schema)
    except CartrackError as error:
        if error.http_status is not None:
            print(f"HTTP response status: {error.http_status}")
        print(error)
        return 1

    location = result.location
    print(f"{'HTTP response status' if args.live else 'Simulated HTTP status'}: {result.http_status}")
    print(f"Matching vehicle found: {'yes' if result.vehicle_found else 'no'}")
    print(f"GPS coordinates available: {'yes' if location and location.has_coordinates else 'no'}")
    if location is not None:
        print(f"GPS freshness: {location.freshness()}")
    if args.schema:
        print("Response schema (field paths and types only):")
        if not result.schema:
            print("  No JSON schema available for this response.")
        for line in result.schema:
            print(f"  {line}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
