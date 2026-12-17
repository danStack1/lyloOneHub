"""Short-lived per-browser and per-tab state. Provider budgets stay application-wide."""

import re
from collections import OrderedDict
from secrets import token_hex
from threading import Lock
from time import monotonic

from flask import abort, g, request, session


class Dashboard:
    def __init__(self):
        self.tracking = {}
        self.latest_fix = {}
        self.pax_schedules = {}
        self.pax_cache = {}
        self.remarks = {}
        self.versions = {}
        self.lock = Lock()


def install_dashboard_state(app):
    app.config.update(SECRET_KEY=token_hex(32), SESSION_COOKIE_NAME="school_dashboard",
                      SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")
    dashboards = OrderedDict()
    lock = Lock()

    @app.before_request
    def identify_dashboard():
        # Establish the signed browser cookie before tabs start requesting trips.
        if request.endpoint == "school_dashboard":
            if "browser" not in session:
                session["browser"] = token_hex(24)
            return
        if not request.path.startswith("/api/school/"):
            return
        tab = request.headers.get("X-School-Dashboard", "")
        if tab and not re.fullmatch("[a-f0-9]{32}", tab):
            abort(400)
        if "browser" not in session:
            session["browser"] = token_hex(24)
        key = session["browser"], tab
        with lock:
            now = monotonic()
            while dashboards and next(iter(dashboards.values()))[0] < now - 8 * 3600:
                dashboards.popitem(last=False)
            existing = dashboards.pop(key, None)
            g.dashboard = existing[1] if existing else Dashboard()
            dashboards[key] = (now, g.dashboard)
            if len(dashboards) > 256:
                dashboards.popitem(last=False)
