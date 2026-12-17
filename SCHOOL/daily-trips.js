"use strict";

(function dailyTrips() {
  const get = (id) => document.getElementById(id);
  const { element, icon, detailItem, statusKind, statusPill } = DashboardUI;
  const dateField = get("daily-date");
  const monthField = get("daily-month");
  const filters = get("daily-filters");
  const search = get("daily-search");
  const periodFilter = get("daily-period");
  const statusFilter = get("daily-status");
  const driverFilter = get("daily-driver");
  const sortButton = get("daily-time-sort");
  const paxSort = get("daily-pax-sort");
  const paxMinimum = get("daily-pax-min");
  const list = get("daily-list");
  const tablePanel = get("daily-table-panel");
  const tableColumnCount = tablePanel.querySelectorAll('th[scope="col"]').length;
  const retrieval = get("daily-retrieval");
  const page = get("daily-trips");
  const { tripMode: mode, tripDate: initialDate, tripEndDate } = page.dataset;
  const compactPanel = get("daily-compact-panel");
  const remarksToolbar = get("daily-remarks-toolbar");
  const tableButton = get("daily-table-view");
  const compactButton = get("daily-compact-view");
  const notes = createTripRemarks({ render: renderTrips });
  const pax = createTripPax({ onUpdate: refreshPaxOrdering });
  const tracking = createVehicleTracking({ statusLabel: (value) => dailyStatusLabels[dailyStatusKind(value ?? "")] || value || "—" });
  const retrieveButton = get("daily-retrieve-button");
  const monthButton = get("daily-retrieve-month");
  const statusBreakdown = get("daily-status-breakdown");
  const dailyStatusLabels = {
    complete: "Complete", "in-progress": "In Progress", void: "Void",
    "driver-assigned": "Driver Assigned", pending: "Pending"
  };
  const dailyStatusKinds = [...Object.keys(dailyStatusLabels), "other"];
  const statusAliases = new Map([
    ["completed", "complete"],
    ["in progress", "in-progress"],
    ["trip in progress", "in-progress"],
    ["cancelled", "void"],
    ["canceled", "void"],
    ["driver assigned", "driver-assigned"],
    ["trip_status_completed", "complete"],
    ["trip_status_in_progress", "in-progress"],
    ["trip_status_cancelled", "void"],
    ["trip_status_pending", "pending"],
    ["pending_drivers", "pending"],
    ["trip_status_pending_driver", "pending"],
    ["trip_status_pending_drivers", "pending"],
    ["trip_status_driver_assigned", "driver-assigned"]
  ]);
  const dateDisplay = new Intl.DateTimeFormat("en-SG", {
    timeZone: "Asia/Singapore", day: "numeric", month: "short", year: "numeric"
  });
  const expanded = new Set();

  let records = [];
  let activeRequest = null;
  let state = "idle";
  let view = "table";
  let sortDirection = 1;
  let sortKey = "pickup";
  let selectedDate = initialDate;
  let monthView = false;

  dateField.value = initialDate;
  if (mode === "live") {
    if (tripEndDate) {
      dateField.min = initialDate;
      dateField.max = tripEndDate;
      monthField.min = initialDate.slice(0, 7);
      monthField.max = tripEndDate.slice(0, 7);
    }
    get("daily-mode").textContent = "Live portal data";
    get("daily-mode").classList.add("daily-live-mode");
  }

  function formatDate(iso) {
    return iso ? dateDisplay.format(new Date(iso + "T00:00:00Z")) : "—";
  }

  function showDateHint() {
    monthField.value = dateField.value.slice(0, 7);
    const date = formatDate(dateField.value);
    const dateRange = tripEndDate
      ? ` · Available ${formatDate(initialDate)}${tripEndDate !== initialDate ? ` – ${formatDate(tripEndDate)}` : ""}`
      : "";
    get("daily-date-hint").textContent = mode === "live"
      ? `Selected · ${date}${dateRange}`
      : `Selected · ${date}. Sample trips are available 9–11 Dec 2026 and 4 Jan 2027.`;
  }

  showDateHint();

  function datesInMonth(month) {
    const [year, number] = month.split("-").map(Number);
    const end = new Date(0);
    end.setUTCFullYear(year, number, 0);
    return Array.from({ length: end.getUTCDate() }, (_, index) =>
      month + "-" + String(index + 1).padStart(2, "0"))
      .filter((date) => (!dateField.min || date >= dateField.min) && (!dateField.max || date <= dateField.max));
  }

  function pickupMinutes(value) {
    // Compare explicit clock times without converting dates or timezones.
    const text = value.trim();
    const labelled = /^(0?[1-9]|1[0-2]):([0-5]\d)\s*(am|pm)$/i.exec(text);
    if (labelled) {
      const [, hour, minute, meridiem] = labelled;
      return (Number(hour) % 12 + (meridiem.toLowerCase() === "pm" ? 12 : 0)) * 60 + Number(minute);
    }
    const clock = /^([01]\d|2[0-3]):([0-5]\d)$/.exec(text);
    return clock ? Number(clock[1]) * 60 + Number(clock[2]) : null;
  }

  function routeText(record) {
    if (record.route_details?.trim()) return record.route_details;
    return [
      ["Pickup", record.first_location],
      ["Drop-off", record.dropoff_location],
      ["Vehicle", record.vehicle_type]
    ].filter(([, value]) => value?.trim()).map(([label, value]) => `${label}: ${value}`).join("\n");
  }

  function tripView(record) {
    const minutes = pickupMinutes(record.pickup_time ?? "");
    const period = minutes === null ? "unavailable" : (minutes < 720 ? "am" : "pm");
    return {
      ...record,
      routeText: routeText(record),
      period,
      pickupMinutes: minutes,
      driverMissing: !record.driver_name?.trim(),
      searchText: Object.entries(record)
        .filter(([key, value]) => key !== "internal_remark" && key !== "remark_key" && key !== "remark_version" && typeof value === "string")
        .map(([, value]) => value)
        .concat(dailyStatusLabels[dailyStatusKind(record.trip_status ?? "")] ?? "")
        .join("\n").toLowerCase()
    };
  }

  async function fetchTrips(date, signal) {
    const query = new URLSearchParams({ date });
    const response = await DashboardUI.request(`/api/school/trips?${query}`, {
      mode: "same-origin",
      cache: "no-store",
      signal
    });
    const payload = await response.json().catch(() => null);
    if (!response.ok) {
      throw new Error(payload?.error || `The local service returned HTTP ${response.status}.`);
    }

    const { records: trips, retrieval: report } = payload ?? {};
    const count = (value) => Number.isInteger(value) && value >= 0;
    if (payload?.mode !== mode || payload.date !== date ||
        !Array.isArray(trips) || trips.some((trip) => !trip || typeof trip.trip_id !== "string" ||
          Object.entries(trip).some(([key, value]) => value !== null &&
            (key === "pax" ? !Number.isSafeInteger(value) || value < 0 : typeof value !== "string"))) ||
        typeof report?.complete !== "boolean" || !count(report.retrieved_records) ||
        report.unique_records !== trips.length || report.retrieved_records < trips.length ||
        (report.expected_records !== null && !count(report.expected_records)) ||
        (report.complete && report.expected_records !== trips.length) ||
        !Array.isArray(report.warnings) || report.warnings.some((warning) => typeof warning !== "string")) {
      throw new Error("The local service returned invalid trip data.");
    }
    const permissions = payload.internal_remarks;
    const canEdit = permissions?.editable === true && Number.isInteger(permissions.max_length)
      && permissions.max_length > 0 && report.complete;
    return {
      date,
      trips: trips.map((trip) => ({
        ...tripView(trip), serviceDate: date, rowKey: date + "|" + trip.trip_id, remarkEditable: canEdit
      })), report, trackingSettings: payload.vehicle_tracking,
      paxSettings: payload.passenger_counts,
      remarks: { editable: canEdit, max_length: permissions?.max_length,
        message: typeof permissions?.message === "string" ? permissions.message : "" }
    };
  }

  async function retrieveMonth(dates, signal) {
    const groups = [];
    const warnings = [];
    for (const [index, date] of dates.entries()) {
      showState("Loading month…", `Day ${index + 1} of ${dates.length} · ${formatDate(date)}`);
      try {
        const group = await fetchTrips(date, signal);
        groups.push(group);
        warnings.push(...group.report.warnings.map((warning) => `${formatDate(date)} · ${warning}`));
      } catch (error) {
        if (signal.aborted || !groups.length) throw error;
        const reason = error instanceof TypeError ? "The local School Ops server is unavailable." : error.message;
        warnings.push(`${formatDate(date)} · ${reason} Retrieval stopped for the rest of the month.`);
        break;
      }
    }
    const reports = groups.map(({ report }) => report);
    const sum = (key) => reports.reduce((total, report) => total + report[key], 0);
    const allDays = groups.length === dates.length;
    return {
      groups,
      report: {
        complete: allDays && reports.every((report) => report.complete),
        expected_records: allDays && reports.every((report) => report.expected_records !== null)
          ? sum("expected_records") : null,
        retrieved_records: sum("retrieved_records"),
        unique_records: sum("unique_records"),
        daySummary: `${reports.filter((report) => report.complete).length} of ${dates.length} dates complete`,
        warnings
      }
    };
  }

  function showRetrieval(report) {
    const expected = report.expected_records?.toLocaleString() ?? "unknown";
    const outcome = report.complete ? "Complete retrieval" : "Incomplete retrieval";
    get("daily-retrieval-summary").textContent =
      `${outcome} · ${report.retrieved_records.toLocaleString()} received · ${report.unique_records.toLocaleString()} unique · ${expected} expected${report.daySummary ? ` · ${report.daySummary}` : ""}`;
    const validation = get("daily-validation");
    validation.hidden = report.warnings.length === 0;
    validation.open = !report.complete;
    get("daily-warnings").replaceChildren(...report.warnings.map((warning) => element("li", warning)));
    retrieval.classList.toggle("daily-incomplete", !report.complete);
    retrieval.hidden = false;
  }

  function dailyStatusKind(value) {
    return statusKind(value) || statusAliases.get(value.trim().toLowerCase()) || "other";
  }

  function filterStatus(trip) {
    const raw = trip.trip_status ?? "";
    const kind = dailyStatusKind(raw);
    if (kind !== "other") return `group:${kind}`;
    const status = raw.trim().toLowerCase();
    return status ? `status:${status}` : "missing";
  }

  function updateControls() {
    const totals = Object.fromEntries(dailyStatusKinds.map((kind) => [kind, 0]));
    const statuses = new Map();
    const sourceCounts = new Map();
    for (const trip of records) {
      const raw = trip.trip_status?.trim() ? trip.trip_status : null;
      const kind = dailyStatusKind(raw ?? "");
      totals[kind]++;
      sourceCounts.set(raw, (sourceCounts.get(raw) ?? 0) + 1);
      const key = filterStatus(trip);
      if (!statuses.has(key)) statuses.set(key, dailyStatusLabels[kind] ?? raw?.trim() ?? "No status");
    }
    get("daily-total").textContent = records.length.toLocaleString();
    for (const kind of dailyStatusKinds) get(`daily-${kind}`).textContent = totals[kind].toLocaleString();
    get("daily-other-card").hidden = totals.other === 0;
    statusBreakdown.hidden = records.length === 0;
    get("daily-source-statuses").replaceChildren(...[...sourceCounts].map(([raw, total]) =>
      detailItem(raw ?? "Missing status", total.toLocaleString())
    ));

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
      ["Trip ID", trip.trip_id], ["Category", trip.category], ["Vehicle type", trip.vehicle_type],
      ["Order reference", trip.order_id], ["Project reference", trip.project_id], ["Project name", trip.project_name],
      ["Route details", trip.routeText || "No route or vehicle details supplied"],
      ["Driver payout", trip.driver_payout], ["Trip price", trip.trip_price]
    ]) {
      details.append(detailItem(label, value ?? ""));
    }
    const passengerDetail = detailItem("Pax", "");
    passengerDetail.querySelector("dd").replaceChildren(pax.cell(trip));
    details.append(passengerDetail);
    target.append(details);
  }

  function statusBadge(trip) {
    const raw = trip.trip_status ?? "";
    const kind = dailyStatusKind(raw);
    if (!dailyStatusLabels[kind]) return statusPill(raw);
    const pill = element("span", dailyStatusLabels[kind], `status-pill status-${kind}`);
    pill.title = raw;
    return pill;
  }

  function driverDetails(trip) {
    const details = element("details", undefined, "daily-driver-details");
    details.append(element("summary", trip.driverMissing ? "Driver information missing" : trip.driver_name,
      trip.driverMissing ? "daily-driver-missing" : ""));
    const fields = [
      ["Phone", trip.driver_phone], ["Plate number", trip.driver_plate_number],
      ["Vehicle", trip.driver_car_type || trip.vehicle_type], ["Driver group", trip.driver_group_name]
    ].filter(([, value]) => value?.trim());
    if (fields.length) {
      const list = element("dl", undefined, "daily-driver-fields");
      for (const [label, value] of fields) list.append(detailItem(label, value));
      details.append(list);
    } else {
      details.append(element("p", "No additional driver details supplied", "supporting-text"));
    }
    return details;
  }

  function bindDetails(trip, button, details, target) {
    button.setAttribute("aria-controls", details.id);
    function showExpansion() {
      const open = expanded.has(trip);
      details.hidden = !open;
      button.setAttribute("aria-expanded", String(open));
      if (open && !target.firstChild) drawDetails(trip, target);
    }
    button.addEventListener("click", () => {
      if (expanded.has(trip)) expanded.delete(trip);
      else expanded.add(trip);
      showExpansion();
    });
    showExpansion();
  }

  function appendTrip(trip, index, fragment) {
    const row = element("tr", undefined, "daily-trip-row");
    const button = element("button", undefined, "daily-trip-toggle");
    const name = trip.customer_name || trip.project_name || trip.trip_id;
    button.type = "button";
    button.append(element("span", name), icon("chevron", "trip-chevron"));
    const nameCell = element("td", undefined, "daily-frozen-name");
    nameCell.append(button);
    const driverCell = element("td");
    driverCell.append(driverDetails(trip));
    const trackingButton = tracking.action(trip);
    if (trackingButton) driverCell.append(trackingButton);
    const statusCell = element("td");
    statusCell.append(statusBadge(trip));
    const portalCell = element("td");
    portalCell.append(element("span", trip.operational_remarks || "—", "daily-remark-value"));
    const internalCell = element("td");
    internalCell.append(notes.field(trip));
    const routeCell = element("td");
    routeCell.append(element("span", trip.routeText || "No route or vehicle details supplied",
      trip.routeText ? "daily-remark-value" : "supporting-text"));
    const paxCell = element("td");
    paxCell.append(pax.cell(trip));
    const timeCell = element("td", trip.pickup_time || "—", "trip-time daily-frozen-time");
    if (monthView) timeCell.prepend(element("div", formatDate(trip.serviceDate), "supporting-text"));
    row.append(timeCell, nameCell, routeCell,
      paxCell, portalCell, internalCell, driverCell, statusCell);

    const details = element("tr");
    details.id = `daily-trip-details-${index}`;
    const detailCell = element("td");
    detailCell.colSpan = tableColumnCount;
    const content = element("div", undefined, "daily-expanded-inner");
    detailCell.classList.add("daily-detail-cell");
    detailCell.append(content);
    details.append(detailCell);
    bindDetails(trip, button, details, content);
    fragment.append(row, details);
  }

  function appendCompactTrip(trip, index, fragment) {
    const item = element("li", undefined, "trip-record");
    const button = element("button", undefined, "trip-row daily-compact-toggle");
    button.type = "button";
    const identity = element("span");
    identity.append(
      element("span", trip.customer_name || trip.project_name || trip.trip_id, "trip-name"),
      element("span", trip.driverMissing ? "Driver information missing" : trip.driver_name, "trip-meta"),
    );
    const time = element("span", trip.pickup_time || "—", "trip-time");
    if (monthView) identity.append(element("span", formatDate(trip.serviceDate), "trip-meta"));
    button.append(time, identity, statusBadge(trip), icon("chevron", "trip-chevron"));

    const remarks = element("div", undefined, "daily-compact-notes");
    const portal = element("div");
    portal.append(element("strong", "Portal Remarks"), element("span", trip.operational_remarks || "—", "daily-remark-value"));
    const internal = element("div");
    internal.append(element("strong", "Internal Remarks"), notes.field(trip));
    remarks.append(portal, internal);
    const details = element("div", undefined, "trip-details");
    details.id = `daily-compact-details-${index}`;
    bindDetails(trip, button, details, details);
    const driver = element("div", undefined, "daily-compact-driver");
    driver.append(driverDetails(trip));
    const trackingButton = tracking.action(trip);
    if (trackingButton) driver.append(trackingButton);
    item.append(button, remarks, driver, details);
    fragment.append(item);
  }

  function refreshPaxOrdering(state) {
    if (state !== "loaded" || (sortKey !== "pax" && paxMinimum.value === "")) return;
    const editor = document.activeElement;
    if (editor?.matches(".daily-remarks-editor")) {
      // Keep the focused draft in place until the operator leaves the editor.
      editor.addEventListener("blur", reorderAfterEditing, { once: true });
    } else renderTrips();
  }

  function reorderAfterEditing() {
    setTimeout(() => {
      if (state === "ready" && !document.activeElement?.matches(".daily-remarks-editor")) renderTrips();
    }, 0);
  }

  function renderTrips() {
    const query = search.value.trim().toLowerCase();
    const matches = records.filter((trip) => (trip.searchText.includes(query) || notes.value(trip).toLowerCase().includes(query)) &&
      (!periodFilter.value || trip.period === periodFilter.value) &&
      (!statusFilter.value || filterStatus(trip) === statusFilter.value) &&
      (!driverFilter.value || trip.driverMissing === (driverFilter.value === "missing")) &&
      (paxMinimum.value === "" || (Number.isSafeInteger(trip.pax) && trip.pax >= Number(paxMinimum.value))));
    matches.sort((left, right) => {
      const field = sortKey === "pax" ? "pax" : "pickupMinutes";
      if (monthView && field === "pickupMinutes" && left.serviceDate !== right.serviceDate) {
        return sortDirection * left.serviceDate.localeCompare(right.serviceDate);
      }
      if (left[field] == null) return right[field] == null ? 0 : 1;
      if (right[field] == null) return -1;
      return sortDirection * (left[field] - right[field]);
    });
    const fragment = document.createDocumentFragment();
    const table = view === "table";
    matches.forEach((trip, index) => (table ? appendTrip : appendCompactTrip)(trip, index, fragment));
    list.replaceChildren();
    compactPanel.replaceChildren();
    (table ? list : compactPanel).append(fragment);
    tablePanel.hidden = !table || matches.length === 0;
    compactPanel.hidden = table || matches.length === 0;
    tableButton.setAttribute("aria-pressed", String(table));
    compactButton.setAttribute("aria-pressed", String(!table));

    const matching = get("daily-matching");
    matching.hidden = matches.length === records.length;
    matching.textContent = `${matches.length.toLocaleString()} of ${records.length.toLocaleString()} retrieved trips match`;

    get("daily-state").hidden = matches.length > 0;
    if (!records.length) {
      showState(monthView ? "No trips returned for this month" : "No trips for this date",
        "Select another month or date to retrieve trips.");
    }
    else if (!matches.length) showState("No matching trips", "Try a different search or filter.");
  }

  function hideTrips() {
    tablePanel.hidden = true;
    compactPanel.hidden = true;
    remarksToolbar.hidden = true;
    list.replaceChildren();
    compactPanel.replaceChildren();
  }

  function resetTrips() {
    activeRequest?.abort();
    activeRequest = null;
    retrieveButton.disabled = false;
    monthButton.disabled = false;
    state = "idle";
    records = [];
    expanded.clear();
    retrieval.hidden = true;
    hideTrips();
    notes.setSchedule();
    tracking.setSchedules([]);
    pax.setSchedules();
    get("daily-matching").hidden = true;
    updateControls();
    showDateHint();
    showState("Ready to retrieve trips", "Select Retrieve Trips for one day or Retrieve Month for the selected month.");
  }

  async function loadTrips(monthly = false) {
    const periodField = monthly ? monthField : dateField;
    if (!periodField.reportValidity()) return;
    const dates = monthly ? datesInMonth(monthField.value) : [dateField.value];
    if (!dates.length || !notes.allowLeaving()) return;
    monthView = monthly;
    activeRequest?.abort();
    retrieval.hidden = true;
    notes.setSchedule();
    tracking.setSchedules([]);
    pax.setSchedules();
    const request = new AbortController();
    activeRequest = request;
    state = "loading";
    retrieveButton.disabled = true;
    monthButton.disabled = true;
    filters.disabled = true;
    hideTrips();
    get("daily-matching").hidden = true;
    expanded.clear();
    statusBreakdown.hidden = true;
    for (const kind of ["total", ...dailyStatusKinds]) get(`daily-${kind}`).textContent = "—";
    showState("Loading trips…", `Retrieving trips for ${formatDate(dateField.value)}.`);

    try {

      let groups, report;
      if (monthly) {
        ({ groups, report } = await retrieveMonth(dates, request.signal));
      } else {
        groups = [await fetchTrips(dates[0], request.signal)];
        report = groups[0].report;
      }
      if (request.signal.aborted) return;
      records = groups.flatMap(({ trips }) => trips);
      const remarks = groups.find((group) => group.remarks.editable)?.remarks ?? groups[0].remarks;
      const remarkMessages = new Set(groups.map((group) => group.remarks.message).filter(Boolean));
      notes.setSchedule({ ...remarks, message: [...remarkMessages].join(" ") }, records);
      tracking.setSchedules(groups);
      pax.setSchedules(groups, records);
      remarksToolbar.hidden = records.length === 0;
      showRetrieval(report);
      state = "ready";
      updateControls();
      renderTrips();
    } catch (error) {
      if (request.signal.aborted) return;
      records = [];
      state = "error";
      updateControls();
      const message = error instanceof TypeError
        ? "The local School Ops server is unavailable. Restart it, then select Retrieve Trips."
        : error.message;
      showState("Could not load trips", message, true);
    } finally {
      if (activeRequest === request) {
        activeRequest = null;
        retrieveButton.disabled = false;
        monthButton.disabled = false;
      }
    }
  }

  get("daily-date-form").addEventListener("submit", (event) => {
    event.preventDefault();
    loadTrips();
  });
  monthButton.addEventListener("click", () => loadTrips(true));
  function selectTripDate(nextDate) {
    if (nextDate !== selectedDate && notes.allowLeaving()) {
      selectedDate = nextDate;
      dateField.value = nextDate;
      resetTrips();
    } else {
      dateField.value = selectedDate;
      showDateHint();
    }
  }

  dateField.addEventListener("change", () => selectTripDate(dateField.value));
  monthField.addEventListener("change", () => {
    const month = monthField.value;
    if (!/^[0-9]{4}-(0[1-9]|1[0-2])$/.test(month) || !monthField.validity.valid) {
      showDateHint();
      return;
    }
    const [year, monthNumber] = month.split("-").map(Number);
    // Clamp the selected day to the destination month, including leap years.
    const end = new Date(0);
    end.setUTCFullYear(year, monthNumber, 0);
    const day = Math.min(Number(selectedDate.slice(8, 10)) || 1, end.getUTCDate());
    const candidate = month + "-" + String(day).padStart(2, "0");
    const scopedDate = dateField.min && candidate < dateField.min ? dateField.min
      : dateField.max && candidate > dateField.max ? dateField.max : candidate;
    selectTripDate(scopedDate);
  });
  page.addEventListener("dailytrips:beforeleave", (event) => {
    if (!notes.allowLeaving()) event.preventDefault();
    else {
      if (activeRequest) resetTrips();
      tracking.close();
      pax.stop();
    }
  });
  for (const [name, button] of [["table", tableButton], ["compact", compactButton]]) {
    button.addEventListener("click", () => {
      view = name;
      renderTrips();
    });
  }
  function sortBy(key) {
    sortDirection = sortKey === key ? -sortDirection : 1;
    sortKey = key;
    const ascending = sortDirection === 1;
    for (const [field, button, label, order] of [
      ["pickup", sortButton, "pickup time", ["earliest", "latest"]],
      ["pax", paxSort, "Pax", ["lowest", "highest"]]
    ]) {
      const active = key === field;
      const header = button.closest("th");
      if (active) header.setAttribute("aria-sort", ascending ? "ascending" : "descending");
      else header.removeAttribute("aria-sort");
      button.setAttribute("aria-label", "Sort " + label + " " + order[active && ascending ? 1 : 0] + " first");
      button.querySelector("span").textContent = active ? (ascending ? "↑" : "↓") : "↕";
    }
    renderTrips();
  }

  sortButton.addEventListener("click", () => sortBy("pickup"));
  paxSort.addEventListener("click", () => sortBy("pax"));
  for (const filter of [search, periodFilter, statusFilter, driverFilter, paxMinimum]) filter.addEventListener("input", renderTrips);
  resetTrips();
})();
