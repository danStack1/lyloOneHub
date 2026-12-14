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

## Start local live trips

Stop the existing Flask server with **Ctrl+C**. With your School Trips server settings already configured, start live mode from the repository root:

```powershell
& .\.venv\Scripts\python.exe -m SCHOOL.backend --live
```

Open [Daily Trips](http://127.0.0.1:5000/SCHOOL/#daily-trips) and check for **Live portal data**. The date picker starts on the current date in Singapore. Choose the service date and click **Retrieve Trips**. The server requests only that date, and failed requests stay in live mode and show an error.

The server uses `SCHOOL_PORTAL_ENDPOINT` and `SCHOOL_PORTAL_BEARER_TOKEN` from the process environment or the repository's `.env`. The default request limit is one page of 100 trips. If permitted and needed, use `--max-pages 2` or `--max-pages 3` to cover larger schedules. Incomplete results are marked as incomplete. Existing commands can still supply `--date` or an inclusive `--start-date` and `--end-date` to restrict the date picker. Live note storage still requires `--confirm-live-remarks-storage`.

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

Pickup times and prices are display strings. Daily Trips sorts explicit AM/PM or 24-hour clock times earliest first by default. Click the arrow in the **Pickup time** header to switch between earliest and latest first. Missing or unrecognised times appear last in either direction. Scroll the table sideways for more columns while pickup time and customer or project stay visible. **Details** shows the supplied pickup, intermediate and drop-off stops, and the vehicle type. If the service tier is blank, it shows the supplied driver car type. The ordered stop list takes precedence. The top-level pickup or drop-off is shown only when that endpoint is missing from the stop list. Live **Pax** is blank until a portal passenger-count field is confirmed. Daily Trips shows Complete, In Progress, Void (including cancelled trips) and Pending (including driver assigned). Blank and undocumented statuses count under Other / Unknown. Expand the driver cell for the supplied phone, plate, vehicle and driver group. Open **Trip status breakdown** to see the original labels and their counts. The web app leaves the portal status vocabulary, financial units, and time rules for any future integration to be confirmed.

## Standalone mock test

The CLI still supports schema inspection and its separately authorised live mode. The web app uses only its reusable retrieval and normalisation modules. To run the CLI in mock mode:

```powershell
& .\.venv\Scripts\python.exe test_api.py --date 2026-12-10 --page-size 100 --all-pages --max-pages 1
```

## Standalone Cartrack location test

From the repository root, use the existing virtual environment. Install dependencies using the instructions above if needed.

```powershell
& .\.venv\Scripts\python.exe test_cartrack.py --schema
& .\.venv\Scripts\python.exe test_cartrack.py --registration DEMO002 --schema
& .\.venv\Scripts\python.exe test_cartrack.py --registration DEMO003 --schema
& .\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_cartrack_api.py' -v
```

The fictional examples show a recent update, missing coordinates, and a stale update. The default freshness threshold is 15 minutes for this diagnostic. The client preserves the supplied `location.updated` string. It reports freshness as unknown when it cannot interpret the timestamp with an explicit UTC offset. Speed is in km/h as documented. The script prints only a status, availability, freshness, and optional schema field names/types. It keeps the latest result in memory and writes no GPS data to disk.

### Prepare an approved Cartrack live test

Ask the Fleetweb administrator for the Cartrack region, restricted API credentials, and one approved company vehicle's registration. The plate can come from the assigned vehicle's `driver_details.plate_number` in School Trips. Keep the plate in the operator's approved scope and use credentials with access limited to the permitted company fleet.

The GPS status endpoint supports partial registration matching. The probe first uses the exact `filter[registrations]` lookup on `GET /vehicles` to resolve the Cartrack vehicle ID, then requests `GET /vehicles/status` for that ID. It checks both ID and registration before accepting GPS data. Missing matches, ambiguous results, and mismatches stop the lookup without a fallback vehicle. No manual ID is needed. Confirm that up to two read-only requests are within your company-approved limit. There are no automatic retries.

Run the following only after approval. This example uses the Singapore region. It reads Cartrack settings from the current PowerShell process environment and leaves the existing `.env` untouched. Cartrack Basic Auth uses your account username and API password as provided by your Fleetweb administrator.

```powershell
$credential = Get-Credential -Message 'Enter the approved Cartrack API username and password'
if ($null -ne $credential) {
    $env:CARTRACK_BASE_URL = 'https://fleetapi-sg.cartrack.com/rest'
    $env:CARTRACK_APPROVED_REGISTRATION = Read-Host 'Verified and approved registration'
    $env:CARTRACK_API_USERNAME = $credential.UserName
    $env:CARTRACK_API_PASSWORD = $credential.GetNetworkCredential().Password
    try {
        & .\.venv\Scripts\python.exe test_cartrack.py --registration $env:CARTRACK_APPROVED_REGISTRATION --live --confirm-authorized --max-requests 2 --schema
    } finally {
        Remove-Item Env:CARTRACK_BASE_URL, Env:CARTRACK_APPROVED_REGISTRATION, Env:CARTRACK_API_USERNAME, Env:CARTRACK_API_PASSWORD -ErrorAction SilentlyContinue
        Remove-Variable credential
    }
}
```

[Cartrack authentication](https://developer.cartrack.com/docs/fleet-api-general/authentication/) · [Regional base URLs](https://developer.cartrack.com/docs/fleet-api-general/base-url/) · [Exact registration lookup](https://developer.cartrack.com/docs/fleet-api/get-vehicles-list/) · [Latest vehicle status](https://developer.cartrack.com/docs/fleet-api/get-vehicles-status-location-fuel-odometer-and-more/) · [OpenAPI specification](https://developer.cartrack.com/openapi/openapi.yaml) · [Rate limits](https://developer.cartrack.com/docs/fleet-api-general/rate-limiting/)

## Track a vehicle and preview routes

Start the local server in mock mode and retrieve **10 Dec 2026** in Daily Trips. Click **Track Vehicle** on the first fictional trip to see the vehicle, pickup and drop-off, illustrative driving estimates, and the route. Other fictional rows demonstrate missing or stale GPS. Use **Fit markers**, **Recenter on vehicle**, and **Expand map** to adjust the view.

```powershell
& .\.venv\Scripts\python.exe -m SCHOOL.backend
```

Leaflet 1.9.4 is served locally. The offline fallback uses the [Natural Earth Singapore-area outline](https://www.naturalearthdata.com/about/terms-of-use/). After reviewing the OneMap terms and registering as required, add `--onemap-preview` to download street tiles for the fictional fixtures. Mock Search and Routing remain offline. The OneMap logo and attribution appear when its tiles are enabled.

### Enable OneMap for authorised live trips

The existing live Cartrack command continues to display GPS with the offline outline. To enable real street tiles, address search and driving routes, obtain approval that covers transferring trip locations, vehicle coordinates and map viewport information to OneMap. Confirm any required data-owner or individual permissions under [OneMap's terms](https://www.onemap.gov.sg/legal/termsofuse.html). Register a OneMap account and issue an access token using the [official authentication instructions](https://www.onemap.gov.sg/apidocs/authentication). Set `ONEMAP_API_TOKEN` in the local server environment or the repository's ignored `.env`. Restart after rotating the token.

```powershell
& .\.venv\Scripts\python.exe -m SCHOOL.backend --live --live-cartrack --live-onemap --confirm-onemap-data-transfer
```

The server sends a postal code or validated street query to [OneMap Search](https://www.onemap.gov.sg/apidocs/search). It accepts a single exact result. [OneMap Routing](https://www.onemap.gov.sg/apidocs/routing) receives coordinates and the driving mode only. Route distances and durations come from the provider's response. These are driving estimates. Live traffic coverage has not been verified. The browser requests street tiles only in the fictional preview or when live data transfer has been enabled. It receives neither the OneMap token nor Cartrack credentials.

Live trip phase remains unverified by default. The dashboard labels separate driving legs and suppresses active ETA for historical, future, complete and cancelled trips. The portal's `trip_progress` is used for route detail text only. If the School Trips API owner confirms that `is_picked_up=true` means the vehicle is ready to proceed to drop-off and `false` means the pickup is still the current destination for the trip categories in use, add `--verified-pickup-flag` to select the current ETA automatically. Ambiguous or missing values still produce separate legs. Stale or missing GPS cannot produce a current vehicle ETA.

Vehicle position, speed and ignition refresh together every **30 seconds** while the panel is open. Driving estimates refresh separately every **90 seconds**. Override those intervals with `--tracking-refresh-seconds` (15–300) and `--route-refresh-seconds` (30–600). Closing the panel aborts the browser request and stops future refreshes. The server rejects overlapping tracking calls for the same trip. Stop lookups are cached briefly in memory. GPS snapshots and routes are never logged or written to disk. The existing optional Cartrack check budget and per-minute throttling still apply.

### Run the routing and refresh tests

```powershell
& .\.venv\Scripts\python.exe -m unittest discover -s tests
& .\.venv\Scripts\python.exe -m unittest discover -s SCHOOL/tests
node --test tests/test_vehicle_refresh.cjs
```

The JavaScript refresh test uses Node.js 18 or later. Tests use fictional data and stub network calls.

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
