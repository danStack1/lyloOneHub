"use strict";

(function arrangementsPage() {
  const get = (id) => document.getElementById(id);
  const { element, icon, detailItem } = DashboardUI;
  const root = get("arrangements");
  const search = get("arrangement-search");
  const weekday = get("arrangement-weekday");
  const driver = get("arrangement-driver");
  const category = get("arrangement-category");
  const unassigned = get("arrangement-unassigned-only");
  const tablePanel = get("arrangement-table-panel");
  const compactPanel = get("arrangement-compact-panel");
  const tableBody = get("arrangement-rows");
  const tableView = get("arrangement-table-view");
  const compactView = get("arrangement-compact-view");

  const days = {
    mon: ["Mon", "Monday"], tue: ["Tue", "Tuesday"], wed: ["Wed", "Wednesday"],
    thu: ["Thu", "Thursday"], fri: ["Fri", "Friday"], sat: ["Sat", "Saturday"], sun: ["Sun", "Sunday"]
  };
  const labels = {
    upcoming: ["Upcoming Arrangements", "Review school transportation schedules that are due to start."],
    ongoing: ["Ongoing Arrangements", "Manage active school transportation schedules."]
  };
  const columns = [
    { key: "weekdays", label: "Days", size: "col-days", frozen: "frozen-days" },
    { key: "nameDetails", label: "Name with details", size: "col-name", frozen: "frozen-name" },
    { key: "time", label: "Time", size: "col-narrow", numeric: true },
    { key: "driver", label: "Driver" },
    { key: "driverPayout", label: "Driver Payout", numeric: true },
    { key: "merchantPrice", label: "Merchant Price", numeric: true },
    { key: "category", label: "Category" },
    { key: "details", label: "Details", size: "col-wide" },
    { key: "startDate", label: "Start Date", numeric: true },
    { key: "endDate", label: "End Date", numeric: true },
    { key: "pax", label: "Pax", size: "col-narrow", numeric: true },
    { key: "name", label: "Name" },
    { key: "remarks", label: "Remarks", size: "col-wide" },
    { key: "driverDetails", label: "Driver Details", size: "col-wide" }
  ];
  const states = new Map();
  const sortHeaders = new Map();
  const collator = new Intl.Collator("en-SG", { numeric: true, sensitivity: "base" });
  const money = new Intl.NumberFormat("en-SG", { style: "currency", currency: "SGD" });
  const dayOrder = Object.keys(days);

  let stage = "";
  let records = [];
  let state;

  function daysText(record) {
    if (record.weekdays.join() === "mon,tue,wed,thu,fri") return "Mon–Fri";
    return record.weekdays.map((day) => days[day][0]).join(", ");
  }

  function format(record, key) {
    if (key === "weekdays") return daysText(record);
    if (key === "nameDetails") return record.nameDetails || record.name;
    if (key === "driver") return record.driver || "Unassigned";
    if (key === "details") return `${record.details.pickup} → ${record.details.dropoff}`;
    if (key === "driverPayout" || key === "merchantPrice") {
      return record[key] == null ? "" : money.format(record[key]);
    }
    return record[key] == null ? "" : String(record[key]);
  }

  function searchableText(record) {
    return [
      ...columns.map(({ key }) => format(record, key)),
      ...Object.values(record.details), ...record.weekdays.flatMap((day) => days[day]),
      record.driverPayout, record.merchantPrice, record.id, record.stage
    ].join("\n").toLowerCase();
  }

  function sortValue(record, key) {
    if (key === "weekdays") return record.weekdays.map((day) => dayOrder.indexOf(day)).join(",");
    if (key === "driverPayout" || key === "merchantPrice" || key === "pax" || key === "driver") {
      return record[key];
    }
    return format(record, key);
  }

  function visibleRecords() {
    const terms = state.query.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const matches = records.filter((record) => {
      const text = searchableText(record);
      return (!state.weekday || record.weekdays.includes(state.weekday)) &&
        (!state.driver || record.driver === state.driver) &&
        (!state.category || record.category === state.category) &&
        (!state.unassigned || !record.driver) &&
        terms.every((term) => text.includes(term));
    });
    if (state.sortKey) {
      matches.sort((left, right) => {
        const a = sortValue(left, state.sortKey);
        const b = sortValue(right, state.sortKey);
        if (a === b) return 0;
        if (a == null || a === "") return 1;
        if (b == null || b === "") return -1;
        const result = typeof a === "number" && typeof b === "number" ? a - b : collator.compare(a, b);
        return result * state.direction;
      });
    }
    return matches;
  }

  function fillSelect(select, label, values, selected) {
    select.replaceChildren(new Option(label, ""));
    for (const [key, text] of values) select.add(new Option(text, key));
    select.value = selected;
  }

  function stageOptions(field) {
    const values = [...new Set(records.map((record) => record[field]).filter(Boolean))];
    return values.sort(collator.compare).map((value) => [value, value]);
  }

  function showStage(nextStage) {
    if (stage === nextStage) return;
    stage = nextStage;
    if (!states.has(stage)) {
      states.set(stage, {
        query: "", weekday: "", driver: "", category: "", unassigned: false,
        mode: "table", sortKey: "", direction: 1, expanded: new Set()
      });
    }
    state = states.get(stage);
    records = SchoolArrangements.filter((record) => record.stage === stage);
    const [heading, description] = labels[stage];
    get("arrangement-heading").textContent = heading;
    get("arrangement-description").textContent = description;

    const assigned = records.filter((record) => Boolean(record.driver)).length;
    get("arrangement-total").textContent = records.length.toLocaleString();
    get("arrangement-assigned").textContent = assigned.toLocaleString();
    get("arrangement-unassigned").textContent = (records.length - assigned).toLocaleString();

    search.value = state.query;
    unassigned.checked = state.unassigned;
    fillSelect(weekday, "All weekdays", dayOrder.map((day) => [day, days[day][1]]), state.weekday);
    fillSelect(driver, "All drivers", stageOptions("driver"), state.driver);
    fillSelect(category, "All categories", stageOptions("category"), state.category);
    render();
    tablePanel.scrollLeft = 0;
    tablePanel.scrollTop = 0;
  }

  function buildHeaders() {
    const row = element("tr");
    for (const column of columns) {
      get("arrangement-cols").append(element("col", undefined, column.size));
      const header = element("th", undefined, column.frozen);
      header.scope = "col";
      const button = element("button", undefined, "arrangement-sort");
      button.type = "button";
      const arrow = element("span", "↕");
      arrow.setAttribute("aria-hidden", "true");
      button.append(element("span", column.label), arrow);
      button.addEventListener("click", () => {
        state.direction = state.sortKey === column.key ? -state.direction : 1;
        state.sortKey = column.key;
        tablePanel.scrollTop = 0;
        render();
      });
      header.append(button);
      sortHeaders.set(column.key, { header, arrow });
      row.append(header);
    }
    get("arrangement-head").append(row);
  }

  function refreshSortHeaders() {
    for (const [key, { header, arrow }] of sortHeaders) {
      if (key === state.sortKey) {
        header.setAttribute("aria-sort", state.direction === 1 ? "ascending" : "descending");
        arrow.textContent = state.direction === 1 ? "↑" : "↓";
      } else {
        header.removeAttribute("aria-sort");
        arrow.textContent = "↕";
      }
    }
  }

  function drawDetails(record, container) {
    const grid = element("dl", undefined, "detail-grid arrangement-detail-grid");
    const values = [
      ["Recurring weekdays", format(record, "weekdays")], ["Category", record.category], ["Name", record.name],
      ["Name with extra details", record.nameDetails], ["Time", record.time], ["Pax", format(record, "pax")],
      ["Pickup address", record.details.pickup], ["Drop-off address", record.details.dropoff],
      ["Vehicle type", record.details.vehicle], ["Additional instructions", record.details.instructions],
      ["Start Date", record.startDate], ["End Date", format(record, "endDate")],
      ["Driver", format(record, "driver")], ["Driver Payout", format(record, "driverPayout")],
      ["Merchant Price", format(record, "merchantPrice")], ["Driver Details", record.driverDetails]
    ];
    for (const [label, value] of values) grid.append(detailItem(label, value));
    const remarkClass = record.importantRemark ? "arrangement-remarks is-important" : "arrangement-remarks";
    grid.append(detailItem(record.importantRemark ? "Important internal remarks" : "Remarks", record.remarks, remarkClass));
    container.append(grid);
  }

  function bindDisclosure(record, button, panel, content, row) {
    const expanded = state.expanded;
    button.type = "button";
    button.setAttribute("aria-controls", panel.id);
    function update() {
      const open = expanded.has(record.id);
      button.setAttribute("aria-expanded", String(open));
      panel.hidden = !open;
      row.classList.toggle("is-expanded", open);
      if (open && !content.firstChild) drawDetails(record, content);
    }
    button.addEventListener("click", () => {
      if (expanded.has(record.id)) expanded.delete(record.id);
      else expanded.add(record.id);
      update();
    });
    update();
  }

  function appendTableRecord(record, target) {
    const row = element("tr", undefined, "arrangement-data-row");
    const detailRow = element("tr");
    detailRow.id = `arrangement-table-${record.id}`;
    const detailCell = element("td", undefined, "arrangement-detail-cell");
    detailCell.colSpan = columns.length;
    const detailContent = element("div", undefined, "arrangement-expanded-inner");
    detailCell.append(detailContent);
    detailRow.append(detailCell);

    for (const column of columns) {
      const value = format(record, column.key);
      const cell = element("td", undefined, column.frozen);
      if (column.numeric) cell.classList.add("arrangement-number");
      if (column.key === "nameDetails") {
        const button = element("button", undefined, "arrangement-row-toggle");
        const title = element("span", value, "arrangement-cell-text arrangement-project");
        title.title = value;
        button.append(title, icon("chevron", "trip-chevron"));
        cell.append(button);
        bindDisclosure(record, button, detailRow, detailContent, row);
      } else {
        const content = element("span", value || "—", "arrangement-cell-text");
        if ((column.key === "driver" && !record.driver) || (column.key === "remarks" && record.importantRemark)) {
          content.classList.add("arrangement-important");
        }
        content.title = value;
        cell.append(content);
      }
      row.append(cell);
    }
    target.append(row, detailRow);
  }

  function routeLine(label, address) {
    const line = element("span");
    line.append(element("span", `${label} `, "arrangement-route-label"), element("span", address));
    return line;
  }

  function appendCompactRecord(record, target) {
    const card = element("li", undefined, "trip-record");
    const button = element("button", undefined, "trip-row arrangement-card-toggle");
    const identity = element("span");
    const heading = element("span", undefined, "arrangement-card-title");
    heading.append(element("span", record.time, "trip-time"), element("span", format(record, "nameDetails"), "trip-name"));

    const meta = element("span", undefined, "trip-meta");
    meta.append(element("span", daysText(record)), element("span", format(record, "driver"), record.driver ? "" : "unassigned"));
    if (record.importantRemark) meta.append(element("span", "Important remark", "arrangement-important"));

    const route = element("span", undefined, "arrangement-route");
    route.append(routeLine("Pickup", record.details.pickup), routeLine("Drop-off", record.details.dropoff));
    identity.append(heading, meta, route);
    button.append(identity, icon("chevron", "trip-chevron"));

    const details = element("div", undefined, "trip-details");
    details.id = `arrangement-compact-${record.id}`;
    bindDisclosure(record, button, details, details, card);
    card.append(button, details);
    target.append(card);
  }

  function render() {
    const matches = visibleRecords();
    const table = state.mode === "table";
    tableView.setAttribute("aria-pressed", String(table));
    compactView.setAttribute("aria-pressed", String(!table));
    tablePanel.hidden = !table || !matches.length;
    get("arrangement-scroll-hint").hidden = tablePanel.hidden;
    compactPanel.hidden = table || !matches.length;
    get("arrangement-empty").hidden = matches.length > 0;
    get("arrangement-result").textContent = `Showing ${matches.length.toLocaleString()} of ${records.length.toLocaleString()} arrangements`;

    refreshSortHeaders();
    const content = document.createDocumentFragment();
    const append = table ? appendTableRecord : appendCompactRecord;
    for (const record of matches) append(record, content);
    tableBody.replaceChildren();
    compactPanel.replaceChildren();
    (table ? tableBody : compactPanel).append(content);
  }

  function onFilters() {
    state.query = search.value;
    state.weekday = weekday.value;
    state.driver = driver.value;
    state.category = category.value;
    state.unassigned = unassigned.checked;
    tablePanel.scrollTop = 0;
    render();
  }

  for (const input of [search, weekday, driver, category, unassigned]) input.addEventListener("input", onFilters);
  for (const [mode, button] of [["table", tableView], ["compact", compactView]]) {
    button.addEventListener("click", () => {
      if (state.mode === mode) return;
      state.mode = mode;
      render();
      if (mode === "table") tablePanel.scrollLeft = 0;
    });
  }
  buildHeaders();
  root.addEventListener("arrangements:open", (event) => showStage(event.detail));
})();
