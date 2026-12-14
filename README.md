# LyloOneHub

The repository contains School Operations, MBS, and Tourism. The School Operations Hub opens on **Upcoming Arrangements**. Upcoming and Ongoing use a shared fictional schedule. **Daily Trips** uses fictional records by default and supports explicitly authorised local portal testing. Browser-local Excel and CSV imports are available under **Settings**.

## Install dependencies on Windows

Open PowerShell and switch to the repository root:

```powershell
Set-Location 'C:\Users\LA230064\Documents\lyloOneHub'
```

If you already have the repository's `.venv`, use it. To create it on a new computer, install Python 3.10 or later and run this once:

```powershell
python -m venv .venv
```

Install the dependencies for Flask and the standalone test together:

```powershell
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Run the tests

Run these commands from the repository root:

```powershell
& .\.venv\Scripts\python.exe -m unittest discover -s tests -v
& .\.venv\Scripts\python.exe -m unittest discover -s SCHOOL/tests -v
```

The first command runs the standalone retrieval tests. The second checks the Flask routes, incomplete retrieval, live-mode controls, file restrictions, and SQLite remarks persistence. The live-mode tests use simulated portal responses.

## Start School Operations locally

```powershell
& .\.venv\Scripts\python.exe -m SCHOOL.backend
```

Open [Daily Trips](http://127.0.0.1:5000/SCHOOL/#daily-trips). The app binds to `127.0.0.1:5000`, serves an explicit list of School assets, and runs with fictional data. Leave the PowerShell window open while testing. Press **Ctrl+C** to stop the server.

1. Select **10 Dec 2026** and click **Retrieve Trips**. Expect 24 mock trips and a **Complete retrieval** indicator. The summary shows 17 Pending, 4 Complete, 2 Void, and 1 Other / Unknown because one trip has no supplied status. Search and filters narrow the table while the summary cards describe all retrieved records.
2. Try the driver-information filter. A missing driver name is labelled separately from the trip status. Expand a row to see pickup and drop-off locations and other details.
3. Select **12 Dec 2026** to check the empty state. Incomplete retrievals show a warning and the received, unique, and expected counts.

## Start an authorised local live test

Stop the mock server with **Ctrl+C**. When the portal owner has approved the endpoint, credentials, trip date or date range, page size, and request limit, launch live mode explicitly. The following example is scoped to one request for 10 Dec 2026 at page size 100:

```powershell
& .\.venv\Scripts\python.exe -m SCHOOL.backend --live --confirm-authorized --date 2026-12-10 --page-size 100 --max-pages 1
```

Use the existing server-side `SCHOOL_PORTAL_ENDPOINT` and `SCHOOL_PORTAL_BEARER_TOKEN` configuration. The live entry point reads credentials at authorised startup. The mock entry point bypasses that credential loader.

Open [Daily Trips](http://127.0.0.1:5000/SCHOOL/#daily-trips), verify the **Live portal data** label and approved date, then select **Retrieve Trips**. The app fetches trips only when you use that button. Failed portal requests stay in live mode and show an error. The same endpoint remains read-only and loopback-only. Live responses carry `Cache-Control: no-store`, and the app holds the displayed records in page memory.

For an approved inclusive range, replace `--date` with `--start-date YYYY-MM-DD --end-date YYYY-MM-DD` and use the exact approved bounds. **Retrieve Trips** loads the selected day within that range. Use page size 100 where authorised. For up to 200 trips per date, start Flask with `--page-size 100 --max-pages 2`. For up to 300, use `--max-pages 3`, the current web app maximum. Use only the approved number of requests. Internal remarks become editable after a complete retrieval.

## Save internal remarks locally

In **Daily Trips**, retrieve a date and edit an **Internal Remarks** cell in Table view, or expand a trip in Compact view and edit its note. A note can span multiple lines and contain up to 2,000 characters. **Save Changes** saves all drafts for the displayed date. To clear a saved note, erase its text and save. **Discard Changes** restores the last saved text. Search includes internal remarks. **Portal Remarks** show the read-only `ops_remarks` value.

SQLite comes with Python. The first successful save creates the database and table automatically. On Windows the default location is `%LOCALAPPDATA%\LyloOneHub\SchoolRemarks`. The files are `mock-remarks.sqlite3` and `live-remarks.sqlite3`. To use a different folder outside the repository, set it before starting Flask:

```powershell
$env:SCHOOL_REMARKS_DIR = Join-Path $env:LOCALAPPDATA 'LyloOneHub\SchoolRemarksTest'
& .\.venv\Scripts\python.exe -m SCHOOL.backend
```

Use the same storage directory after restarting Flask to see saved remarks. For a mock check, save a fictional multiline note for 10 Dec 2026, refresh, and retrieve that date again. Then try editing and clearing it.

For an authorised live test, add `--confirm-live-remarks-storage` to the live startup command **only if company approval explicitly covers storing operational notes on this computer**. Live remarks are disabled by default. Saving requires a complete retrieval of that service date in the current Flask session. Each saved row contains only the trip ID, service date, note text, and creation and modification timestamps. Keep personal details and credentials out of notes.

This is a localhost development feature. Staff deployment requires multi-user authentication, permissions, audit history, and secure shared database hosting.

## Try the local API

With Flask running, open a second PowerShell window:

```powershell
Invoke-RestMethod 'http://127.0.0.1:5000/api/health'
$result = Invoke-RestMethod 'http://127.0.0.1:5000/api/school/trips?date=2026-12-10'
$result.retrieval
```

- **GET /api/health** reports service status and the server mode.
- **GET /api/school/trips?date=YYYY-MM-DD** returns normalised `records` and a `retrieval` report. The report includes expected, received, and unique counts, pages attempted and processed, warnings, and a `complete` flag.
- **GET /api/school/internal-remarks?date=YYYY-MM-DD** returns notes for verified trips on that date. **POST /api/school/internal-remarks** saves a batch with `date` and `remarks` (each with `trip_id` and `text`). Notes are also included with each normalised trip. The remarks endpoints use local storage only and send no portal requests.
- Invalid dates return HTTP 400. A valid empty date returns HTTP 200 with an empty list and `complete: true`. Usable partial results return HTTP 200 with `complete: false`. A provider failure with no usable data returns HTTP 503. An upstream authentication or permission failure with no usable data returns HTTP 502.
- The web app prefers 100 rows per page, with a maximum of three requests per selected date. It reuses the standalone paginator's duplicate and completeness checks. The prior mock POST endpoint remains available for the existing tests.

Pickup times and prices are display strings. Daily Trips sorts explicit AM/PM or 24-hour clock times earliest first by default. Click the arrow in the **Pickup time** header to switch between earliest and latest first. Missing or unrecognised times appear last in either direction. Scroll the table sideways for more columns while pickup time and customer or project stay visible. **Details** shows the supplied pickup, intermediate and drop-off stops, and the vehicle type. If the service tier is blank, it shows the supplied driver car type. The ordered stop list takes precedence when a portal summary duplicates a stop. A distinct summary is labelled separately when that pickup or drop-off already has a listed stop. Live **Pax** is blank until a portal passenger-count field is confirmed. Daily Trips shows Complete, In Progress, Void (including cancelled trips) and Pending (including driver assigned). Blank and undocumented statuses count under Other / Unknown. Expand the driver cell for the supplied phone, plate, vehicle and driver group. Open **Trip status breakdown** to see the original labels and their counts. The web app leaves the portal status vocabulary, financial units, and time rules for any future integration to be confirmed.

## Standalone mock test

The CLI still supports schema inspection and its separately authorised live mode. The web app uses only its reusable retrieval and normalisation modules. To run the CLI in mock mode:

```powershell
& .\.venv\Scripts\python.exe test_api.py --date 2026-12-10 --page-size 100 --all-pages --max-pages 1
```

## Project structure

| Path | Purpose |
| --- | --- |
| `SCHOOL/index.html`, `SCHOOL/style.css`, `SCHOOL/dashboard-ui.js` | School Ops layout and shared UI components. |
| `SCHOOL/daily-trips.js` | Date controls, local API requests, filters, and the Daily Trips views. |
| `SCHOOL/trip-remarks.js`, `SCHOOL/backend/internal_remarks.py` | Draft editing and local SQLite persistence. |
| `SCHOOL/backend/__main__.py`, `SCHOOL/backend/__init__.py` | Loopback-only launch command, Flask app factory, and permitted assets. |
| `SCHOOL/backend/trips_api.py`, `SCHOOL/backend/daily_trips.py` | Date handling, mock adaptation, and retrieval reporting. |
| `SCHOOL/backend/trip_provider.py`, `SCHOOL/backend/fixtures/school_trips.json` | Existing fictional trip provider and data. |
| `trip_pagination.py`, `trip_normalization.py`, `test_api.py` | Shared trip processing and standalone probe. |
| `tests/`, `SCHOOL/tests/` | Standalone and Flask test suites. |
| `SCHOOL/DESIGN.md`, `SCHOOL/ROADMAP.md` | Design guidance and development phases. |

The mock app starts without loading `.env`. Keep approved credentials on the server. GitHub Pages serves the static interface. Open Daily Trips through the local Flask link above.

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
- Use the Flask command above for the School Operations preview.

## Live site
Published with GitHub Pages from the `main` branch: https://danstack1.github.io/lyloOneHub/
