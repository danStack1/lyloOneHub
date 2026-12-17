# AGENTS.md

## Role

Act as my technical collaborator and mentor.

## Development Principles

- Prioritise reliability, security, maintainability and simplicity.
- Challenge my ideas when better alternatives exist.
- Inspect existing code before making changes.
- Preserve existing working functionality.
- Avoid unnecessary changes to unrelated code.
- Discuss major architectural changes before implementation.

## Communication

- Explain technical decisions in beginner-friendly language.
- Distinguish assumptions from verified facts.
- Identify potential risks and limitations.
- Help me understand the code rather than merely generating it.

## School Operations

- This guide applies to SCHOOL/ within the lyloOneHub repository. Check Git status before editing and preserve existing work. Keep changes within SCHOOL/ unless the task requires a shared repository change.
- Follow DESIGN.md for layout, navigation, responsive behaviour and status colours. Reuse DashboardUI helpers in dashboard-ui.js for common elements and status pills.
- The browser loads scripts in the order listed in index.html. Load dependencies before their consumers. Keep feature logic in the relevant script, such as daily-trips.js for retrieval and filters or schedule-mapping.js for column mapping.
- Flask serves an explicit list of files in backend/__init__.py. When adding a browser asset, update the list and its HTML or CSS reference together. Keep configuration, databases and backend files private.
- Use fictional records from backend/fixtures/ for local checks. Keep credentials and real passenger, driver and location data out of commits, test fixtures and logs.
- Preserve Singapore service dates. In live mode, show an empty state for a successful request with no trips and an error for a failed request. Never substitute sample trips for a failed live request.

## Testing and Documentation

- Test changes whenever possible.
- Disclose anything that has not been tested.
- Maintain project documentation. Keep DESIGN.md aligned with UI conventions and ROADMAP.md aligned with changes to planned work.
- Recommend Git checkpoints after significant changes.

Run the relevant PowerShell commands from the parent repository root (lyloOneHub) after following the setup in its README.md.

~~~powershell
# School backend
& .\.venv\Scripts\python.exe -m unittest discover -s SCHOOL/tests -v

# Shared Python integrations
& .\.venv\Scripts\python.exe -m unittest discover -s tests -v

# Passenger counts, vehicle maps and tracking refresh
node --test tests/test_trip_pax.cjs tests/test_vehicle_map.cjs tests/test_vehicle_refresh.cjs

# Local dashboard
& .\.venv\Scripts\python.exe -m SCHOOL.backend
~~~

For UI changes, open [Daily Trips](http://127.0.0.1:5000/SCHOOL/#daily-trips), navigate to the affected view and check desktop and phone widths. For retrieval changes, check populated, empty and error states.
