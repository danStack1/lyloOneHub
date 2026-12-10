"use strict";

(function dailyTrips() {
  const get = (id) => document.getElementById(id);
  const { element, icon, detailItem, statusKinds, statusKind, statusPill } = DashboardUI;
  const dateField = get("daily-date");
  const filters = get("daily-filters");
  const search = get("daily-search");
  const periodFilter = get("daily-period");
  const statusFilter = get("daily-status");
  const list = get("daily-list");
  const expanded = new Set();

  let records = [];
  let activeRequest = null;
  let state = "idle";

  // A fixture date gives local testers a populated view on first launch.
  dateField.value = "2026-12-10";

  const text = (value) => typeof value === "string" || typeof value === "number" ? String(value) : "";

  function tripView(record) {
    // Only the mock scheduling field determines pickup time and AM/PM.
    const mock = record.mock_details ?? {};
    const time = text(mock.scheduled_pickup_time);
    const scheduled = /^(?:[01]\d|2[0-3]):[0-5]\d$/.test(time);
    const trip = {
      id: text(record.id),
      name: text(record.customer_details?.name),
      vertical: text(record.business_vertical),
      category: text(record.category),
      tier: text(record.car_service_tier),
      created: text(record.created_at),
      date: text(mock.trip_date),
      status: text(mock.trip_status),
      driver: text(mock.driver_name),
      time: scheduled ? time : "",
      period: scheduled ? (Number(time.slice(0, 2)) < 12 ? "am" : "pm") : "unavailable",
      pickup: text(mock.pickup_location),
      dropoff: text(mock.dropoff_location),
      warnings: Array.isArray(mock.operational_warnings) ? mock.operational_warnings.map(text).filter(Boolean) : []
    };
    trip.searchText = Object.values(trip).flat().join("\n").toLowerCase();
    return trip;
  }

  async function fetchTrips(date, signal) {
    const rows = [];
    const pageSize = 20;
    let expectedTotal;

    // Read every page before replacing the list so filters and counts cover the whole date.
    for (let pageNumber = 1; ; pageNumber++) {
      const response = await fetch("/api/school/trips", {
        method: "POST",
        mode: "same-origin",
        credentials: "omit",
        cache: "no-store",
        headers: { "Content-Type": "application/json" },
        signal,
        body: JSON.stringify({
          business_vertical: ["school"],
          display_swat_trip: false,
          end_date: date,
          location_violation_only: false,
          pageNumber,
          pageSize,
          start_date: date,
          urgent_only: false
        })
      });
      const payload = await response.json().catch(() => null);
      if (!response.ok) throw new Error(payload?.error || `The local service returned HTTP ${response.status}.`);
      const { lists, pagination } = payload?.data ?? {};
      if (!Array.isArray(lists) || !Number.isInteger(pagination?.total) ||
          pagination.total < 0 || pagination.pageNumber !== pageNumber ||
          pagination.pageSize !== pageSize || typeof pagination.hasNextPage !== "boolean") {
        throw new Error("The local service returned an invalid trip page.");
      }

      expectedTotal ??= pagination.total;
      rows.push(...lists);
      if (pagination.total !== expectedTotal || rows.length > expectedTotal ||
          pagination.hasNextPage !== (rows.length < expectedTotal) ||
          (pagination.hasNextPage && lists.length === 0)) {
        throw new Error("The trip pages did not match the total. Try refreshing.");
      }
      if (!pagination.hasNextPage) return rows.map(tripView);
    }
  }

  function filterStatus(trip) {
    const status = trip.status.trim().toLowerCase();
    return status ? `status:${status}` : "missing";
  }

  function updateControls() {
    const totals = { pending: 0, complete: 0, void: 0 };
    const statuses = new Map();
    for (const trip of records) {
      const kind = statusKind(trip.status);
      if (kind) totals[kind]++;
      const key = filterStatus(trip);
      if (!statuses.has(key)) statuses.set(key, trip.status.trim() || "No status");
    }
    get("daily-total").textContent = records.length.toLocaleString();
    for (const kind of statusKinds) get(`daily-${kind}`).textContent = totals[kind].toLocaleString();

    const selected = statusFilter.value;
    statusFilter.replaceChildren(new Option("All statuses", ""));
    for (const [key, label] of statuses) statusFilter.add(new Option(label, key));
    if (statuses.has(selected)) statusFilter.value = selected;
    filters.disabled = state !== "ready" || records.length === 0;
  }

  function showState(title, message, isError = false) {
    const panel = get("daily-state");
    panel.hidden = false;
    panel.classList.toggle("daily-error", isError);
    get("daily-state-heading").textContent = title;
    get("daily-state-message").textContent = message;
  }

  function drawDetails(trip, target) {
    const details = element("dl", undefined, "detail-grid");
    for (const [label, value] of [
      ["Trip ID", trip.id], ["Category", trip.category], ["Service tier", trip.tier],
      ["Trip date", trip.date], ["Scheduled pickup", trip.time || "Unavailable"], ["Created at", trip.created],
      ["Driver", trip.driver || "Unassigned"], ["Pickup location", trip.pickup], ["Drop-off location", trip.dropoff]
    ]) {
      details.append(detailItem(label, value));
    }
    if (trip.warnings.length) {
      const warning = element("div");
      const warnings = element("ul", undefined, "daily-warnings");
      warnings.append(...trip.warnings.map((message) => element("li", message)));
      const description = element("dd");
      description.append(warnings);
      warning.append(element("dt", "Operational warnings"), description);
      details.append(warning);
    }
    target.append(details);
  }

  function tripRow(trip, index) {
    const item = element("li", undefined, "trip-record");
    const button = element("button", undefined, "trip-row");
    const details = element("div", undefined, "trip-details");
    details.id = `daily-trip-details-${index}`;
    button.type = "button";
    button.setAttribute("aria-controls", details.id);

    const identity = element("span");
    const meta = element("span", undefined, "trip-meta");
    const driver = trip.driver || "Unassigned";
    meta.append(element("span", trip.category || trip.tier || "School trip"),
      element("span", driver, trip.driver ? "" : "unassigned"));
    identity.append(element("span", trip.name || trip.id || "School trip", "trip-name"), meta);

    const warning = element("span", undefined, "trip-warning");
    if (trip.warnings.length) {
      warning.title = trip.warnings.join("\n");
      warning.append(icon("warning"), element("span", "Operational warning", "visually-hidden"));
    }
    button.append(element("span", trip.time || "—", "trip-time"), identity,
      warning, statusPill(trip.status), icon("chevron", "trip-chevron"));

    function showExpansion() {
      const open = expanded.has(trip);
      details.hidden = !open;
      button.setAttribute("aria-expanded", String(open));
      if (open && !details.firstChild) drawDetails(trip, details);
    }
    button.addEventListener("click", () => {
      if (expanded.has(trip)) expanded.delete(trip);
      else expanded.add(trip);
      showExpansion();
    });
    showExpansion();
    item.append(button, details);
    return item;
  }

  function renderTrips() {
    const query = search.value.trim().toLowerCase();
    const matches = records.filter((trip) => trip.searchText.includes(query) &&
      (!periodFilter.value || trip.period === periodFilter.value) &&
      (!statusFilter.value || filterStatus(trip) === statusFilter.value));
    list.replaceChildren(...matches.map(tripRow));
    list.hidden = matches.length === 0;

    const matching = get("daily-matching");
    matching.hidden = matches.length === records.length;
    matching.textContent = `${matches.length.toLocaleString()} of ${records.length.toLocaleString()} trips match`;

    get("daily-state").hidden = matches.length > 0;
    if (!records.length) showState("No trips for this date", "Choose another date and refresh.");
    else if (!matches.length) showState("No matching trips", "Try a different search or filter.");
  }

  async function loadTrips() {
    activeRequest?.abort();
    if (!dateField.value) {
      dateField.reportValidity();
      records = [];
      state = "idle";
      updateControls();
      list.hidden = true;
      list.replaceChildren();
      get("daily-matching").hidden = true;
      showState("Choose a trip date", "Refresh Trips retrieves the selected date.");
      return;
    }

    const request = new AbortController();
    activeRequest = request;
    state = "loading";
    filters.disabled = true;
    list.hidden = true;
    list.replaceChildren();
    get("daily-matching").hidden = true;
    expanded.clear();
    for (const kind of ["total", ...statusKinds]) get(`daily-${kind}`).textContent = "—";
    showState("Loading trips…", `Retrieving all trips for ${dateField.value}.`);

    try {
      const loaded = await fetchTrips(dateField.value, request.signal);
      if (request.signal.aborted) return;
      records = loaded;
      state = "ready";
      updateControls();
      renderTrips();
    } catch (error) {
      if (request.signal.aborted) return;
      records = [];
      state = "error";
      updateControls();
      const message = error instanceof TypeError
        ? "Check that the local Flask server is running, then refresh."
        : error.message;
      showState("Could not load trips", message, true);
    }
  }

  get("daily-date-form").addEventListener("submit", (event) => {
    event.preventDefault();
    loadTrips();
  });
  dateField.addEventListener("change", loadTrips);
  for (const filter of [search, periodFilter, statusFilter]) filter.addEventListener("input", renderTrips);
  get("daily-trips").addEventListener("dailytrips:open", () => {
    if (state === "idle") loadTrips();
  });
})();
