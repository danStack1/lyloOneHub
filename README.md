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

1. Select **10 Dec 2026** and click **Retrieve Trips**. Expect 24 mock trips and a **Complete retrieval** indicator. The summary separates Driver Assigned from Pending and shows one Other / Unknown trip with no supplied status. Search and filters narrow the table while the summary cards describe all retrieved records.
2. Try the driver-information filter. A missing driver name is labelled separately from the trip status. Expand a row to see pickup and drop-off locations and other details.
3. Use the **Month** picker to jump to January and select **4 Jan 2027** for another fictional trip. Select **12 Dec 2026** to check the empty state. Incomplete retrievals show a warning and the received, unique, and expected counts.

## Start local live trips

Stop the existing Flask server with **Ctrl+C**. With your School Trips server settings already configured, start live mode from the repository root:

```powershell
& .\.venv\Scripts\python.exe -m SCHOOL.backend --live
```

Open [Daily Trips](http://127.0.0.1:5000/SCHOOL/#daily-trips) and check for **Live portal data**. The date picker starts on the current date in Singapore. Use **Month** to jump to any month or year. Click **Retrieve Month** for the whole month, or choose a service date and click **Retrieve Trips** for a single day. Dates without portal records show the empty state, and failed requests stay in live mode and show an error.

The server uses `SCHOOL_PORTAL_ENDPOINT` and `SCHOOL_PORTAL_BEARER_TOKEN` from the process environment or the repository's `.env`. The default request limit is one page of 100 trips. If permitted and needed, use `--max-pages 2` or `--max-pages 3` to cover larger schedules. Incomplete results are marked as incomplete. Existing commands can still supply `--date` or an inclusive `--start-date` and `--end-date` to restrict the date picker. Live note storage still requires `--confirm-live-remarks-storage`.

## Retrieve a month of Daily Trips

Select a **Month** and click **Retrieve Month**. The app checks each date in order within the configured date range and displays the service date next to each pickup time. Use **Retrieve Trips** to load just the selected date. The month view keeps the per-day page limit and shows incomplete retrievals explicitly. A failed day that returns an error stops the remaining requests. Trips from earlier dates remain visible. Pax and vehicle tracking use each row’s own service date and the existing request limits.

## Save internal remarks locally

In **Daily Trips**, retrieve a date and edit an **Internal Remarks** cell in Table view, or expand a trip in Compact view and edit its note. A note can span multiple lines and contain up to 2,000 characters. **Save Changes** saves drafts for the displayed date or month. A note follows the portal project ID, or the customer ID if there is no project ID. When the portal supplies neither identifier, the note stays on the individual trip. The editor shows which scope applies. Existing trip notes remain on their original trips until a shared note takes precedence. To clear a saved note, erase its text and save. **Discard Changes** restores the last saved text. Search includes internal remarks. **Portal Remarks** show the read-only `ops_remarks` value.

SQLite comes with Python. The first successful save creates the database and table automatically. On Windows the default location is `%LOCALAPPDATA%\LyloOneHub\SchoolRemarks`. The files are `mock-remarks.sqlite3` and `live-remarks.sqlite3`. To use a different folder outside the repository, set it before starting Flask:

```powershell
$env:SCHOOL_REMARKS_DIR = Join-Path $env:LOCALAPPDATA 'LyloOneHub\SchoolRemarksTest'
& .\.venv\Scripts\python.exe -m SCHOOL.backend
```

Use the same storage directory after restarting Flask to see saved remarks. For a mock check, save a fictional multiline note for 10 Dec 2026, refresh, and retrieve that date again. Then try editing and clearing it.

For an authorised live test, add `--confirm-live-remarks-storage` to the live startup command **only if company approval explicitly covers storing operational notes on this computer**. Live remarks are disabled by default. Saving requires a complete retrieval of that service date in the current Flask session. Individual trip notes store the trip ID and service date. Shared notes store a derived project or customer key. Both store the note text and creation and modification timestamps. Keep personal details and credentials out of notes.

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
- **GET /api/school/internal-remarks?date=YYYY-MM-DD** returns notes for verified trips on that date. **POST /api/school/internal-remarks** saves a batch with `date` and `remarks` (each with `trip_id` and `text`). Monthly edits supply `date` on each remark. Notes are also included with each normalised trip. The remarks endpoints use local storage only and send no portal requests.
- Invalid dates return HTTP 400. A valid empty date returns HTTP 200 with an empty list and `complete: true`. Usable partial results return HTTP 200 with `complete: false`. A provider failure with no usable data returns HTTP 503. An upstream authentication or permission failure with no usable data returns HTTP 502.
- The web app prefers 100 rows per page, with a maximum of three requests per selected date. It reuses the standalone paginator's duplicate and completeness checks. The prior mock POST endpoint remains available for the existing tests.

Pickup times and prices are display strings. Daily Trips sorts explicit AM/PM or 24-hour clock times earliest first by default. Click the arrow in the **Pickup time** header to switch between earliest and latest first. Missing or unrecognised times appear last in either direction. Scroll the table sideways for more columns while pickup time and customer or project stay visible. **Details** shows the supplied pickup, intermediate and drop-off stops, and the vehicle type. If the service tier is blank, it shows the supplied driver car type. The ordered stop list takes precedence. The top-level pickup or drop-off is shown only when that endpoint is missing from the stop list. **Pax** can be loaded from the separate Trip Details endpoint when enabled. Daily Trips shows Complete, In Progress, Void (including cancelled trips), Driver Assigned, and Pending as separate statuses. Blank and undocumented statuses count under Other / Unknown. Expand the driver cell for the supplied phone, plate, vehicle and driver group. Open **Trip status breakdown** to see the original labels and their counts. The web app leaves the portal status vocabulary, financial units, and time rules for any future integration to be confirmed.

## Load passenger counts in Daily Trips

Start mock mode, retrieve **10 Dec 2026**, and select **Load Pax**. The existing Pax column updates as each result arrives. The mock set includes passenger counts of 2, 4, and 10, missing Pax, and a fictional failed request. Use the **Pax** header to sort numerically, **Minimum Pax** to filter, and **Retry failed Pax** to retry failures. Loading Pax preserves unsaved remarks. Changing the date or month stops queued requests. Each result updates its matching service date and trip row.

```powershell
& .\.venv\Scripts\python.exe -m SCHOOL.backend
& .\.venv\Scripts\python.exe -m unittest discover -s tests
& .\.venv\Scripts\python.exe -m unittest discover -s SCHOOL/tests
node --test tests/test_trip_pax.cjs
```

### Enable approved live Trip Details retrieval

Before enabling this on real trips, have the School Portal owner verify that an ID from an approved Trips List record identifies the same trip at the Details endpoint and that your existing bearer token may use that endpoint. Keep IDs as strings. The app rejects conflicting response identifiers when the endpoint echoes one. The observed structure does not always include a trip ID to cross-check. The server requires a complete school schedule, and only verified Trips List entries with `business_vertical=school` qualify. Use `--date` or `--start-date` and `--end-date` if the server run is scoped to particular dates.

The default template uses the School Portal origin and `/api/concierge/admin/ridehailing/trips/{trip_id}`. An alternate approved HTTPS template can be set in `SCHOOL_PORTAL_TRIP_DETAILS_URL_TEMPLATE`. It must be on the same host and port as the list endpoint and end in `/{trip_id}`. Credentials remain in the existing server-side School Portal settings.

```powershell
& .\.venv\Scripts\python.exe -m SCHOOL.backend --live --max-pages 3 --confirm-live-remarks-storage --live-pax --confirm-pax-authorized --live-portal-tracking --live-onemap --confirm-onemap-data-transfer --auto-pax
```

This command starts live trips, internal remarks, automatic Pax loading, School Portal tracking and OneMap. Keep the existing authorisations for the Details endpoint, local remarks storage and OneMap data transfer. Pax defaults to two concurrent requests and 30 requests per rolling minute. Set `--pax-concurrency`, `--pax-requests-per-minute`, or `--pax-max-requests` when your deployment requires different approved limits. Use `--auto-pax` only if automatic loading is approved. Omit it to load Pax manually. Results already checked, including unavailable counts, are reused for the same date and trip during the server run. Failed attempts consume the upstream request budget. Raw trip details stay out of browser responses, logs, and disk.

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

Start the local server in mock mode and retrieve **10 Dec 2026** in Daily Trips. Click **Track Vehicle** on the first fictional trip to see the reported driver position, pickup, intermediate stop and drop-off markers, and simulated driving estimates. The fictional position advances between refreshes. Use **Fit markers**, **Recenter on vehicle**, and **Expand map** to adjust the view.

```powershell
& .\.venv\Scripts\python.exe -m SCHOOL.backend
```

Leaflet 1.9.4 is served locally. The OneMap Default street map uses EPSG:3857 and zoom levels 11–19. A launch without `--onemap-preview`, `--onemap-preview-routes` or approved `--live-onemap` displays the regional outline and sends zero tile requests. The dashboard allows browser image requests to OneMap’s tile path only when street tiles are enabled. The outline appears only in offline mode. Street tile failures show a retry control. If retry fails, check the browser Network panel for the tile request status and ask IT to verify normal browser access to the OneMap domain. The app connects directly to OneMap under existing network controls. Map refreshes update markers without recentering after the operator pans or zooms. The offline fallback uses the [Natural Earth Singapore-area outline](https://www.naturalearthdata.com/about/terms-of-use/). After reviewing the OneMap terms and registering as required, add `--onemap-preview` to download street tiles for the fictional fixtures. For road-following routes with fictional stops, set the existing server-side `ONEMAP_API_TOKEN` and use `--onemap-preview-routes` instead. This enables OneMap street tiles and routing for mock trips. The blue line shows the calculated drive from the latest position to the verified destination. Grey segments show planned driving legs. The tracker has no recorded route history. The OneMap logo and attribution appear when its tiles are enabled.

### Enable authorised School Portal tracking

Start by using the offline map outline. Use the same School Portal credentials and optional Trip Details URL template already configured for Pax. The Trip Details approval must cover access to driver location fields. Keep the approved service-date options on your startup command. For example, this tests the current Singapore service date only.

```powershell
$sgNow = [datetimeoffset]::UtcNow.ToOffset([timespan]::FromHours(8))
& .\.venv\Scripts\python.exe -m SCHOOL.backend --live --date ($sgNow.ToString('yyyy-MM-dd')) --max-pages 3 --live-portal-tracking --confirm-pax-authorized
```

Open Daily Trips, retrieve that date, and choose **Track Vehicle** on any verified School trip on the current Singapore service date. Wait for two location checks and compare the marker and status message. Click a stop label for its full location and scheduled time. Close with the backdrop, Escape, or Close. The tracker returns focus to its button and stops polling. **Last successful check** is when Flask received the Trip Details response. The current portal schema supplies no verified GPS recording timestamp, speed, ignition or heading. A position that changes demonstrates that the reported coordinates changed. Its actual GPS age remains unknown. The tracker uses no Cartrack calls or fallback. The existing `--live-cartrack` option explicitly selects the legacy provider in a separate run.

### Enable OneMap for authorised live trips

To enable street tiles, address search and driving routes, obtain approval that covers transferring trip locations, driver coordinates and map viewport information to OneMap. Confirm any required data-owner or individual permissions under [OneMap's terms](https://www.onemap.gov.sg/legal/termsofuse.html). Register a OneMap account and issue an access token using the [official authentication instructions](https://www.onemap.gov.sg/apidocs/authentication). Set `ONEMAP_API_TOKEN` in the local server environment or the repository's ignored `.env`. Restart after rotating the token.

```powershell
& .\.venv\Scripts\python.exe -m SCHOOL.backend --live --live-portal-tracking --confirm-pax-authorized --live-onemap --confirm-onemap-data-transfer
```

The server sends a postal code or validated street query to [OneMap Search](https://www.onemap.gov.sg/apidocs/search). It accepts a single exact result. [OneMap Routing](https://www.onemap.gov.sg/apidocs/routing) receives coordinates and the driving mode only. Route distances and durations come from the provider's response. These are driving estimates. Live traffic coverage has not been verified. The browser requests street tiles only in the fictional preview or when live data transfer has been enabled. It receives neither the OneMap token nor Cartrack credentials.

The map uses valid portal node coordinates first. It accepts explicit latitude/longitude on a node or in its location object. It uses `current_sequence` to order stops and `passenger_action` for their roles. OneMap Search can fill missing endpoint coordinates using existing trip addresses. If a multi-stop route has unresolved order or coordinates, the app withholds the full driving route. It withholds the remaining drop-off estimate when progress through intermediate stops is unknown.

The panel shows the portal's pickup and drop-off times, distance and `eta_trip_duration` as supplied. OneMap remaining driving estimates are calculated separately from the latest reported coordinates and labelled with the GPS timestamp limitation. Live phase remains unverified by default. Add `--verified-pickup-flag` once the API owner confirms how `is_picked_up` applies to your trip categories. Unknown phases show separate estimates when the route has enough information. Location tracking is available for verified trips on today's Singapore service date regardless of trip status. For a finished trip, the marker is the latest reported driver position, whose timestamp is unavailable. Active estimates are limited to eligible active trips.

Portal position refreshes every **30 seconds** while the panel is open. Driving estimates refresh separately every **90 seconds**. Override the intervals with `--tracking-refresh-seconds` (15–300) and `--route-refresh-seconds` (30–600). Closing the panel cancels browser updates and stops new requests. Live tracking shares the `--pax-max-requests`, `--pax-requests-per-minute`, and `--pax-concurrency` Trip Details limits. Each tracking check reads Trip Details afresh and can supply Pax for later use in the same server session. GPS snapshots and routes are never logged or written to disk.

### Run the routing and refresh tests

```powershell
& .\.venv\Scripts\python.exe -m unittest discover -s tests
& .\.venv\Scripts\python.exe -m unittest discover -s SCHOOL/tests
node --test tests/test_vehicle_refresh.cjs tests/test_vehicle_map.cjs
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
