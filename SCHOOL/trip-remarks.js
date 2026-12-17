"use strict";

// Draft notes stay in memory until the operator explicitly saves them.
function createTripRemarks({ render }) {
  const saveButton = document.getElementById("daily-save-remarks");
  const discardButton = document.getElementById("daily-discard-remarks");
  const count = document.getElementById("daily-unsaved-remarks");
  const message = document.getElementById("daily-remarks-message");
  const drafts = new Map();
  let settings = {};
  let trips = [];
  const editorTrips = new WeakMap();
  const keyFor = (trip) => trip.remark_key || trip.rowKey;
  let saving = false;

  function updateActions() {
    saveButton.disabled = !drafts.size || saving;
    discardButton.disabled = !drafts.size || saving;
    count.textContent = `${drafts.size} unsaved ${drafts.size === 1 ? "remark" : "remarks"}`;
    for (const field of document.querySelectorAll(".daily-remarks-editor")) field.readOnly = saving;
  }

  function feedback(text, error = false) {
    message.textContent = text;
    message.classList.toggle("daily-remarks-error", error);
  }

  function setSchedule(options = {}, records = []) {
    trips = records;
    settings = options;
    drafts.clear();
    feedback(options.message ?? "");
    updateActions();
  }

  function value(trip) {
    return drafts.get(keyFor(trip))?.text ?? trip.internal_remark ?? "";
  }

  function field(trip) {
    if (!trip.remarkEditable) return DashboardUI.element("span", value(trip) || "—", "daily-remark-value");

    const editor = DashboardUI.element("textarea", undefined, "daily-remarks-editor");
    editor.rows = 2;
    editor.maxLength = settings.max_length;
    editor.value = value(trip);
    editor.readOnly = saving;
    const key = keyFor(trip);
    const scope = trip.remark_key?.split(":")[0];
    const label = scope ? `Internal remark shared by this ${scope}` : "Internal remark for this trip";
    editor.placeholder = label;
    editor.title = label;
    editor.setAttribute("aria-label", label);
    editorTrips.set(editor, trip);
    editor.classList.toggle("is-unsaved", drafts.has(key));
    editor.addEventListener("input", () => {
      if (editor.value === (trip.internal_remark ?? "")) drafts.delete(key);
      else drafts.set(key, { trip, text: editor.value });
      for (const peer of document.querySelectorAll(".daily-remarks-editor")) {
        const peerTrip = editorTrips.get(peer);
        if (keyFor(peerTrip) === key) {
          if (peer !== editor) peer.value = value(peerTrip);
          peer.classList.toggle("is-unsaved", drafts.has(key));
        }
      }
      updateActions();
    });
    return editor;
  }

  function discard() {
    drafts.clear();
    feedback("Unsaved changes discarded.");
    updateActions();
    render();
  }

  function allowLeaving() {
    if (saving) {
      feedback("Wait for the save to finish before leaving these trips.");
      return false;
    }
    if (!drafts.size) return true;
    if (!window.confirm("Discard unsaved internal remarks and continue?")) return false;
    discard();
    return true;
  }

  async function save() {
    if (!drafts.size || saving) return;
    const entries = [...drafts.values()];
    saving = true;
    updateActions();
    feedback("Saving internal remarks…");
    let saved = false;
    try {
      const response = await DashboardUI.request("/api/school/internal-remarks", {
        method: "POST",
        mode: "same-origin",
        cache: "no-store",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          remarks: entries.map(({ trip, text }) => ({
            date: trip.serviceDate, trip_id: trip.trip_id, version: trip.remark_version, text
          }))
        })
      });
      const payload = await response.json().catch(() => null);
      if (!response.ok || payload?.saved !== entries.length || payload.versions?.length !== entries.length) {
        throw new Error(payload?.error || "The app could not confirm the save.");
      }
      entries.forEach((entry, index) => { entry.version = payload.versions[index]; });
      for (const trip of trips) {
        const savedNote = drafts.get(keyFor(trip));
        if (savedNote) {
          trip.internal_remark = savedNote.text;
          trip.remark_version = savedNote.version;
        }
      }
      drafts.clear();
      saved = true;
      feedback(`Saved ${entries.length} internal ${entries.length === 1 ? "remark" : "remarks"}.`);
    } catch (error) {
      const detail = error instanceof TypeError ? "The local server could not be reached." : error.message;
      feedback(`${detail} Your changes are still here.`, true);
    } finally {
      saving = false;
      updateActions();
      if (saved) render();
    }
  }

  saveButton.addEventListener("click", save);
  discardButton.addEventListener("click", discard);
  window.addEventListener("beforeunload", (event) => {
    if (drafts.size || saving) {
      event.preventDefault();
      event.returnValue = "";
    }
  });
  return { setSchedule, value, field, allowLeaving };
}
