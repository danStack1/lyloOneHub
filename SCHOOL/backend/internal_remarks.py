"""Local storage for School Ops notes. Each database belongs to one data mode."""

import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

MAX_REMARK_LENGTH = 2000
MAX_REMARKS_PER_SAVE = 300
PROJECT_DIR = Path(__file__).resolve().parents[2]

SCHEMA = """
CREATE TABLE IF NOT EXISTS internal_remarks (
    trip_id TEXT NOT NULL,
    service_date TEXT NOT NULL,
    remark TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (trip_id, service_date)
)
"""


class RemarksStorageError(Exception):
    """An operation failed without exposing its contents or filesystem details."""


def valid_trip_id(value):
    # Preserve the exact identifier supplied by the source.
    return isinstance(value, str) and 1 <= len(value) <= 256 and bool(value.strip()) and value.isprintable()


def valid_remark(value):
    return isinstance(value, str) and len(value) <= MAX_REMARK_LENGTH and all(
        (ord(character) >= 32 and not 127 <= ord(character) < 160 and not 0xD800 <= ord(character) <= 0xDFFF) or character in "\n\r\t"
        for character in value
    )


def default_remarks_directory():
    configured = os.environ.get("SCHOOL_REMARKS_DIR")
    if configured:
        return Path(configured)
    local = os.environ.get("LOCALAPPDATA")
    return (Path(local) if local else Path.home() / ".local" / "share") / "LyloOneHub" / "SchoolRemarks"


class RemarksStore:
    def __init__(self, directory, mode):
        if mode not in {"mock", "live"}:
            raise ValueError("Remarks storage requires a known data mode.")
        self.path = (Path(directory).expanduser() / f"{mode}-remarks.sqlite3").resolve()
        if self.path.is_relative_to(PROJECT_DIR):
            raise ValueError("Set SCHOOL_REMARKS_DIR to a location outside the repository.")

    def read(self, service_date, trip_ids):
        if not trip_ids:
            return {}

        try:
            self.path.stat()
        except FileNotFoundError:
            return {}
        except OSError:
            raise RemarksStorageError from None

        try:
            with closing(sqlite3.connect(f"{self.path.as_uri()}?mode=ro", uri=True, timeout=3)) as connection:
                rows = connection.execute(
                    "SELECT trip_id, remark FROM internal_remarks WHERE service_date = ?",
                    (service_date,),
                )
                return {trip_id: remark for trip_id, remark in rows if trip_id in trip_ids}
        except (OSError, sqlite3.Error):
            raise RemarksStorageError from None

    def save(self, service_date, changes):
        now = datetime.now(timezone.utc).isoformat()
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(self.path, timeout=3)) as connection, connection:
                connection.execute(SCHEMA)
                for trip_id, remark in changes.items():
                    if not remark:
                        connection.execute(
                            "DELETE FROM internal_remarks WHERE trip_id = ? AND service_date = ?",
                            (trip_id, service_date),
                        )
                    else:
                        connection.execute(
                            """INSERT INTO internal_remarks (trip_id, service_date, remark, created_at, updated_at)
                               VALUES (?, ?, ?, ?, ?)
                               ON CONFLICT(trip_id, service_date) DO UPDATE SET
                                   remark = excluded.remark, updated_at = excluded.updated_at""",
                            (trip_id, service_date, remark, now, now),
                        )
        except (OSError, sqlite3.Error):
            raise RemarksStorageError from None
