// Importers retain the source cells by position so blank or duplicate headers are safe.
// Excel cells also carry the stored value and formula when Excel supplies them.
const ScheduleImport = (() => {
  const csvCell = (value) => ({ value, text: value });
  const hasValue = (cell) => cell && ((cell.value !== "" && cell.value != null) || cell.formula);

  function parseCsv(text) {
    if (/[\u0000-\u0008\u000B\u000C\u000E-\u001F]/.test(text)) {
      throw new Error("This CSV contains binary data. Export the file as CSV (UTF-8) and try again.");
    }

    const records = [];
    let cells = [];
    let value = "";
    let quoted = false;
    let closedQuote = false;

    function endCell() {
      cells.push(csvCell(value));
      value = "";
      closedQuote = false;
    }

    function endRecord() {
      endCell();
      records.push({ number: records.length + 1, cells });
      cells = [];
    }

    // Scan as text to keep leading zeroes, spaces, doubled quotes and multiline values.
    for (let index = 0; index < text.length; index++) {
      const character = text[index];
      if (quoted) {
        if (character !== '"') {
          value += character;
        } else if (text[index + 1] === '"') {
          value += '"';
          index++;
        } else {
          quoted = false;
          closedQuote = true;
        }
        continue;
      }

      if (character === ",") {
        endCell();
      } else if (character === "\r" || character === "\n") {
        endRecord();
        if (character === "\r" && text[index + 1] === "\n") index++;
      } else if (character === '"' && value === "" && !closedQuote) {
        quoted = true;
      } else if (character === '"' || closedQuote) {
        throw new Error(`Invalid quoting in CSV record ${records.length + 1}.`);
      } else {
        value += character;
      }
    }

    if (quoted) throw new Error("The CSV ends inside a quoted field.");
    if (cells.length || value !== "" || closedQuote) endRecord();
    return records;
  }

  function readCsv(bytes) {
    // Excel can export Unicode text with a UTF-16 byte order mark.
    if (bytes[0] === 0xff && bytes[1] === 0xfe) return new TextDecoder("utf-16le").decode(bytes);
    if (bytes[0] === 0xfe && bytes[1] === 0xff) return new TextDecoder("utf-16be").decode(bytes);
    return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  }

  function excelSchedule(sheet) {
    const rows = new Map();
    // Walk populated cells so formatting on distant rows does not create empty trips.
    for (const [address, cell] of Object.entries(sheet)) {
      if (address.startsWith("!")) continue;
      const { r: row, c: column } = XLSX.utils.decode_cell(address);
      if (!rows.has(row)) rows.set(row, { number: row + 1, cells: [] });
      rows.get(row).cells[column] = {
        value: cell.v ?? null,
        text: cell.t === "s" ? String(cell.v ?? "") : cell.w ?? String(cell.v ?? ""),
        formula: cell.f
      };
    }
    const records = [...rows.values()].sort((left, right) => left.number - right.number);
    const declaredWidth = sheet["!ref"] ? XLSX.utils.decode_range(sheet["!ref"]).e.c + 1 : 0;
    return scheduleFromRecords(records, declaredWidth);
  }

  function scheduleFromRecords(records, width = 0) {
    const populated = records.filter((row) => {
      width = Math.max(width, row.cells.length);
      return row.cells.some(hasValue);
    });
    const [header, ...rows] = populated;

    const columns = header ? Array.from({ length: width }, (_, index) => ({
      index,
      letter: XLSX.utils.encode_col(index),
      header: header.cells[index]?.text ?? ""
    })) : [];

    for (const row of rows) {
      // Search formatted text and stored values, including fields without a mapping.
      row.searchText = row.cells.flatMap((cell) => [cell.text, cell.value, cell.formula])
        .filter((value) => value != null).join("\n").toLowerCase();
    }
    return { columns, rows };
  }

  async function read(file) {
    const extension = file.name.split(".").pop().toLowerCase();
    if (!["xlsx", "csv"].includes(extension)) throw new Error("Choose an Excel (.xlsx) or CSV file.");
    const bytes = new Uint8Array(await file.arrayBuffer());

    if (extension === "csv") {
      let text;
      try {
        text = readCsv(bytes);
      } catch {
        throw new Error("The CSV could not be decoded. Save it as CSV (UTF-8) and try again.");
      }
      const schedule = scheduleFromRecords(parseCsv(text));
      if (!schedule.rows.length) throw new Error("The CSV needs a header row and at least one trip row.");
      return { sheetNames: [], getSchedule: () => schedule };
    }

    // XLSX is a ZIP package. Check the signature because SheetJS also accepts plain text.
    if (bytes[0] !== 0x50 || bytes[1] !== 0x4b || bytes[2] !== 3 || bytes[3] !== 4) {
      throw new Error("This file is not a readable .xlsx workbook. Open it in Excel and save a new .xlsx copy.");
    }

    let workbook;
    try {
      workbook = XLSX.read(bytes, { type: "array", cellHTML: false, sheetStubs: true });
      if (workbook.bookType !== "xlsx" || !workbook.SheetNames.length) {
        throw new Error("Missing XLSX workbook");
      }
    } catch {
      throw new Error("The Excel workbook could not be opened. Check that it is a valid, unprotected .xlsx file.");
    }
    // Only worksheet data is needed after validation.
    const { SheetNames: sheetNames, Sheets: sheets } = workbook;
    return {
      sheetNames,
      getSchedule: (name) => excelSchedule(sheets[name] ?? {})
    };
  }

  return { read };
})();
