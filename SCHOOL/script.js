"use strict";

(function schedulePage() {
  const { fields } = ScheduleMapping;
  const { element, icon, detailItem, statusKinds, statusKind, statusPill } = DashboardUI;
  const detailFields = [
    ["category", "Category"], ["name", "Name"], ["payout", "Driver Payout"],
    ["start", "Start Date"], ["end", "End Date"], ["pax", "Pax"],
    ["details", "Trip Details", "trip-route"], ["driverDetails", "Driver Details"],
    ["remarks", "Internal Remarks", "internal-remarks"]
  ];
  const filterLabels = { category: "All categories", driver: "All drivers", status: "All statuses" };
  const get = (id) => document.getElementById(id);
  const fileInput = get("schedule-file");
  const sheetSelect = get("worksheet");
  const mappingPanel = get("column-mapping");
  const search = get("schedule-search");
  const filters = { category: get("category-filter"), driver: get("driver-filter"), status: get("status-filter") };
  const sortSelect = get("schedule-sort");
  const scheduleList = get("schedule-list");
  const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });
  const pageSize = 50;
  const missing = "missing";
  const missingLabels = { category: "No category", driver: "No driver assigned", status: "No trip status" };

  let activeWorkbook = null;
  let activeSheet = "";
  let schedule = { columns: [], rows: [] };
  let mapping = {};
  let mappingReview = null;
  let expanded = new Set();
  let page = 0;
  let importAttempt = 0;

  function selectOption(select, value, label) {
    const option = element("option", label);
    option.value = value;
    select.append(option);
  }

  function showMessage(message, error = false) {
    const target = get("import-message");
    target.textContent = message;
    target.classList.toggle("error", error);
  }

  function columnLabel(column) {
    return `${column.letter} · ${column.header.trim() ? column.header : "(blank header)"}`;
  }

  function columnList(columns) {
    return columns.map(columnLabel).join(", ");
  }

  function headerIssues(analysis) {
    const issues = [];
    if (analysis.missing.length) {
      issues.push(`Missing fields: ${analysis.missing.map((field) => fields[field][0]).join(", ")}`);
    }
    for (const { field, columns } of analysis.ambiguous) {
      issues.push(`${fields[field][0]} has competing matches: ${columnList(columns)}`);
    }
    for (const group of analysis.duplicates) {
      issues.push(`Duplicate headers: ${columnList(group)}`);
    }
    if (analysis.blank.length) issues.push(`Blank headers: ${columnList(analysis.blank)}`);
    if (analysis.unrecognized.length) issues.push(`Unrecognised headers: ${columnList(analysis.unrecognized)}`);
    return issues;
  }

  function hideMapping() {
    mappingReview = null;
    mappingPanel.open = false;
    mappingPanel.hidden = true;
    get("mapping-fields").replaceChildren();
    get("mapping-issues").replaceChildren();
  }

  function showMapping(workbook, sheet, data, suggested, issues = []) {
    const pending = issues.length > 0;
    const draft = { ...suggested };
    mappingReview = { workbook, sheet, data, draft, pending };

    const intro = pending
      ? `Review ${workbook.filename}${sheet ? ` (${sheet})` : ""} before importing. Leave missing fields unmapped. All source columns remain available under Original spreadsheet fields.`
      : "Match schedule fields to their source columns. All source columns remain available under Original spreadsheet fields.";
    get("mapping-intro").textContent = intro;
    const issueList = get("mapping-issues");
    issueList.replaceChildren(...issues.map((issue) => element("li", issue)));
    issueList.hidden = !pending;
    get("confirm-mapping").textContent = pending ? "Confirm import" : "Apply mapping";
    mappingPanel.hidden = false;
    mappingPanel.open = pending;

    function updateMappingStatus() {
      const mappedCount = Object.values(draft).filter((column) => column != null).length;
      const progress = `${mappedCount} of ${Object.keys(fields).length} fields mapped`;
      get("mapping-status").textContent = pending ? `Review required · ${progress}` : progress;
    }

    const container = get("mapping-fields");
    container.replaceChildren();
    for (const [field, [title]] of Object.entries(fields)) {
      const label = element("label", title, "field");
      const select = element("select");
      select.id = `map-${field}`;
      label.htmlFor = select.id;
      selectOption(select, "", "Unmapped");
      for (const column of data.columns) selectOption(select, String(column.index), columnLabel(column));
      select.value = draft[field] ?? "";
      select.addEventListener("change", () => {
        draft[field] = select.value === "" ? null : Number(select.value);
        updateMappingStatus();
      });
      label.append(select);
      container.append(label);
    }
    updateMappingStatus();
    if (pending) mappingPanel.querySelector("summary").focus();
  }

  function showActiveMapping() {
    if (activeWorkbook && schedule.columns.length) showMapping(activeWorkbook, activeSheet, schedule, mapping);
    else hideMapping();
  }

  function showWorksheets(workbook, sheet = "") {
    const names = workbook?.parsed.sheetNames ?? [];
    sheetSelect.replaceChildren();
    for (const name of names) selectOption(sheetSelect, name, name);
    sheetSelect.value = sheet;
    get("sheet-control").hidden = names.length < 2;
  }

  function fieldText(row, field) {
    return row.cells[mapping[field]]?.text ?? "";
  }

  function driverMissing(row) {
    return mapping.driver != null && /^(?:unassigned|tbd|n\/a|[-–—])?$/i.test(fieldText(row, "driver").trim());
  }

  function filterValue(row, field) {
    const text = fieldText(row, field).trim();
    return !text || (field === "driver" && driverMissing(row)) ? missing : `value:${text}`;
  }

  function updateDataControls() {
    for (const [field, select] of Object.entries(filters)) {
      const selection = select.value;
      const values = [...new Set(schedule.rows.map((row) => filterValue(row, field)))];
      values.sort((left, right) => collator.compare(left, right));
      select.replaceChildren();
      selectOption(select, "", filterLabels[field]);
      if (mapping[field] != null) {
        for (const value of values) {
          selectOption(select, value, value === missing ? missingLabels[field] : value.slice("value:".length));
        }
      }
      select.value = values.includes(selection) && mapping[field] != null ? selection : "";
      select.disabled = mapping[field] == null;
    }

    for (const option of sortSelect.options) {
      option.disabled = Boolean(option.value && mapping[option.value.split(":")[0]] == null);
    }
    if (sortSelect.selectedOptions[0]?.disabled) sortSelect.value = "";

    updateSummary();
    page = 0;
    renderRows();
  }

  function updateSummary() {
    const counts = { pending: 0, complete: 0, void: 0 };
    let missingDrivers = 0;
    for (const row of schedule.rows) {
      const kind = statusKind(fieldText(row, "status"));
      if (kind) counts[kind]++;
      if (driverMissing(row)) missingDrivers++;
    }

    const total = schedule.rows.length;
    get("total-count").textContent = total.toLocaleString();
    for (const kind of statusKinds) get(`${kind}-count`).textContent = counts[kind].toLocaleString();
    get("record-count").textContent = `${total.toLocaleString()} ${total === 1 ? "record" : "records"} imported`;
    const assignmentCount = get("assignment-count");
    assignmentCount.hidden = missingDrivers === 0;
    assignmentCount.textContent = `${missingDrivers.toLocaleString()} without a driver`;
  }

  function applySchedule(workbook, sheet, data, confirmedMapping) {
    if (workbook !== activeWorkbook || sheet !== activeSheet) {
      expanded = new Set();
      search.value = "";
      sortSelect.value = "";
      for (const select of Object.values(filters)) select.value = "";
    }

    activeWorkbook = workbook;
    activeSheet = sheet;
    schedule = data;
    mapping = { ...confirmedMapping };
    workbook.mappings.set(sheet, mapping);
    get("import-filename").textContent = workbook.filename;
    get("clear-schedule").hidden = false;
    showWorksheets(workbook, sheet);
    showActiveMapping();
    showMessage("");
    updateDataControls();
  }

  function openSheet(workbook, sheet) {
    const data = workbook.parsed.getSchedule(sheet);
    const confirmed = workbook.mappings.get(sheet);
    if (confirmed) {
      applySchedule(workbook, sheet, data, confirmed);
      return;
    }

    const analysis = ScheduleMapping.analyze(data.columns);
    const issues = data.columns.length ? headerIssues(analysis) : [];
    if (issues.length) {
      showWorksheets(workbook, sheet);
      showMapping(workbook, sheet, data, analysis.mapping, issues);
      showMessage("");
      get("clear-schedule").hidden = !activeWorkbook;
    } else {
      applySchedule(workbook, sheet, data, analysis.mapping);
    }
  }

  function visibleRows() {
    const query = search.value.trim().toLowerCase();
    const rows = schedule.rows.filter((row) => row.searchText.includes(query) &&
      Object.entries(filters).every(([field, select]) => !select.value || select.value === filterValue(row, field)));
    const [sortField, direction] = sortSelect.value.split(":");
    if (sortField && mapping[sortField] != null) {
      rows.sort((left, right) => {
        const a = filterValue(left, sortField);
        const b = filterValue(right, sortField);
        if (a === b) return 0;
        if (a === missing) return 1;
        if (b === missing) return -1;
        return collator.compare(a, b) * Number(direction);
      });
    }
    return rows;
  }

  function originalFields(row) {
    const disclosure = element("details", undefined, "original-fields");
    disclosure.append(element("summary", `Original spreadsheet fields · row ${row.number}`));
    disclosure.addEventListener("toggle", () => {
      if (!disclosure.open || disclosure.querySelector("dl")) return;
      const list = element("dl", undefined, "detail-grid");
      for (const column of schedule.columns) {
        const original = row.cells[column.index];
        const value = original?.text ?? "";
        const item = detailItem(columnLabel(column), value);
        if (original?.value != null && String(original.value) !== value) {
          item.append(element("dd", `Stored value: ${original.value}`, "stored-value"));
        }
        if (original?.formula) item.append(element("dd", `Formula: =${original.formula}`, "stored-value"));
        list.append(item);
      }
      disclosure.append(list);
    });
    return disclosure;
  }

  function renderDetails(row, target) {
    const list = element("dl", undefined, "detail-grid");
    for (const [field, label, className] of detailFields) {
      const value = fieldText(row, field);
      const item = detailItem(label, value, className);
      if (field === "remarks" && value.trim()) {
        item.classList.add("has-remarks");
        item.classList.toggle("is-important", /\b(urgent|important|critical|priority)\b/i.test(value));
      }
      list.append(item);
    }
    target.append(list, originalFields(row));
  }

  function appendRow(fragment, row) {
    const record = element("li", undefined, "trip-record");
    const toggle = element("button", undefined, "trip-row");
    const details = element("div", undefined, "trip-details");
    details.id = `source-row-${row.number}`;
    toggle.type = "button";
    toggle.setAttribute("aria-controls", details.id);

    const nameDetails = fieldText(row, "nameDetails");
    const name = nameDetails.trim() ? nameDetails : fieldText(row, "name");
    const identity = element("span");
    const metadata = element("span", undefined, "trip-meta");
    const unassigned = driverMissing(row);
    metadata.append(
      element("span", fieldText(row, "day") || "No recurring days"),
      element("span", unassigned ? "Unassigned" : fieldText(row, "driver") || "—", unassigned ? "unassigned" : "")
    );
    identity.append(element("span", name || "Unnamed trip", "trip-name"), metadata);

    const warning = element("span", undefined, "trip-warning");
    if (unassigned) {
      warning.title = "Driver missing";
      warning.append(icon("warning"));
    }
    const badge = statusPill(fieldText(row, "status"));
    toggle.append(
      element("span", fieldText(row, "time") || "—", "trip-time"),
      identity, warning, badge, icon("chevron", "trip-chevron")
    );

    function updateExpansion() {
      const isOpen = expanded.has(row.number);
      toggle.setAttribute("aria-expanded", String(isOpen));
      details.hidden = !isOpen;
      if (isOpen && !details.firstElementChild) renderDetails(row, details);
    }

    toggle.addEventListener("click", () => {
      if (expanded.has(row.number)) expanded.delete(row.number);
      else expanded.add(row.number);
      updateExpansion();
    });
    updateExpansion();
    record.append(toggle, details);
    fragment.append(record);
  }

  function renderRows() {
    const rows = visibleRows();
    const total = schedule.rows.length;
    const pageTotal = Math.ceil(rows.length / pageSize);
    const matchingCount = get("matching-count");
    matchingCount.hidden = total === rows.length;
    const matchingLabel = rows.length === 1 ? "record matches" : "records match";
    matchingCount.textContent = `${rows.length.toLocaleString()} ${matchingLabel}`;
    get("results-meta").hidden = matchingCount.hidden && get("assignment-count").hidden;
    get("filters").disabled = total === 0;
    scheduleList.hidden = rows.length === 0;
    get("empty-state").hidden = rows.length > 0;
    if (total > 0) {
      get("empty-heading").textContent = "No matching records";
      get("empty-message").textContent = "Try a different search or change the filters.";
    } else if (activeWorkbook) {
      get("empty-heading").textContent = "No trip rows in this worksheet";
      get("empty-message").textContent = "Select another worksheet or import another file.";
    } else {
      get("empty-heading").textContent = "No schedule imported";
      get("empty-message").textContent = "Choose an Excel (.xlsx) or CSV file to view trips.";
    }

    const fragment = document.createDocumentFragment();
    for (const row of rows.slice(page * pageSize, (page + 1) * pageSize)) appendRow(fragment, row);
    scheduleList.replaceChildren(fragment);
    get("pagination").hidden = pageTotal < 2;
    get("page-count").textContent = `Page ${page + 1} of ${pageTotal}`;
    get("previous-page").disabled = page === 0;
    get("next-page").disabled = page + 1 >= pageTotal;
  }

  fileInput.addEventListener("change", async () => {
    const [file] = fileInput.files;
    if (!file) return;
    fileInput.value = "";
    const attempt = ++importAttempt;
    showMessage(`Reading ${file.name}…`);
    get("clear-schedule").hidden = false;

    try {
      const parsed = await ScheduleImport.read(file);
      if (attempt !== importAttempt) return;
      const workbook = { parsed, filename: file.name, mappings: new Map() };
      openSheet(workbook, parsed.sheetNames[0] ?? "");
    } catch (error) {
      if (attempt !== importAttempt) return;
      showMessage(`${error.message}${activeWorkbook ? " The previous schedule is still displayed." : ""}`, true);
      get("clear-schedule").hidden = !activeWorkbook;
    }
  });

  get("clear-schedule").addEventListener("click", () => {
    importAttempt++;
    activeWorkbook = null;
    activeSheet = "";
    schedule = { columns: [], rows: [] };
    mapping = {};
    expanded.clear();
    sortSelect.value = "";
    fileInput.value = "";
    search.value = "";
    showWorksheets(null);
    get("clear-schedule").hidden = true;
    hideMapping();
    get("import-filename").textContent = "No spreadsheet imported";
    showMessage("");
    updateDataControls();
    fileInput.focus();
  });

  get("confirm-mapping").addEventListener("click", () => {
    const { workbook, sheet, data, draft } = mappingReview;
    applySchedule(workbook, sheet, data, draft);
    mappingPanel.querySelector("summary").focus();
  });

  get("cancel-mapping").addEventListener("click", () => {
    importAttempt++;
    showWorksheets(activeWorkbook, activeSheet);
    showActiveMapping();
    showMessage("");
    get("clear-schedule").hidden = !activeWorkbook;
    if (mappingPanel.hidden) fileInput.focus();
    else mappingPanel.querySelector("summary").focus();
  });

  sheetSelect.addEventListener("change", () => {
    const workbook = mappingReview?.workbook ?? activeWorkbook;
    if (workbook) openSheet(workbook, sheetSelect.value);
  });
  for (const control of [search, sortSelect, ...Object.values(filters)]) {
    control.addEventListener("input", () => {
      page = 0;
      renderRows();
    });
  }
  get("previous-page").addEventListener("click", () => {
    page--;
    renderRows();
  });
  get("next-page").addEventListener("click", () => {
    page++;
    renderRows();
  });
  updateDataControls();
})();

