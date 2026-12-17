# School Operations on a Windows intranet

**This release is a fictional pilot.** Waitress serves the existing Flask dashboard with mock trips, Pax, tracking and routes only. Use fictional remarks only. Everyone reaching the pilot can read and edit its saved notes. There is no staff login inside Flask. Never publish the server on the internet or GitHub Pages.

## Install on a company-managed Windows host

Use a maintained Windows machine, PowerShell, 64-bit Python 3.11 or 3.12 with pip, a recent Edge or Chrome browser with cookies enabled and Git for updates. Node.js 22 or newer is needed only for JavaScript tests. Use a dedicated least-privilege Windows account, a local disk and a reviewed checkout. Run from the directory containing SCHOOL and requirements.txt. Substitute your checkout path.

~~~powershell
Set-Location 'C:\Users\LA230064\Documents\lyloOneHub'
if (-not (Test-Path .\.venv\Scripts\python.exe)) { py -3 -m venv .venv }
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
& .\.venv\Scripts\python.exe -m unittest discover -s tests
& .\.venv\Scripts\python.exe -m unittest discover -s SCHOOL/tests
node --test tests/test_trip_pax.cjs tests/test_vehicle_map.cjs tests/test_vehicle_refresh.cjs
~~~

If the Python launcher is unavailable, use python -m venv .venv with an installed supported interpreter. Resolve any failed tests before starting the server. No portal account or .env is needed.

## Start and stop

~~~powershell
& .\.venv\Scripts\python.exe -m SCHOOL.backend.deploy
~~~

Leave the window open. In another PowerShell window run

~~~powershell
Invoke-RestMethod 'http://127.0.0.1:8080/api/health'
Start-Process 'http://127.0.0.1:8080/SCHOOL/#daily-trips'
~~~

Expect status ok and mode mock. Stop with Ctrl+C in the first window. To change the port append --port 8081 and use that port in both URLs. The existing local Flask development command remains available as & .\.venv\Scripts\python.exe -m SCHOOL.backend on its own port. Never forward that development server through a proxy.

Waitress runs one process with eight threads, debug and reload off. Run only one instance per pilot. For unattended operation, have IT supervise the same command as a Windows service under the dedicated account with an explicit working directory and database path. Do not give that account portal secrets.

## Verify independent dashboards

1. Open two browser profiles or separate tabs. In Daily Trips retrieve 10 Dec 2026 in one and 4 Jan 2027 in the other. Change search and filters independently.
2. Load 10 Dec in both. Load Pax and open Track Driver or Track Vehicle for an eligible demo row. Both panels should work independently. The demo intentionally includes unavailable counts and one failed Pax lookup.
3. Edit the same note in both before either saves. Save in one and then the other. The second should keep the draft and show a conflict. No part of that conflicting batch is saved. Copy drafts to an approved temporary workspace before retrieving again, review the winning edit and merge manually. Never put real information in the pilot.
4. Restart and retrieve again to check saved notes. Unsaved text lives only in the open page. Closing or refreshing can discard it. Ask users to finish edits before maintenance.

Signed browser cookies and random per-page keys isolate dashboard state. They do not establish employee identity. State expires on restart, after eight idle hours or eviction beyond 256 dashboards. Retrieve again after expiry. Provider quotas and concurrency ceilings remain shared across the process.

## Intranet and HTTPS

Prefer a dedicated internal DNS name and an IT-managed HTTPS reverse proxy on the same computer. Example for IT after the proxy is configured

~~~powershell
& .\.venv\Scripts\python.exe -m SCHOOL.backend.deploy --proxy-host school.example.internal --port 8080
~~~

