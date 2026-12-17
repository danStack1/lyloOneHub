"use strict";

// Pull the next row only after a worker finishes. Abort discards queued work.
async function runPaxQueue(trips, concurrency, signal, load, update) {
  let next = 0;
  let pause = "";
  async function worker() {
    while (!signal.aborted && !pause && next < trips.length) {
      const trip = trips[next++];
      update(trip, "loading");
      try {
        const count = await load(trip, signal);
        if (!signal.aborted) update(trip, count === null ? "unavailable" : "loaded", count);
      } catch (error) {
        if (!signal.aborted) {
          if (error.pause) pause = error.message;
          update(trip, "failed", null, error.message);
        }
      }
    }
  }
  await Promise.all(Array.from({ length: Math.min(concurrency, trips.length) }, worker));
  return pause;
}

if (typeof module !== "undefined") module.exports = { runPaxQueue };

function createTripPax({ onUpdate }) {
  const { element } = DashboardUI;
  const toolbar = document.getElementById("daily-pax-tools");
  const loadButton = document.getElementById("daily-load-pax");
  const retryButton = document.getElementById("daily-retry-pax");
  const progress = document.getElementById("daily-pax-progress");
  let schedule = null;

  function paint(cell, trip) {
    const loading = trip.pax_state === "loading";
    cell.textContent = loading ? "…" : (trip.pax ?? "—");
    cell.title = loading ? "Loading passenger count" : trip.pax_error || "";
    if (trip.pax_state === "failed") {
      cell.append(element("small", "Failed", "daily-pax-failed"));
    }
  }

  function cell(trip) {
    const value = element("span", undefined, "daily-pax-value");
    value.dataset.paxTrip = trip.rowKey;
    paint(value, trip);
    return value;
  }

  function update(trip, state, count = null, error = "") {
    trip.pax = count;
    trip.pax_state = state;
    trip.pax_error = error;
    for (const value of document.querySelectorAll("[data-pax-trip]")) {
      if (value.dataset.paxTrip === trip.rowKey) paint(value, trip);
    }
    onUpdate(state);
  }

  function showProgress() {
    if (!schedule) return;
    const counts = { pending: 0, loading: 0, loaded: 0, unavailable: 0, failed: 0 };
    for (const trip of schedule.trips) counts[trip.pax_state]++;
    const finished = counts.loaded + counts.unavailable + counts.failed;
    loadButton.hidden = !counts.pending && !schedule.controller;
    loadButton.disabled = Boolean(schedule.controller);
    retryButton.hidden = !counts.failed;
    retryButton.disabled = Boolean(schedule.controller);
    progress.textContent = (schedule.controller ? "Loading Pax · " : "") +
      finished + " of " + schedule.trips.length + " checked · " + counts.loaded + " available · " +
      counts.unavailable + " unavailable · " + counts.failed + " failed" +
      (schedule.pause ? " · " + schedule.pause : "");
  }

  async function fetchCount(current, trip, signal) {
    const response = await DashboardUI.request("/api/school/trip-pax", {
      method: "POST", mode: "same-origin", cache: "no-store", signal,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ date: trip.serviceDate, trip_id: trip.trip_id, schedule: current.tokens.get(trip.serviceDate) })
    });
    const result = await response.json().catch(() => null);
    if (!response.ok) {
      let message = result?.error || "Could not load passenger count.";
      const wait = Number(response.headers.get("Retry-After"));
      if (Number.isFinite(wait) && wait > 0) message += " Try again in " + wait + " seconds.";
      const error = new Error(message);
      error.pause = response.status === 429 || result?.pause === true;
      throw error;
    }
    if (!result || (result.pax !== null && (!Number.isSafeInteger(result.pax) || result.pax < 0))) {
      throw new Error("The local service returned an invalid passenger count.");
    }
    return result.pax;
  }

  async function start(retry = false) {
    const current = schedule;
    if (!current || current.controller) return;
    const jobs = current.trips.filter((trip) => trip.pax_state === (retry ? "failed" : "pending"));
    if (!jobs.length) return;
    const controller = new AbortController();
    current.controller = controller;
    current.pause = "";
    showProgress();
    const pause = await runPaxQueue(jobs, current.concurrency, controller.signal,
      (trip, signal) => fetchCount(current, trip, signal),
      (...args) => { update(...args); showProgress(); }
    );
    if (schedule !== current || controller.signal.aborted) return;
    current.controller = null;
    current.pause = pause;
    showProgress();
  }

  function stop() {
    if (!schedule?.controller) return;
    schedule.controller.abort();
    schedule.controller = null;
    for (const trip of schedule.trips) {
      if (trip.pax_state === "loading") update(trip, "pending");
    }
    showProgress();
  }

  function setSchedules(groups = [], trips = []) {
    stop();
    schedule = null;
    const tokens = new Map();
    const eligibleRows = new Set();
    const configured = [];
    for (const { date, paxSettings: options } of groups) {
      if (!options?.schedule) continue;
      tokens.set(date, options.schedule);
      configured.push(options);
      for (const id of options.eligible_trip_ids || []) eligibleRows.add(date + "|" + id);
    }
    const eligible = trips.filter((trip) => eligibleRows.has(trip.rowKey));
    toolbar.hidden = !eligible.length;
    if (toolbar.hidden) return;
    for (const trip of eligible) {
      trip.pax_state = trip.pax_state || (trip.pax !== null ? "loaded" : "pending");
    }
    schedule = { tokens, trips: eligible, concurrency: Math.min(...configured.map((options) => options.concurrency || 1)) };
    showProgress();
    if (configured.every((options) => options.auto === true)) start();
  }

  loadButton.addEventListener("click", () => start());
  retryButton.addEventListener("click", () => start(true));
  return { cell, setSchedules, stop };
}
