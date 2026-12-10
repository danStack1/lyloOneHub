// Match headers without changing the worksheet's names, positions or cell values.
const ScheduleMapping = (() => {
  const fields = {
    day: ["Date", "Day", "Days", "Day of week", "Days of week", "Weekdays", "Recurring days", "Recurring weekdays", "Operating days"],
    category: ["Category", "Trip category", "Trip type", "Service category"],
    name: ["Name", "Passenger", "Passenger name", "Student name", "Pupil name"],
    nameDetails: ["Name with extra details", "Name with details", "Name with additional details", "Name extra details", "Passenger details", "Passenger name with details", "Name details", "Name and details"],
    time: ["Time", "Trip time", "Pickup time", "Scheduled time"],
    details: ["Details", "Trip details", "Route", "Route details", "Pickup and drop-off details", "Pickup/drop-off details", "Trip instructions"],
    start: ["Start Date", "From date", "Trip start date", "Effective start date", "Commencement date"],
    end: ["End Date", "To date", "Trip end date", "Effective end date", "Expiry date"],
    pax: ["Pax", "No. of pax", "Passengers", "Number of passengers", "Passenger count", "Headcount"],
    remarks: ["Remarks", "Internal remarks", "Notes", "Internal notes", "Operational remarks", "Trip remarks"],
    payout: ["Driver Payout", "Driver pay", "Payout", "Driver payment", "Driver payout amount"],
    driver: ["Driver", "Assigned driver", "Driver name", "Assigned driver name"],
    driverDetails: ["Driver Details", "Driver contact", "Driver contact details", "Driver information", "Driver info"],
    status: ["Trip Status", "Status", "Booking status", "Schedule status", "Trip state"]
  };

  function normalize(header) {
    return header.normalize("NFKC").toLowerCase().replace(/[\p{P}\s]+/gu, "");
  }

  const fieldsByHeader = new Map();
  for (const [field, labels] of Object.entries(fields)) {
    for (const key of new Set(labels.map(normalize))) {
      if (!fieldsByHeader.has(key)) fieldsByHeader.set(key, []);
      fieldsByHeader.get(key).push(field);
    }
  }

  function analyze(columns) {
    const matches = Object.fromEntries(Object.keys(fields).map((field) => [field, []]));
    const groups = new Map();
    const blank = [];
    const unrecognized = [];

    for (const column of columns) {
      if (!column.header.trim()) {
        blank.push(column);
        continue;
      }
      const key = normalize(column.header);
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(column);

      const fieldsForColumn = fieldsByHeader.get(key) ?? [];
      if (!fieldsForColumn.length) unrecognized.push(column);
      for (const field of fieldsForColumn) matches[field].push({ column, fieldsForColumn });
    }

    const mapping = {};
    const missing = [];
    const ambiguous = [];
    for (const [field, candidates] of Object.entries(matches)) {
      const [first] = candidates;
      // An exact label can still compete with a valid alias in another source column.
      const unique = candidates.length === 1 && first.fieldsForColumn.length === 1;
      mapping[field] = unique ? first.column.index : null;
      if (!first) missing.push(field);
      else if (!unique) ambiguous.push({ field, columns: candidates.map(({ column }) => column) });
    }

    const duplicates = [...groups.values()].filter((group) => group.length > 1);
    return { mapping, missing, ambiguous, duplicates, blank, unrecognized };
  }

  return { fields, analyze };
})();
