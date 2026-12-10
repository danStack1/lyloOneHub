# LyloOneHub

The repository contains School Operations, MBS, and Tourism. School Operations opens on **Upcoming Arrangements**. Upcoming and Ongoing use a shared fictional schedule with two views. Daily Trips still uses the existing local Flask mock API. Browser-local Excel and CSV imports are available under **Settings**.

## Preview Upcoming and Ongoing

From the repository root in PowerShell:

```powershell
python -m http.server 8000 --bind 127.0.0.1 --directory SCHOOL
```

Open [Upcoming](http://127.0.0.1:8000/#upcoming) or [Ongoing](http://127.0.0.1:8000/#ongoing). Both work with the static preview. Use the Flask instructions below to include Daily Trips.

- In **Table** view, click a column heading to sort, scroll horizontally to see the remaining fields, and expand an arrangement using its name. The headers, recurring days and arrangement name stay visible while scrolling.
- Switch to **Compact** to see pickup and drop-off addresses beneath each arrangement. Open a card to see vehicle, instructions, pricing, and the remaining fields.
- Try the weekday, driver, category, and unassigned filters. Search also includes fields shown only in expanded details. Summary cards count all arrangements in the selected stage before filters. The fictional prices are in SGD.

## Run the dashboard with Daily Trips

From the repository root in PowerShell, using Python 3.10 or later:

```powershell
Set-Location SCHOOL
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m flask --app backend run --host 127.0.0.1 --port 5000
```

Open [School Operations](http://127.0.0.1:5000/SCHOOL/). Flask serves both the dashboard and the API on that address. The repository's static homepage and sibling sections can still be previewed separately with `python -m http.server` from the repository root. Daily Trips requires Flask.

## Try Daily Trips

- Select **Daily Trips** in the sidebar. It opens with 10 Dec 2026 selected. Expect **24 trips**, with 17 Pending, 4 Complete, 2 Void, and 1 without a status. The frontend reads both API pages before calculating counts.
- Search by passenger name or trip ID. Try the AM, PM, Time unavailable, and trip status filters. Summary counts describe the selected date before applying the filters.
- Expand a record to see its scheduled pickup, creation timestamp, and any operational warnings. Use 9 or 11 Dec 2026 to see other mock trips, or 12 Dec 2026 to check the empty state.
- **Settings → Master Schedule spreadsheet import** opens the spreadsheet import, column mapping, and sample CSV tools. Spreadsheet cells stay in the browser.

## Test the Flask API

From `SCHOOL/`, run the test suite:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

With Flask running, this request returns page 2 of the matching date range:

```powershell
$body = @{
  business_vertical = @("school")
  display_swat_trip = $false
  end_date = "2026-12-10"
  location_violation_only = $false
  pageNumber = 2
  pageSize = 20
  start_date = "2026-12-09"
  urgent_only = $false
} | ConvertTo-Json

$result = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:5000/api/school/trips -ContentType 'application/json' -Body $body
$result.data.pagination
$result.data.lists
```

Dates use `YYYY-MM-DD` and both endpoints of the range are included. Pagination starts at page 1, defaults to 20 results, and allows up to 100 per page. The three optional flags in the example only accept `false` in mock mode. The response uses the observed `data.lists` envelope. `data.pagination` is local application metadata with `pageNumber`, `pageSize`, `total`, and `hasNextPage`. Empty queries return an empty list and invalid requests return HTTP 400 with a JSON error.

## Confirmed and hypothetical fields

The observed portal fields used here are `id`, `business_vertical`, `car_service_tier`, `category`, `customer_details.name`, and `created_at`. All fixture values are fictional. The sample value types and time zone format are fixture conventions.

Every field under `mock_details` is hypothetical and has a local application name:

| Field | Use in the mock |
| --- | --- |
| `trip_date` | Service date used for date range filtering. |
| `scheduled_pickup_time` | Local 24-hour time used for the trip display and AM/PM filter. May be null. |
| `trip_status` | Demo value used for the official-status display and counts. May be null. |
| `driver_name` | Demo driver assignment. May be null. |
| `pickup_location`, `dropoff_location` | Fictional locations shown in trip details. |
| `operational_warnings` | List of separate warnings such as a missing driver. |

`created_at` is displayed as the record creation timestamp. Date filtering, pickup display, and AM/PM grouping use the separate mock scheduling fields.

## Project structure

| Path | Purpose |
| --- | --- |
| `SCHOOL/index.html`, `style.css`, `dashboard-ui.js` | School Ops layout, shared styles, and reusable record helpers. |
| `SCHOOL/arrangement-data.js`, `arrangements.js` | Shared fictional arrangement data and Upcoming/Ongoing views. |
| `SCHOOL/daily-trips.js` | API requests, Daily Trips controls, and record rendering. |
| `SCHOOL/script.js`, `schedule-import.js`, `schedule-mapping.js` | Workspace navigation and the browser-local Master Schedule flow. |
| `SCHOOL/backend/__init__.py` | Flask app factory, provider selection, and frontend asset routes. |
| `SCHOOL/backend/trips_api.py` | Local endpoint, request validation, and response envelope. |
| `SCHOOL/backend/trip_provider.py` | Provider contract and mock implementation. |
| `SCHOOL/backend/fixtures/school_trips.json` | Fictional records, including a date with more than one page. |
| `SCHOOL/tests/test_trips.py` | Flask contract tests. |
| `SCHOOL/DESIGN.md`, `SCHOOL/ROADMAP.md` | Design guide and School Operations roadmap. |

## Future authorised connection

`SCHOOL_TRIP_PROVIDER` defaults to `mock`, the only registered provider. A future adapter can implement `TripProvider.list_trips` and be registered in `build_provider`, or injected through `create_app(trip_provider=...)`. Keep any approved API base URL and authentication configuration server-side. Supply credentials through the deployment environment or a secret manager and keep local secret files in ignored paths. Flask serves only an explicit list of dashboard assets.

Confirm the portal contract and authorisation method before registering a live adapter. See the [development roadmap](SCHOOL/ROADMAP.md).

## Repository sections

```
index.html        Home page (links to each feature)
assets/           Shared styles, change rarely
MBS/              Collaborator 1 works only here
SCHOOL/           Collaborator 2 works only here
TOURISM/          Collaborator 3 works only here
```

## Working rules
- Only edit files inside your own section folder. Commits stay isolated, so merge conflicts are rare.
- Each folder has its own `index.html`, `style.css` and `script.js`. Use relative paths.
- Touching `index.html` (root) or `assets/` affects everyone, so tell the team first.
- Preview locally: `python3 -m http.server` then open http://localhost:8000

## Live site
Published with GitHub Pages from the `main` branch: https://danstack1.github.io/lyloOneHub/
