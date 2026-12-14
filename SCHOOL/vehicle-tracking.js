"use strict";

// One timer and one request cycle per open tracking panel.
function createTrackingPoll(run, { schedule = setTimeout, cancel = clearTimeout } = {}) {
  const controller = new AbortController();
  let timer = null;
  let started = false;

  async function tick() {
    if (controller.signal.aborted) return;
    const delay = await run(controller.signal);
    if (!controller.signal.aborted && Number.isFinite(delay)) {
      timer = schedule(tick, Math.max(0, delay));
    }
  }

  return {
    signal: controller.signal,
    start() {
      if (started) return;
      started = true;
      return tick();
    },
    stop() {
      cancel(timer);
      controller.abort();
    }
  };
}

if (typeof module !== "undefined") module.exports = { createTrackingPoll };

function createVehicleTracking() {
  const get = (id) => document.getElementById(id);
  const { element, detailItem } = DashboardUI;
  const dialog = get("vehicle-tracking-dialog");
  const message = get("vehicle-tracking-message");
  const details = get("vehicle-tracking-details");
  const routeMessage = get("vehicle-route-message");
  const routeActive = get("vehicle-route-active");
  const routeLegs = get("vehicle-route-legs");
  const mapSection = get("vehicle-map-section");
  const expand = get("vehicle-map-expand");
  const fit = get("vehicle-map-fit");
  const recenter = get("vehicle-map-recenter");
  const map = createVehicleMap(get("vehicle-map"), get("vehicle-map-note"));
  const timeDisplay = new Intl.DateTimeFormat("en-SG", {
    timeZone: "Asia/Singapore", dateStyle: "medium", timeStyle: "medium"
  });
  const legNames = {
    vehicle_pickup: "Vehicle → pickup", pickup_dropoff: "Pickup → drop-off", vehicle_dropoff: "Vehicle → drop-off"
  };
  let eligible = new Set();
  let options = {};
  let serviceDate = "";
  let opened = null;

  function setExpanded(isExpanded) {
    dialog.classList.toggle("vehicle-map-expanded", isExpanded);
    expand.setAttribute("aria-expanded", String(isExpanded));
    expand.textContent = isExpanded ? "Restore map size" : "Expand map";
    requestAnimationFrame(map.resize);
  }

  function close() {
    if (opened) {
      opened.poll.stop();
      opened = null;
    }
    if (dialog.open) dialog.close();
    setExpanded(false);
    details.replaceChildren();
    routeActive.replaceChildren();
    routeLegs.replaceChildren();
    message.textContent = "";
    routeMessage.textContent = "";
    mapSection.hidden = true;
    map.clear();
  }

  function setSchedule(date, settings = {}) {
    close();
    serviceDate = date;
    options = settings;
    eligible = new Set(Array.isArray(settings.eligible_trip_ids) ? settings.eligible_trip_ids : []);
  }

  function formatTime(timestamp) {
    if (!timestamp) return "—";
    if (!/(?:Z|[+-]\d{2}:\d{2})$/.test(timestamp)) return timestamp;
    const date = new Date(timestamp.replace(" ", "T"));
    return Number.isNaN(date.valueOf()) ? timestamp : timeDisplay.format(date) + " SGT";
  }

  function distance(meters) { return meters < 1000 ? Math.round(meters) + " m" : (meters / 1000).toFixed(1) + " km"; }
  function duration(seconds) {
    const minutes = Math.ceil(seconds / 60);
    return minutes < 60 ? minutes + " min" : Math.floor(minutes / 60) + " hr " + minutes % 60 + " min";
  }

  async function post(path, payload, signal) {
    const response = await fetch(path, {
      method: "POST", mode: "same-origin", credentials: "omit", cache: "no-store", signal,
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload)
    });
    const result = await response.json().catch(() => null);
    if (!response.ok || !result) {
      const error = new Error(result?.error || "The local service could not complete this request.");
      const wait = Number(response.headers.get("Retry-After"));
      error.retryMs = Number.isFinite(wait) && wait > 0 ? wait * 1000 : 0;
      throw error;
    }
    return result;
  }

  function drawMap(session) {
    recenter.disabled = !session.position;
    fit.disabled = !session.position && !Object.keys(session.stops).length;
    map.show(session.position, session.stops, session.legs);
  }

  function clearEstimates(session, status) {
    session.legs = [];
    routeActive.replaceChildren();
    routeLegs.replaceChildren();
    routeMessage.textContent = status;
    drawMap(session);
  }

  function renderRoute(session, result) {
    session.stops = result.stops || {};
    session.legs = Array.isArray(result.legs) ? result.legs : [];
    const active = session.legs.find((leg) => leg.active);
    const phase = result.phase === "pickup" ? "Pickup" : result.phase === "dropoff" ? "Drop-off" : "Unconfirmed";
    if (active) {
      routeActive.replaceChildren(
        detailItem("Current destination", phase),
        detailItem("Remaining distance", distance(active.distance_m)),
        detailItem("Estimated driving duration", duration(active.duration_s)),
        detailItem("Estimated arrival", formatTime(active.arrival))
      );
    } else if (result.phase !== "inactive") {
      routeActive.replaceChildren(detailItem("Current destination", phase));
    }
    routeLegs.replaceChildren(...session.legs.filter((leg) => !leg.active).map((leg) => {
      const arrival = leg.scenario_arrival ? " · If heading there now: " + formatTime(leg.scenario_arrival) : "";
      return element("li", legNames[leg.kind] + " · " + distance(leg.distance_m) + " · " + duration(leg.duration_s) + arrival);
    }));
    const source = session.legs.length ? result.provider + " · calculated " + formatTime(result.estimated_at) + ". " : "";
    const uncertainty = result.phase === "unknown" ? "Trip phase unverified. Any legs shown are separate estimates. " : "";
    routeMessage.textContent = source + uncertainty + (result.warnings || []).join(" ");
    drawMap(session);
  }

  async function refresh(session) {
    if (opened !== session) return;
    const { signal } = session.poll;
    if (Date.now() >= session.nextGps) {
      try {
        const result = await post("/api/school/vehicle-location", session.request, signal);
        if (signal.aborted) return;
        if (result.mode !== session.mode || typeof result.vehicle_found !== "boolean") {
          throw new Error("The local service returned an invalid vehicle result.");
        }
        const position = result.coordinates;
        const valid = position && Number.isFinite(position.latitude) && Math.abs(position.latitude) <= 90 &&
          Number.isFinite(position.longitude) && Math.abs(position.longitude) <= 180;
        session.position = valid ? [position.latitude, position.longitude] : null;
        const recent = Boolean(valid && result.freshness === "recent");
        const verified = Boolean(result.route_fix);
        if ((session.recent && !recent) || (session.fix && !verified)) {
          clearEstimates(session, "Vehicle-dependent estimates were cleared.");
        }
        if (recent !== session.recent || verified !== Boolean(session.fix)) session.nextRoute = Date.now();
        session.recent = recent;
        session.fix = result.route_fix || null;
        if (session.routing && !verified) routeMessage.textContent = "A verified fleet match is required for trip routes.";
        message.textContent = !result.vehicle_found ? "Cartrack did not find a matching vehicle."
          : !valid ? "The vehicle was found, but GPS coordinates are unavailable."
          : result.freshness === "stale" ? "Stale GPS position · showing the last report."
          : result.freshness !== "recent" ? "Latest reported position · update age could not be verified."
          : "Latest reported position";
        details.replaceChildren(
          detailItem("Vehicle registration", result.registration || "—"),
          detailItem("Speed", typeof result.speed_kmh === "number" ? result.speed_kmh + " km/h" : "—"),
          detailItem("Vehicle status", result.ignition === true ? "Ignition on" : result.ignition === false ? "Ignition off" : "Unknown"),
          detailItem("GPS updated", formatTime(result.gps_updated))
        );
        session.nextGps = Date.now() + session.gpsMs;
        drawMap(session);
      } catch (error) {
        if (signal.aborted) return;
        session.position = null;
        session.fix = null;
        session.recent = false;
        message.textContent = error.message;
        details.replaceChildren();
        clearEstimates(session, "Vehicle-dependent estimates are unavailable.");
        session.nextGps = Date.now() + Math.max(session.gpsMs, error.retryMs || 0);
      }
    }
    if (session.routing && session.fix && Date.now() >= session.nextRoute) {
      clearEstimates(session, "Refreshing driving estimates…");
      try {
        const result = await post("/api/school/vehicle-route", { ...session.request, fix: session.fix }, signal);
        if (signal.aborted) return;
        renderRoute(session, result);
      } catch (error) {
        if (signal.aborted) return;
        routeMessage.textContent = error.message;
      }
      session.nextRoute = Date.now() + session.routeMs;
    }

    if (opened === session && !signal.aborted) {
      return Math.min(session.nextGps, session.routing && session.fix ? session.nextRoute : Infinity) - Date.now();
    }
  }

  async function track(trip) {
    if (!serviceDate || !eligible.has(trip.trip_id)) return;
    close();
    const session = {
      request: { date: serviceDate, trip_id: trip.trip_id },
      mode: options.mode, routing: options.routing_enabled === true,
      gpsMs: (options.gps_interval || 30) * 1000, routeMs: (options.route_interval || 90) * 1000,
      nextGps: 0, nextRoute: 0, position: null, stops: {}, legs: []
    };
    session.poll = createTrackingPoll(() => refresh(session));
    opened = session;
    get("vehicle-tracking-mode").textContent = session.mode === "live" ? "Live Cartrack" : "Simulated GPS and routes";
    message.textContent = "Loading the vehicle map…";
    routeMessage.textContent = session.routing ? "" : "External live geocoding and routing are off.";
    dialog.showModal();
    const { signal } = session.poll;
    const outline = await fetch("/SCHOOL/singapore-map.json", { mode: "same-origin", signal })
      .then((response) => response.ok ? response.json() : null).catch(() => null);
    if (signal.aborted) return;
    mapSection.hidden = false;
    map.initialize(outline, options.street_tiles === true);
    if (!outline && !options.street_tiles) get("vehicle-map-note").textContent = "Local map outline unavailable.";
    message.textContent = "Retrieving the latest reported position…";
    session.poll.start();
  }

  function action(trip) {
    if (!eligible.has(trip.trip_id)) return null;
    const button = element("button", "Track Vehicle", "button secondary vehicle-track-button");
    button.type = "button";
    button.addEventListener("click", () => track(trip));
    return button;
  }

  get("vehicle-tracking-close").addEventListener("click", close);
  dialog.addEventListener("cancel", (event) => { event.preventDefault(); close(); });
  recenter.addEventListener("click", map.recenter);
  fit.addEventListener("click", map.fit);
  expand.addEventListener("click", () => setExpanded(!dialog.classList.contains("vehicle-map-expanded")));
  return { setSchedule, close, action };
}
