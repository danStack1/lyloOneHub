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

function needsRoute(session) {
  if (!session.routing || !session.fix) return false;
  if (!session.lastRoute || session.lastRoute.leaflet !== session.leaflet) return true;
  const previous = session.lastRoute.position;
  if (!previous || !session.position) return previous !== session.position;
  // Ignore GPS jitter relative to the last routed position, not the previous GPS sample.
  const [lat, lon] = session.position;
  return Math.hypot(lat - previous[0], (lon - previous[1]) * Math.cos(lat * Math.PI / 180)) * 111320 >= 20;
}

if (typeof module !== "undefined") module.exports = { createTrackingPoll, needsRoute };

function createVehicleTracking({ statusLabel = (value) => value || "—" } = {}) {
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
  const map = createVehicleMap(get("vehicle-map"), get("vehicle-map-note"), get("vehicle-map-retry"));
  const heading = get("vehicle-tracking-heading");
  const badge = get("vehicle-tracking-mode");
  const journeyPhase = get("vehicle-journey-phase");
  const timeline = get("vehicle-journey-timeline");
  const timeDisplay = new Intl.DateTimeFormat("en-SG", {
    timeZone: "Asia/Singapore", dateStyle: "medium", timeStyle: "medium"
  });
  const legNames = {
    vehicle_pickup: "Vehicle → pickup", pickup_dropoff: "Pickup → drop-off", vehicle_dropoff: "Vehicle → drop-off"
  };
  const schedules = new Map();
  let opened = null;
  let closing = null;
  let backdropPress = null;

  function setExpanded(isExpanded) {
    dialog.classList.toggle("vehicle-map-expanded", isExpanded);
    expand.setAttribute("aria-expanded", String(isExpanded));
    const label = isExpanded ? "Exit fullscreen map" : "Fullscreen map";
    expand.setAttribute("aria-label", label);
    expand.title = label;
    expand.querySelector("use").setAttribute("href", isExpanded ? "#icon-map-collapse" : "#icon-map-expand");
    requestAnimationFrame(map.resize);
  }

  function finishClose(session) {
    closing = null;
    backdropPress = null;
    dialog.classList.remove("is-closing");
    if (dialog.open) dialog.close();
    setExpanded(false);
    details.replaceChildren();
    routeActive.replaceChildren();
    routeLegs.replaceChildren();
    timeline.replaceChildren();
    journeyPhase.textContent = "";
    badge.classList.remove("is-live");
    message.textContent = "";
    routeMessage.textContent = "";
    mapSection.hidden = true;
    map.clear();
    if (session) {
      const opener = session.opener.isConnected ? session.opener :
        [...document.querySelectorAll(".vehicle-track-button")].find((button) => button.dataset.trip === session.opener.dataset.trip);
      opener?.focus({ preventScroll: true });
    }
  }

  function close() {
    opened?.poll.stop();
    opened = null;
    finishClose();
  }

  function dismiss() {
    if (!opened || closing) return;
    const session = opened;
    session.poll.stop();
    opened = null;
    closing = session;
    dialog.classList.add("is-closing");
    Promise.allSettled(dialog.getAnimations().map((animation) => animation.finished)).then(() => {
      if (closing === session) finishClose(session);
    });
  }

  function isBackdrop(event) {
    if (event.target !== dialog) return false;
    const rect = dialog.getBoundingClientRect();
    return event.clientX < rect.left || event.clientX >= rect.right ||
      event.clientY < rect.top || event.clientY >= rect.bottom;
  }

  function setSchedules(groups) {
    close();
    schedules.clear();
    for (const { date, trackingSettings: settings } of groups) {
      if (Array.isArray(settings?.eligible_trip_ids)) {
        schedules.set(date, { settings, eligible: new Set(settings.eligible_trip_ids) });
      }
    }
  }

  function canTrack(trip) {
    return schedules.get(trip.serviceDate)?.eligible.has(trip.trip_id);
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

  async function post(path, payload, signal, leaflet = false) {
    const response = await DashboardUI.request(path, {
      method: "POST", mode: "same-origin", cache: "no-store", signal,
      headers: { "Content-Type": "application/json", ...(leaflet && { "X-Tracking-Map": "leaflet" }) },
      body: JSON.stringify(payload)
    });
    const result = await response.json().catch(() => null);
    if (!response.ok || !result) {
      const error = new Error(result?.error || "The local service could not complete this request.");
      const wait = Number(response.headers.get("Retry-After"));
      error.retryMs = Number.isFinite(wait) && wait > 0 ? wait * 1000 : 0;
      error.pause = result?.pause === true;
      throw error;
    }
    return result;
  }

  function drawMap(session) {
    recenter.disabled = !session.position;
    fit.disabled = !session.position && !Object.keys(session.stops).length && !session.nodes?.some((stop) => stop.point);
    map.show(session.position, session.stops, session.legs, session);
  }

  function renderEstimate(session, active) {
    const eta = detailItem("Estimated remaining duration", active ? duration(active.duration_s) : "—", "vehicle-eta");
    routeActive.replaceChildren(eta,
      detailItem("Remaining distance", active ? distance(active.distance_m) : "—"),
      detailItem("Pax", session.pax ?? session.trip.pax ?? "—")
    );

    const labels = {
      pickup: ["To pickup", "Awaiting pickup · verified"],
      dropoff: ["To drop-off", "Pickup confirmed"],
      inactive: ["No active ETA", "Pickup status not available"],
      unknown: ["Phase unverified", "Pickup unverified"]
    };
    const [phase, pickupStatus] = labels[session.phase] || labels.unknown;
    journeyPhase.textContent = session.phase === "dropoff" ? (active ? pickupStatus + " · " + phase : pickupStatus) : phase;
    const timing = !active?.arrival ? "Estimated arrival unavailable"
      : Date.parse(active.arrival) <= Date.now() ? "Previous ETA has passed"
      : "Estimated arrival · " + formatTime(active.arrival);
    const nodes = [...session.nodes];
    if (!nodes.some((node) => node.role === "pickup")) {
      nodes.unshift({ role: "pickup", endpoint: "pickup", address: session.pickup, scheduled: session.pickupTime });
    }
    if (!nodes.some((node) => node.role === "dropoff")) {
      nodes.push({ role: "dropoff", endpoint: "dropoff", address: session.dropoff, scheduled: session.dropoffTime });
    }
    timeline.replaceChildren(...nodes.map((node) => {
      const role = node.role || "stop";
      const label = role === "pickup" ? "Pickup" : role === "dropoff" ? "Drop-off" : "Stop";
      const scheduled = node.scheduled ?? (node.endpoint === "pickup" ? session.pickupTime
        : node.endpoint === "dropoff" ? session.dropoffTime : null);
      const destination = node.endpoint === session.phase && (session.phase === "pickup" || active);
      const status = [scheduled == null ? "" : "Scheduled " + formatTime(scheduled),
        node.endpoint === "pickup" && session.phase === "pickup" ? pickupStatus : "",
        destination ? timing : ""].filter(Boolean).join(" · ");
      const item = element("li", undefined, "vehicle-journey-" + role);
      item.append(element("strong", label), element("span", node.name || node.address || "Location unavailable"));
      if (status) item.append(element("small", status, "supporting-text"));
      return item;
    }));
  }

  function clearEstimates(session, status) {
    session.lastRoute = null;
    session.legs = [];
    session.activeEstimate = null;
    renderEstimate(session, null);
    routeLegs.replaceChildren();
    routeMessage.textContent = status;
    drawMap(session);
  }

  function renderRoute(session, result) {
    session.routeSource = result.route_source;
    session.stops = { ...session.portalStops, ...result.stops };
    session.legs = Array.isArray(result.legs) ? result.legs : [];
    session.phase = result.phase;
    session.activeEstimate = session.legs.find((leg) => leg.active) || null;
    renderEstimate(session, session.activeEstimate);
    routeLegs.replaceChildren(...session.legs.filter((leg) => !leg.active).map((leg) => {
      const arrival = leg.scenario_arrival ? " · If heading there now: " + formatTime(leg.scenario_arrival) : "";
      return element("li", legNames[leg.kind] + " · " + distance(leg.distance_m) + " · " + duration(leg.duration_s) + arrival);
    }));
    const source = session.legs.length ? result.provider + " · calculated " + formatTime(result.estimated_at) + ". " : "";
    const uncertainty = result.phase === "unknown" ? "Trip phase unverified. Any legs shown are separate estimates. " : "";
    const age = session.source === "school_portal" && session.position
      ? "Driving estimates use the position reported at calculation time. Its GPS age is unknown. " : "";
    const unavailable = session.legs.length ? "" : "Driving route unavailable. ";
    routeMessage.textContent = unavailable + source + age + uncertainty + (result.warnings || []).join(" ");
    drawMap(session);
  }

  function applyPortalLocation(session, result) {
    if (result.source !== "school_portal" || typeof result.active !== "boolean") {
      throw new Error("The local service returned an invalid School Portal result.");
    }
    const position = result.coordinates;
    const valid = position && (position.latitude !== 0 || position.longitude !== 0) &&
      Number.isFinite(position.latitude) && Math.abs(position.latitude) <= 90 &&
      Number.isFinite(position.longitude) && Math.abs(position.longitude) <= 180;
    const previous = session.position;
    session.position = valid ? [position.latitude, position.longitude] : null;
    const unchanged = valid && previous && previous.every((part, index) => part === session.position[index]);
    const previousStops = JSON.stringify(session.portalStops);
    session.portalStops = result.portal_stops || {};
    session.nodes = Array.isArray(result.nodes) ? result.nodes : [];
    session.pax = result.pax;
    const stopsChanged = previousStops !== JSON.stringify(session.portalStops);
    session.stops = stopsChanged ? session.portalStops : { ...session.stops, ...session.portalStops };
    session.pickup = result.pickup_location;
    session.dropoff = result.dropoff_location;
    session.pickupTime = result.pickup_time;
    session.dropoffTime = result.dropoff_time;
    const phaseChanged = session.phase !== result.phase;
    session.phase = result.phase;
    session.fix = result.route_fix;
    if (phaseChanged || stopsChanged || Boolean(previous) !== Boolean(valid)) {
      clearEstimates(session, "Refreshing journey information…");
      session.nextRoute = Date.now();
    } else {
      renderEstimate(session, session.activeEstimate);
    }
    if (!result.active) {
      routeMessage.textContent = "Active ETA is unavailable for this trip status.";
    } else if (!session.routing) {
      routeMessage.textContent = "Driving estimates require the approved routing service.";
    }
    badge.textContent = session.mode === "mock" ? "Fictional · School Portal" : "School Portal";
    message.textContent = !valid ? "The School Portal did not report usable driver coordinates."
      : unchanged ? "Reported position unchanged since the previous check · GPS age unknown."
      : "Latest reported driver position · GPS age unknown.";
    details.replaceChildren(
      detailItem("Driver", session.driver || "—"),
      detailItem("Assigned vehicle", [session.registration, session.vehicleType].filter(Boolean).join(" · ") || "—"),
      detailItem("Portal trip status", session.statusLabel(result.portal_status)),
      detailItem("Last successful check", formatTime(result.fetched_at)),
      detailItem("GPS recorded at", "Unavailable"),
      detailItem("Portal journey duration", result.portal_estimated_duration == null ? "—" : String(result.portal_estimated_duration) + " (as reported)"),
      detailItem("Portal distance", result.portal_distance == null ? "—" : String(result.portal_distance) + " (as reported)")
    );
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
        if (session.source === "school_portal") {
          applyPortalLocation(session, result);
          session.nextGps = Date.now() + session.gpsMs;
        } else {
          applyCartrackLocation(session, result);
        }
      } catch (error) {
        if (signal.aborted) return;
        session.position = null;
        session.fix = null;
        session.recent = false;
        badge.textContent = session.source === "school_portal" ? "School Portal" : "GPS unavailable";
        badge.classList.remove("is-live");
        message.textContent = error.message;
        if (session.source !== "school_portal") details.replaceChildren();
        clearEstimates(session, "Driver-dependent estimates are unavailable.");
        session.nextGps = error.pause && !error.retryMs ? Infinity : Date.now() + Math.max(session.gpsMs, error.retryMs || 0);
      }
    }
    session.leaflet = map.usingLeaflet();
    if (needsRoute(session) && Date.now() >= session.nextRoute) {
      routeMessage.textContent = "Refreshing driving estimates…";
      try {
        const result = await post("/api/school/vehicle-route", { ...session.request, fix: session.fix }, signal, session.leaflet);
        if (signal.aborted) return;
        renderRoute(session, result);
        if (session.legs.length) {
          session.lastRoute = { position: session.position, leaflet: session.routeSource === "onemap" || session.leaflet };
        }
      } catch (error) {
        if (signal.aborted) return;
        clearEstimates(session, "Driving route unavailable. " + error.message);
      }
      session.nextRoute = Date.now() + session.routeMs;
    }

    if (opened === session && !signal.aborted) {
      const next = Math.min(session.nextGps, needsRoute(session) ? session.nextRoute : Infinity);
      if (Number.isFinite(next)) return next - Date.now();
    }
  }

  function applyCartrackLocation(session, result) {
    const position = result.coordinates;
    const valid = position && (position.latitude !== 0 || position.longitude !== 0) &&
      Number.isFinite(position.latitude) && Math.abs(position.latitude) <= 90 &&
      Number.isFinite(position.longitude) && Math.abs(position.longitude) <= 180;
    session.position = valid ? [position.latitude, position.longitude] : null;
    session.registration = result.registration || session.registration;
    heading.textContent = session.registration || "Vehicle tracking";
    session.bearing = result.bearing;
    const phaseChanged = typeof result.phase === "string" && result.phase !== session.phase;
    if (phaseChanged) {
      session.phase = result.phase;
      clearEstimates(session, "Journey phase changed. Refreshing estimates…");
      session.nextRoute = Date.now();
    }
    const recent = Boolean(valid && result.freshness === "recent");
    const verified = Boolean(result.route_fix);
    if ((session.recent && !recent) || (session.fix && !verified)) {
      clearEstimates(session, "Vehicle-dependent estimates were cleared.");
    }
    if (recent !== session.recent || verified !== Boolean(session.fix)) session.nextRoute = Date.now();
    session.recent = recent;
    session.fix = result.route_fix || null;
    badge.textContent = session.mode === "live" ? (recent ? "Live GPS" : "GPS unavailable or stale") : "Fictional trip";
    badge.classList.toggle("is-live", session.mode === "live" && recent);
    if (session.routing && !verified) routeMessage.textContent = "A verified fleet match is required for trip routes.";
    message.textContent = !result.vehicle_found ? "Cartrack did not find a matching vehicle."
      : !valid ? "The vehicle was found, but GPS coordinates are unavailable."
      : result.freshness === "stale" ? "Stale GPS position · showing the last report."
      : result.freshness !== "recent" ? "Latest reported position · update age could not be verified."
      : "Latest reported position";
    details.replaceChildren(
      detailItem("Vehicle speed", typeof result.speed_kmh === "number" ? result.speed_kmh + " km/h" : "—"),
      detailItem("Ignition", result.ignition === true ? "On" : result.ignition === false ? "Off" : "Unknown"),
      detailItem("Last GPS update", formatTime(result.gps_updated))
    );
    session.nextGps = Date.now() + session.gpsMs;
    drawMap(session);
  }

  async function track(trip, opener) {
    if (!canTrack(trip)) return;
    const { settings: options } = schedules.get(trip.serviceDate);
    close();
    const session = {
      request: { date: trip.serviceDate, trip_id: trip.trip_id },
      mode: options.mode, source: options.source, routing: options.routing_enabled === true,
      gpsMs: (options.gps_interval || 30) * 1000, routeMs: (options.route_interval || 90) * 1000,
      nextGps: 0, nextRoute: 0, position: null, stops: {}, legs: [], nodes: [], trip, opener,
      phase: "unknown", portalStops: {}, registration: trip.driver_plate_number || "",
      driver: trip.driver_name, vehicleType: trip.vehicle_type, statusLabel,
      pickup: trip.routing_pickup || trip.first_location, dropoff: trip.routing_dropoff || trip.dropoff_location
    };
    session.poll = createTrackingPoll(() => refresh(session));
    opened = session;
    heading.textContent = session.registration || "Vehicle tracking";
    badge.textContent = session.source === "school_portal"
      ? (session.mode === "mock" ? "Fictional · School Portal" : "School Portal")
      : (session.mode === "live" ? "Waiting for GPS" : "Fictional trip");
    renderEstimate(session, null);
    message.textContent = "Loading the vehicle map…";
    routeMessage.textContent = session.routing ? "" : "External live geocoding and routing are off.";
    dialog.showModal();
    dialog.scrollTop = 0;
    const { signal } = session.poll;
    const outline = options.street_tiles ? null : await fetch("/SCHOOL/singapore-map.json", { mode: "same-origin", signal })
      .then((response) => response.ok ? response.json() : null).catch(() => null);
    if (signal.aborted) return;
    mapSection.hidden = false;
    map.initialize(outline, options.street_tiles === true,
      () => post("/api/school/vehicle-map-load", session.request, signal));
    message.textContent = "Retrieving the latest reported position…";
    session.poll.start();
  }

  function action(trip) {
    if (!canTrack(trip)) return null;
    const button = element("button", "Track Vehicle", "button secondary vehicle-track-button");
    button.type = "button";
    button.dataset.trip = trip.serviceDate + ":" + trip.trip_id;
    button.addEventListener("click", () => track(trip, button));
    return button;
  }

  get("vehicle-tracking-close").addEventListener("click", dismiss);
  dialog.addEventListener("cancel", (event) => { event.preventDefault(); dismiss(); });
  dialog.addEventListener("pointerdown", (event) => {
    backdropPress = event.button === 0 && isBackdrop(event) ? event : null;
  });
  dialog.addEventListener("pointercancel", () => { backdropPress = null; });
  dialog.addEventListener("pointerup", (event) => {
    const press = backdropPress;
    backdropPress = null;
    if (press?.pointerId === event.pointerId && isBackdrop(event) &&
        Math.hypot(event.clientX - press.clientX, event.clientY - press.clientY) < 8) dismiss();
  });
  recenter.addEventListener("click", map.recenter);
  fit.addEventListener("click", map.fit);
  get("vehicle-map-zoom-in").addEventListener("click", () => map.zoom(1));
  get("vehicle-map-zoom-out").addEventListener("click", () => map.zoom(-1));
  get("vehicle-map-retry").addEventListener("click", map.retry);
  expand.addEventListener("click", () => setExpanded(!dialog.classList.contains("vehicle-map-expanded")));
  return { setSchedules, close, action };
}