* Replace the example name with the exact approved DNS host. Terminate HTTPS on port 443 with an enterprise-trusted certificate. Proxy all paths, including /api/health and /api/school/, to http://127.0.0.1:8080. Preserve the external Host and Origin, cookies and X-School-Dashboard. Use the external HTTPS URL for health checks in this mode. Waitress describes the external scheme as HTTPS and Flask issues Secure cookies. Waitress itself does not terminate TLS.
* Use [IIS Windows Authentication](https://learn.microsoft.com/en-us/iis/configuration/system.webserver/security/authentication/windowsauthentication/) or an approved SSO gateway. Disable anonymous access, explicitly allow the School Operations group and deny everyone else on every path. Strip incoming identity and forwarding headers. Flask does not trust asserted employee names. The proxy-host switch is not authentication. Restrict local host access too. Test denied users, approved users, logout, cookie handling, request limits and origin checks.
* Disable proxy caching and request/response body logging. Never log notes, tokens, customer records or GPS positions. Monitor availability and error counts. Restrict listeners to managed clients and have IT review network ACLs, TLS and patching. Never forward the port through a public router.

For an IT-approved isolated **fictional HTTP test only**, a direct private binding is possible with --host 10.20.30.40 --port 8080 using the server's actual assigned RFC1918 IPv4 address. Clients use that exact IP. This exposes the demo to anyone who can reach that listener. No wildcard, public IP or combined private binding and proxy mode is supported. No firewall changes are made by the app.

See [Waitress proxy guidance](https://docs.pylonsproject.org/projects/waitress/en/stable/reverse-proxy.html) and [server options](https://docs.pylonsproject.org/projects/waitress/en/stable/arguments.html).

## SQLite and recovery

The pilot creates %LOCALAPPDATA%\LyloOneHub\SchoolRemarks\intranet-demo\mock-remarks.sqlite3 on first save. It does not share the development database. To choose a different parent, set the following before startup in the server's shell or service environment.

~~~powershell
$env:SCHOOL_REMARKS_DIR = 'C:\ProgramData\LyloOneHub\SchoolRemarks'
~~~

The intranet-demo subdirectory is appended automatically. Use a local NTFS folder outside the checkout and web roots. Give the service account modify access and restrict other access to authorised administrators. Avoid OneDrive, SMB and network shares. Changing the directory does not move data.

Each operation closes its own connection. Reads use a snapshot. Writes reserve the SQLite writer for up to five seconds of lock waiting, compare revision tokens and commit or roll back the entire batch. A cleared note still has a revision. Existing notes start at version 0 and the revision table is added on first save. Do not run an older writer alongside this release.

### Backup and restore

Stop Waitress and other writers first. Run in the checkout as the same account with the same environment. Replace the backup directory with a protected, encrypted location approved by IT. Use the [SQLite backup API](https://www.sqlite.org/backup.html) and check the copy.

~~~powershell
$root = if ($env:SCHOOL_REMARKS_DIR) { $env:SCHOOL_REMARKS_DIR } else { Join-Path $env:LOCALAPPDATA 'LyloOneHub\SchoolRemarks' }
$db = Join-Path $root 'intranet-demo\mock-remarks.sqlite3'
if (-not (Test-Path -LiteralPath $db)) { throw 'No pilot database found. Verify the account and folder.' }
$folder = 'C:\ProgramData\LyloOneHub\Backups'
New-Item -ItemType Directory -Path $folder -Force | Out-Null
$backup = Join-Path $folder ("pilot-{0}.sqlite3" -f (Get-Date -Format 'yyyyMMdd-HHmmss'))
@'
import pathlib, sqlite3, sys
source, target = map(pathlib.Path, sys.argv[1:])
with target.open("xb"):
    pass
src = sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)
dst = sqlite3.connect(target)
src.backup(dst)
result = dst.execute("PRAGMA integrity_check").fetchall()
src.close()
dst.close()
if result != [("ok",)]:
    raise SystemExit("Backup check failed")
print("Backup verified")
'@ | & .\.venv\Scripts\python.exe - $db $backup
~~~

Retain verified off-host copies under company retention rules. For recovery, stop writers, archive the entire old intranet-demo folder including any journal files, create a fresh folder with the same permissions and copy a verified backup into it as mock-remarks.sqlite3. Restart, verify expected notes and test an edit before reopening. Rehearse restoration periodically.

### Updates and migration

Before upgrading, save drafts, stop the service, record the current Git revision and back up notes. Run git status --short and git fetch origin --tags. Preserve any local changes. Use a separate clean checkout of the reviewed GitHub release or commit, recreate its virtual environment and repeat the tests. Verify that the release actually contains the deployment files. Point the service at the new checkout with the same storage path. Test health, access controls, notes, Pax and tracking. Roll back to the previous release and matching backup if necessary. Never commit secrets or databases.

If sustained lock contention or multiple application processes become necessary, migrate the RemarksStore interface to PostgreSQL. Freeze writes, export all three tables including cleared revisions, preserve unique keys and timestamps, import into a staging database, compare counts and test concurrent insert, update and delete conflicts. Use conditional writes or row locks with unique constraints in one transaction. Test rollback and restore before cutover. Multiple processes will also require coordinated dashboard state, signing keys and provider quotas.

## Before any live staff deployment

This entry point has no live switch. Live support requires a separate reviewed implementation. Obtain written approval for date ranges, endpoints, data transfers, request budgets, tracking scope and local note retention. Require enforced employee identity, role-based authorisation, secure auditing, revocation, encrypted backups and recovery procedures. Use dedicated scoped service credentials from a server-side managed secret store with rotation. Never share a personal browser token or cookie. Keep existing date, vehicle and trip checks. Verify unauthorised access fails closed and confirm privacy and security approval before enabling live data.
