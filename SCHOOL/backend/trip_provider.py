"""Provider contract and the local, file-backed mock implementation."""

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class TripQuery:
    start_date: date
    end_date: date
    page_number: int
    page_size: int


@dataclass(frozen=True)
class TripPage:
    records: list[dict]
    total: int


class TripProviderUnavailable(Exception):
    """A provider could not retrieve a page of trips."""


class TripProvider(Protocol):
    """Return one page of school trips in the application record format."""

    def list_trips(self, query: TripQuery) -> TripPage: ...


class MockTripProvider:
    def __init__(self, fixture: Path):
        with fixture.open(encoding="utf-8") as source:
            records = json.load(source)

        # Index on the fictional trip date. created_at describes record creation.
        self.records = sorted(
            [(date.fromisoformat(record["mock_details"]["trip_date"]), record) for record in records],
            key=lambda entry: (
                entry[0],
                entry[1]["mock_details"].get("scheduled_pickup_time") or "24:00",
                entry[1]["id"],
            ),
        )

    def list_trips(self, query: TripQuery) -> TripPage:
        matches = [
            record for trip_date, record in self.records
            if query.start_date <= trip_date <= query.end_date
        ]
        start = (query.page_number - 1) * query.page_size
        return TripPage(records=matches[start:start + query.page_size], total=len(matches))


def build_provider(name: str) -> TripProvider:
    if name == "mock":
        fixture = Path(__file__).with_name("fixtures") / "school_trips.json"
        return MockTripProvider(fixture)

    # A future authorised adapter can be registered here or passed to create_app.
    raise ValueError("Unsupported trip provider. Set SCHOOL_TRIP_PROVIDER=mock.")
