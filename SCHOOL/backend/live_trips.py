"""Explicit, date-scoped configuration for the loopback live test."""

from dataclasses import dataclass
from datetime import date

from .portal_api import build_payload, fetch_live, live_settings
from .trip_pagination import SUPPORTED_PAGE_SIZES

from .daily_trips import report_daily_schedule

WEB_MAX_PAGES = 3


@dataclass(frozen=True)
class LiveTripScope:
    approved_date: date | None
    page_size: int
    max_pages: int
    authorized: bool
    approved_end_date: date | None = None
    remarks_authorized: bool = False

    @property
    def last_date(self):
        return self.approved_end_date or self.approved_date

    def allows(self, service_date):
        return self.approved_date is None or self.approved_date <= service_date <= self.last_date

    def __post_init__(self):
        if self.authorized is not True:
            raise ValueError("Explicit authorisation is required for live mode.")
        if self.approved_date is not None and type(self.approved_date) is not date:
            raise ValueError("Use a valid trip date.")
        if self.approved_end_date is not None and (
            self.approved_date is None or type(self.approved_end_date) is not date
            or self.approved_end_date < self.approved_date
        ):
            raise ValueError("The approved end date must be on or after the start date.")
        if type(self.page_size) is not int or self.page_size not in SUPPORTED_PAGE_SIZES:
            raise ValueError("Live page size must be 20, 50 or 100.")
        if type(self.max_pages) is not int or not 1 <= self.max_pages <= WEB_MAX_PAGES:
            raise ValueError("Use an approved request limit between 1 and 3 pages.")


def make_live_reader(scope):
    # This is called only during explicitly authorised startup. The values stay
    # inside the server-side callback and are never put into a response.
    settings = live_settings()

    def fetch_page(payload):
        return fetch_live(payload, settings=settings, show_status=False)

    def read_schedule(service_date):
        if not scope.allows(service_date):
            raise ValueError("The trip date is outside the approved live scope.")
        payload = build_payload(service_date.isoformat(), page_size=scope.page_size)
        return report_daily_schedule(
            fetch_page, payload, service_date, mode="live", max_pages=scope.max_pages,
        )

    return read_schedule
