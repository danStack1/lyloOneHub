"""Local storage for School Ops notes. Each database belongs to one data mode."""

import hashlib
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from secrets import token_hex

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


SHARED_SCHEMA = """
CREATE TABLE IF NOT EXISTS shared_remarks (
    remark_key TEXT PRIMARY KEY NOT NULL,
    remark TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
)
"""


class RemarkConflict(Exception):
    """A newer edit exists for a note in the submitted batch."""


def note_id(day, trip_id, shared_key=None):
    return shared_key or f"trip:{day}:{trip_id}"


class RemarksStorageError(Exception):
    """An operation failed without exposing its contents or filesystem details."""


def valid_trip_id(value):
    # Preserve the exact identifier supplied by the source.
    return isinstance(value, str) and 1 <= len(value) <= 256 and bool(value.strip()) and value.isprintable()


def shared_remark_key(record):
    customer = record.get("customer_details")
    identities = [
        ("project", record.get("project_id")),
        ("customer", record.get("customer_id")),
    ]
    if isinstance(customer, dict):
        identities.extend(("customer", customer.get(field)) for field in ("customer_id", "id"))
    for kind, identifier in identities:
        if valid_trip_id(identifier):
            digest = hashlib.sha256(identifier.encode("utf-8")).hexdigest()
            return f"{kind}:{digest}"
    return None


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

    def read(self, service_date, identities, *, with_versions=False):
        """Read trip notes, shared overrides and revisions from one SQLite snapshot."""
        notes, versions = {}, {}
        try:
            self.path.stat()
        except FileNotFoundError:
            return (notes, versions) if with_versions else notes
        except OSError:
            raise RemarksStorageError from None

        try:
            with closing(sqlite3.connect(f"{self.path.as_uri()}?mode=ro", uri=True, timeout=5)) as connection:
                connection.execute("BEGIN")
                tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if "internal_remarks" in tables:
                    rows = connection.execute(
                        "SELECT trip_id, remark FROM internal_remarks WHERE service_date = ?", (service_date,),
                    )
                    notes = {key: text for key, text in rows if key in identities}
                if not isinstance(identities, dict):
                    return notes
                keys = {key for key in identities.values() if key}
                if keys and "shared_remarks" in tables:
                    shared = self._lookup(connection, "SELECT remark_key, remark FROM shared_remarks", keys)
                    for trip_id, key in identities.items():
                        if key in shared:
                            notes[trip_id] = shared[key]
                if with_versions and identities and "remark_versions" in tables:
                    ids = {note_id(service_date, trip_id, key) for trip_id, key in identities.items()}
                    versions = self._lookup(connection, "SELECT remark_key, revision FROM remark_versions", ids)
        except (OSError, sqlite3.Error):
            raise RemarksStorageError from None
        return (notes, versions) if with_versions else notes

    @staticmethod
    def _lookup(connection, query, keys):
        result = {}
        keys = list(keys)
        for start in range(0, len(keys), 500):
            batch = keys[start:start + 500]
            placeholders = ", ".join("?" for _ in batch)
            result.update(connection.execute(query + f" WHERE remark_key IN ({placeholders})", batch))
        return result

    def save(self, service_date, changes, expected=None):
        return self.save_batch({service_date: changes}, {}, expected)

    def save_batch(self, trip_changes, shared_changes, expected=None):
        keys = set(shared_changes)
        for day, changes in trip_changes.items():
            keys.update(note_id(day, trip_id) for trip_id in changes)
        revisions = {key: token_hex(16) for key in keys}
        now = datetime.now(timezone.utc).isoformat()
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(self.path, timeout=5)) as connection, connection:
                # Reserve the writer before checking revisions. Any conflict rolls back the whole batch.
                connection.execute("BEGIN IMMEDIATE")
                connection.execute(SCHEMA)
                connection.execute(SHARED_SCHEMA)
                connection.execute("""CREATE TABLE IF NOT EXISTS remark_versions (
                    remark_key TEXT PRIMARY KEY NOT NULL, revision TEXT NOT NULL
                )""")
                if expected is not None:
                    current = self._lookup(connection, "SELECT remark_key, revision FROM remark_versions", keys)
                    if any(expected.get(key) != current.get(key, "0") for key in keys):
                        raise RemarkConflict
                # Keep revision tokens even after deletion to catch a stale recreation.
                connection.executemany(
                    """INSERT INTO remark_versions VALUES (?, ?)
                       ON CONFLICT(remark_key) DO UPDATE SET revision = excluded.revision""",
                    revisions.items(),
                )
                for key, remark in shared_changes.items():
                    # Keep a cleared shared note so an older trip-specific note stays superseded.
                    connection.execute(
                        """INSERT INTO shared_remarks VALUES (?, ?, ?, ?)
                           ON CONFLICT(remark_key) DO UPDATE SET
                               remark = excluded.remark, updated_at = excluded.updated_at""",
                        (key, remark, now, now),
                    )
                for service_date, changes in trip_changes.items():
                    self._save_trip_notes(connection, service_date, changes, now)
            return revisions
        except (OSError, sqlite3.Error):
            raise RemarksStorageError from None

    @staticmethod
    def _save_trip_notes(connection, service_date, changes, now):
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