(function workspaceNavigation() {
  const links = [...document.querySelectorAll(".nav-link")];
  const pages = [...document.querySelectorAll(".content > section")];
  const arrangements = document.getElementById("arrangements");
  const dailyTrips = document.getElementById("daily-trips");
  const placeholder = document.getElementById("placeholder-page");

  function showPage(focusHeading = false) {
    const spreadsheet = location.hash === "#master-schedule";
    const activeHash = spreadsheet ? "#settings" : location.hash;
    const active = links.find((link) => link.hash === activeHash) ?? links.find((link) => link.hash === "#upcoming");
    const route = active.hash.slice(1);
    const isArrangement = route === "upcoming" || route === "ongoing";
    const page = isArrangement ? arrangements :
      document.getElementById(spreadsheet ? "master-schedule" : route) ?? placeholder;

    if (!dailyTrips.hidden && page !== dailyTrips &&
        !dailyTrips.dispatchEvent(new Event("dailytrips:beforeleave", { cancelable: true }))) {
      history.replaceState(null, "", "#daily-trips");
      return;
    }

    for (const link of links) {
      if (link === active) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
    for (const section of pages) section.hidden = section !== page;

    const heading = page.querySelector("h1");
    if (page === placeholder) heading.textContent = active.textContent.trim();
    if (isArrangement) arrangements.dispatchEvent(new CustomEvent("arrangements:open", { detail: route }));
    if (page === dailyTrips) dailyTrips.dispatchEvent(new Event("dailytrips:open"));
    document.title = `${heading.textContent} | School Ops`;

    if (focusHeading) {
      heading.focus();
      window.scrollTo(0, 0);
    }
  }

  window.addEventListener("hashchange", () => showPage(true));
  showPage();
})();
