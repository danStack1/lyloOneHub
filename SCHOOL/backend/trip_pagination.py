"""Sequential, bounded retrieval of School Trips pages."""

import json
from dataclasses import dataclass, field

from .trip_normalization import trip_identity

DEFAULT_PAGE_SIZE = 20
SUPPORTED_PAGE_SIZES = (20, 50, 100)


class TripRetrievalError(Exception):
    """A retrieval error whose message is safe for terminal output."""

    def __init__(self, message, *, status_code=None):
        super().__init__(message)
        self.status_code = status_code


@dataclass
class PageDiagnostics:
    number: int
    records_received: int | None = None
    new_unique_records: int = 0
    duplicates: int = 0


@dataclass
class RetrievalResult:
    records: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    page_diagnostics: list[PageDiagnostics] = field(default_factory=list)
    # Retain the first response in memory for the existing schema report.
    first_response: dict | None = None
    pages_attempted: int = 0
    pages_validated: int = 0
    records_retrieved: int = 0
    duplicate_ids: int = 0
    conflicting_duplicates: int = 0
    missing_ids: int = 0
    reported_total: int | None = None
    upstream_status: int | None = None
    expected_pages: int | None = None
    complete: bool = False
    limit_reached: bool = False


def unpack_trip_response(document):
    if not isinstance(document, dict):
        raise TripRetrievalError("Expected a JSON object at the top level.")
    if "code" in document and document["code"] != 0:
        raise TripRetrievalError("The portal reported an application error.")
    data = document.get("data")
    records = data.get("lists") if isinstance(data, dict) else None
    if not isinstance(records, list) or any(not isinstance(record, dict) for record in records):
        raise TripRetrievalError("Expected a list of trip objects at data.lists.")
    return data, records


def pagination_integer(value, minimum):
    # JSON booleans are not valid page counters.
    return value if type(value) is int and value >= minimum else None


def retrieve_trips(fetch_page, payload, *, max_pages):
    """Call fetch_page(payload) at most max_pages times and keep safe partial results."""
    if type(max_pages) is not int or max_pages < 1:
        raise ValueError("max_pages must be a positive integer.")

    result = RetrievalResult()
    seen_records = {}
    accepted_size = None
    request_size = payload.get("pageSize")
    if type(request_size) is not int or request_size not in SUPPORTED_PAGE_SIZES:
        raise ValueError("pageSize must be 20, 50 or 100.")

    for page in range(1, max_pages + 1):
        diagnostics = PageDiagnostics(page)
        result.page_diagnostics.append(diagnostics)
        result.pages_attempted += 1
        try:
            document = fetch_page({**payload, "pageNumber": page})
            data, records = unpack_trip_response(document)
        except TripRetrievalError as error:
            result.upstream_status = error.status_code
            result.warnings.append(f"Page {page}: {error}")
            return result

        if page == 1:
            result.first_response = document
        diagnostics.records_received = len(records)
        result.records_retrieved += len(records)
        # Check IDs even if the portal echoed the wrong page number.
        new_records = {}
        duplicates = missing = conflicts = 0
        for record in records:
            identity = trip_identity(record)
            if identity is None:
                missing += 1
                continue

            original = seen_records.get(identity) or new_records.get(identity)
            if original is None:
                new_records[identity] = record
                continue

            duplicates += 1
            # Sort keys so JSON property order alone does not count as a conflict.
            if json.dumps(original, sort_keys=True) != json.dumps(record, sort_keys=True):
                conflicts += 1

        diagnostics.duplicates = duplicates
        result.duplicate_ids += duplicates
        result.conflicting_duplicates += conflicts
        result.missing_ids += missing

        repeated = bool(records and not missing and not new_records)
        if repeated:
            result.warnings.append(f"Page {page}: repeated page with no new trip IDs.")
        elif duplicates:
            result.warnings.append(f"Page {page}: duplicate trip IDs ({duplicates}).")
        if conflicts:
            result.warnings.append(f"Page {page}: conflicting records with duplicate trip IDs ({conflicts}).")
        if missing:
            result.warnings.append(f"Page {page}: records with missing or invalid trip IDs.")

        total = pagination_integer(data.get("total"), 0)
        size = pagination_integer(data.get("pageSize"), 1)
        number = pagination_integer(data.get("pageNumber"), 1)
        if total is None or size is None or size > request_size or number != page:
            result.warnings.append(f"Page {page}: missing or inconsistent pagination metadata.")
            return result

        if page == 1:
            result.reported_total = total
            result.expected_pages = (total + size - 1) // size
            accepted_size = size
        elif total != result.reported_total or size != accepted_size:
            result.warnings.append(f"Page {page}: total or page size changed during retrieval.")
            return result

        reported_pages = pagination_integer(data.get("pageCount"), 0)
        if reported_pages != result.expected_pages:
            result.warnings.append(f"Page {page}: reported pageCount differs from the count calculated from total and pageSize.")

        expected_rows = min(size, total - (page - 1) * size)
        if not records and expected_rows > 0:
            result.warnings.append(f"Page {page}: unexpected empty page.")
            return result
        if len(records) > expected_rows:
            result.warnings.append(f"Page {page}: response contains more records than expected.")
            return result

        if repeated:
            return result

        seen_records.update(new_records)
        result.records.extend(new_records.values())
        diagnostics.new_unique_records = len(new_records)
        if len(records) < expected_rows:
            result.warnings.append(f"Page {page}: fewer records than expected.")
        if missing or len(records) < expected_rows:
            return result

        result.pages_validated += 1
        if page >= result.expected_pages:
            counts_match = len(result.records) == total
            if not counts_match:
                result.warnings.append("Final unique record count differs from the reported total.")
            result.complete = counts_match and result.conflicting_duplicates == 0
            return result

    result.limit_reached = True
    return result
