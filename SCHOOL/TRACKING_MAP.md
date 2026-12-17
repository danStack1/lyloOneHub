# Track Driver routing

Run these commands in PowerShell at the SCHOOL folder. Plain startup keeps the existing simulated routing. Opening a panel with Mapbox enabled can still count as a web map load.

## Check with fictional data

Run the offline tests first. They substitute fictional responses for Directions and do not contact Mapbox.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
node --test tests/test_trip_pax.cjs tests/test_vehicle_map.cjs tests/test_vehicle_refresh.cjs tests/tracking-map.test.cjs
```

For an interactive preview with real provider requests and fictional coordinates, run

```powershell
.\.venv\Scripts\python.exe -m backend --mapbox-preview-routes --onemap-preview-routes
```

Open http://127.0.0.1:5000/SCHOOL/ and retrieve 2026-12-10. Track DEMO-003. Check the solid approach line and dashed planned route through the intermediate stop. Confirm that vehicle updates preserve manual zoom and closing the panel stops polling. To test fallback without sending Directions requests, set MAPBOX_DIRECTIONS_LIMIT to 0 in the process environment before starting the preview. Remove that override afterwards.

## Enable live routing

Add --live-mapbox to the existing authorised --live --live-portal-tracking command. This sends ordered driver and stop coordinates to Mapbox. Include --live-onemap --confirm-onemap-data-transfer only when OneMap transfer is authorised. OneMap fallback requires ONEMAP_API_TOKEN and may use OneMap Search for missing endpoints. Leave --verified-pickup-flag off until portal pickup semantics have been verified. Unknown progress shows scenarios, with no active ETA.

Set MAP_PROVIDER=mapbox and MAPBOX_PUBLIC_TOKEN in the repository .env. If the public token has browser URL restrictions, configure MAPBOX_DIRECTIONS_TOKEN separately for backend use. Only the public token is included in the dashboard. Keep credentials out of Git.

## Budget and operation

The defaults are MAPBOX_DIRECTIONS_LIMIT=90000 and MAPBOX_LOADS_LIMIT=45000. You can reduce each independently, including to zero. Higher values are clamped. The limits count today and the previous 31 UTC dates. Reservations are atomic, include failed attempts and survive restarts. An unreadable ledger blocks new requests. The ledger stores daily counts only, in %LOCALAPPDATA%\LyloOneHub\mapbox-usage.sqlite3 on Windows. Preserve it when moving the service.

Compare the Mapbox account's existing usage and any other applications with https://www.mapbox.com/pricing before enabling external requests. Set lower limits to leave room for untracked usage. Separate servers or Windows users have separate ledgers. Requests outside this service, prior usage and provider-side billing adjustments are outside these controls.

Each update can use one Directions request per eligible leg, up to three for an unknown phase. Ordered intermediate stops share a request. GPS updates default to 30 seconds. Road estimates normally refresh after 90 seconds and at least 20 metres of movement. Phase or stop changes trigger an earlier recalculation. Closing the panel aborts browser requests and cancels timers. A request already dispatched by Flask can still finish and counts against the budget.
