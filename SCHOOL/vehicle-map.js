"use strict";

const STREET_ZOOM = { min: 11, max: 19 };
const DEFAULT_TILE_URL = "https://www.onemap.gov.sg/maps/tiles/Default/{z}/{x}/{y}.png";

function createTileStatus(report) {
  let loaded = 0;
  let failed = 0;
  return {
    start() {
      loaded = 0;
      failed = 0;
      report("Loading OneMap streets…", false);
    },
    loaded() { loaded++; },
    failed() {
      failed++;
      report("OneMap street tiles could not load. Select Retry street tiles.", true);
    },
    complete() {
      if (loaded && failed) report("Some OneMap tiles are unavailable. Select Retry street tiles.", true);
      else if (failed) report("OneMap street tiles could not load. Select Retry street tiles.", true);
      else if (loaded) report("OneMap Default streets", false);
      else report("OneMap street tiles are unavailable for this view.", true);
    }
  };
}

if (typeof module !== "undefined") module.exports = { STREET_ZOOM, DEFAULT_TILE_URL, createTileStatus };

let mapboxAssets;
function loadTrackingMapbox() {
  if (!mapboxAssets) {
    const base = "https://api.mapbox.com/mapbox-gl-js/v3.37.0/mapbox-gl.";
    mapboxAssets = Promise.all(["css", "js"].map((type) => new Promise((resolve, reject) => {
      const asset = document.createElement(type === "css" ? "link" : "script");
      if (type === "css") {
        asset.rel = "stylesheet";
        asset.href = base + type;
      } else asset.src = base + type;
      asset.onload = resolve;
      asset.onerror = reject;
      document.head.append(asset);
    }))).catch((error) => { mapboxAssets = null; throw error; });
  }
  return mapboxAssets;
}

const toLngLat = ([lat, lng]) => [lng, lat];

function createVehicleMap(container, note, retryButton) {
  const singapore = L.latLngBounds([1.16, 103.502], [1.56073, 104.11475]);
  const { element, icon } = DashboardUI;
  let map, markers, paths, tileLayer, vehicle, pinPositions, resizeObserver;
  let pins = new Map();
  const fittedKeys = new Set();
  let lastRoutes;
  const emptyRoutes = [];
  let userMoved = false;
  let streetTiles = false;
  let vehicleFrame = 0;

  const config = document.querySelector('meta[name="tracking-mapbox"]');
  const toggle = document.getElementById("vehicle-map-provider");
  let generation = 0, timeout, gl, latest, fallbackMessage = "";
  let styleReady = false;

  function alignLabels() {
    if (!gl) return;
    const middle = container.clientWidth / 2;
    for (const { marker, point } of pins.values()) {
      marker.getElement().classList.toggle("label-left", gl.project(toLngLat(point)).x > middle);
    }
  }

  function initialize(outline, useStreetTiles, reserveLoad, preferMapbox = true) {
    clear();
    streetTiles = useStreetTiles;
    const id = generation;
    toggle.onclick = () => {
      const data = latest;
      initialize(outline, useStreetTiles, reserveLoad, !gl);
      if (data) show(...data);
    };
    function fallback() {
      if (id !== generation) return;
      const data = latest;
      clear();
      fallbackMessage = "Mapbox unavailable. ";
      initializeLeaflet(outline);
      if (data) show(...data);
    }
    if (!preferMapbox || !config) return initializeLeaflet(outline);
    if (!config.content) return fallback();
    report("Loading Mapbox streets...", false);
    timeout = setTimeout(fallback, 20000);
    reserveLoad().then(({ allowed }) => {
      if (id !== generation) return;
      if (!allowed) {
        fallback();
        note.textContent = "Mapbox load budget exhausted or unavailable. " + note.textContent;
        return;
      }
      return loadTrackingMapbox();
    }).then(() => {
      if (id !== generation) return;
      if (!mapboxgl.supported()) return fallback();
      gl = new mapboxgl.Map({
        container, accessToken: config.content, center: [103.81, 1.32], zoom: 12,
        style: "mapbox://styles/mapbox/standard", maxPitch: 0, dragRotate: false,
        config: { basemap: {
          theme: "faded", lightPreset: "day", show3dObjects: false,
          showPointOfInterestLabels: false, showTransitLabels: false,
          showRoadLabels: true, showPlaceLabels: true
        } }
      });
      gl.on("error", (event) => {
        if (id !== generation) return;
        if (!event.tile || [401, 403].includes(event.error?.status)) fallback();
        else report("Some Mapbox streets could not load.", false);
      });
      gl.on("webglcontextlost", fallback);
      gl.on("move", alignLabels);
      gl.on("movestart", (event) => { if (event.originalEvent) trackInteraction(); });
      gl.once("load", () => {
        if (id !== generation) return;
        clearTimeout(timeout);
        styleReady = true;
        report("Mapbox Standard", false);
        lastRoutes = null;
        if (latest) show(...latest);
      });
      resizeObserver = new ResizeObserver(resize);
      resizeObserver.observe(container);
      if (latest) show(...latest);
    }).catch(fallback);
  }

  function report(message, retry) {
    note.textContent = fallbackMessage + message;
    note.classList.toggle("vehicle-map-warning", retry);
    retryButton.hidden = !retry;
  }

  function asLatLng(value) {
    return Array.isArray(value) && value.length === 2 && value.every(Number.isFinite)
      && Math.abs(value[0]) <= 90 && Math.abs(value[1]) <= 180 && (value[0] !== 0 || value[1] !== 0) ? value : null;
  }

  function trackInteraction() { userMoved = true; }

  function initializeLeaflet(outline) {
    map = L.map(container, {
      crs: L.CRS.EPSG3857, minZoom: STREET_ZOOM.min, maxZoom: STREET_ZOOM.max,
      zoomControl: false, attributionControl: true
    }).setView([1.32, 103.81], 12);
    map.attributionControl.setPrefix(false);
    if (!streetTiles && outline?.polygons?.length) {
      L.geoJSON({ type: "MultiPolygon", coordinates: outline.polygons }, {
        interactive: false, style: { color: "#a3b5ae", weight: 1, fillColor: "#e7eee4", fillOpacity: 0.85 },
        attribution: "Regional outline · Natural Earth"
      }).addTo(map);
    }
    if (streetTiles) {
      const status = createTileStatus(report);
      tileLayer = L.tileLayer(DEFAULT_TILE_URL, {
        bounds: singapore, minZoom: STREET_ZOOM.min, maxZoom: STREET_ZOOM.max,
        noWrap: true, referrerPolicy: "no-referrer",
        attribution: '<img class="onemap-attribution-logo" src="/SCHOOL/vendor/onemap-logo.png" alt="OneMap"> ' +
          '<a href="https://www.onemap.gov.sg/" target="_blank" rel="noopener noreferrer">OneMap</a> © contributors | ' +
          '<a href="https://www.sla.gov.sg/" target="_blank" rel="noopener noreferrer">Singapore Land Authority</a>'
      });
      tileLayer.on({ loading: status.start, tileload: status.loaded, tileerror: status.failed, load: status.complete });
      status.start();
      tileLayer.addTo(map);
      map.on("moveend", () => {
        if (!singapore.intersects(map.getBounds())) report("This view is outside OneMap’s Singapore street coverage.", false);
      });
    } else report(outline ? "Street tiles are disabled for this session. Showing the regional outline."
      : "Street tiles are disabled for this session. Local outline unavailable.", false);

    paths = L.layerGroup().addTo(map);
    markers = L.layerGroup().addTo(map);
    map.on("dragstart", trackInteraction);
    container.addEventListener("wheel", trackInteraction, { passive: true });
    container.addEventListener("keydown", trackInteraction);
    container.addEventListener("dblclick", trackInteraction);
    resizeObserver = new ResizeObserver(resize);
    resizeObserver.observe(container);
    requestAnimationFrame(resize);
  }

  function resize() {
    gl?.resize();
    map?.invalidateSize({ pan: false, debounceMoveend: true });
  }

  function fit() {
    if ((!map && !gl) || !pinPositions.length) return;
    resize();
    if (gl) {
      const bounds = new mapboxgl.LngLatBounds();
      pinPositions.forEach((point) => bounds.extend(toLngLat(point)));
      gl.fitBounds(bounds, { padding: 48, maxZoom: 16, duration: 0 });
      return;
    }
    if (pinPositions.length === 1) map.setView(pinPositions[0], 15, { animate: false });
    else map.fitBounds(L.latLngBounds(pinPositions), { padding: [44, 44], maxZoom: 16, animate: false });
  }

  function markerIcon(kind, label, bearing, openPopup, number) {
    const body = element("span", undefined, "fleet-pin fleet-pin-" + kind);
    if (kind === "vehicle") {
      body.append(icon("fleet-car", "fleet-car-glyph"));
      if (Number.isInteger(bearing) && bearing >= 0 && bearing <= 360) {
        body.firstElementChild.style.transform = "rotate(" + bearing + "deg)";
      }
    } else body.textContent = number || (kind === "pickup" ? "P" : "D");

    const content = element("span", undefined, "fleet-pin-content");
    content.append(body, element("span", label, "fleet-pin-label"));
    if (gl) return content;
    if (openPopup) {
      L.DomEvent.disableClickPropagation(content);
      content.addEventListener("click", openPopup);
    }
    return L.divIcon({ className: "fleet-marker", html: content, iconSize: [32, 32], iconAnchor: [16, 16] });
  }

  function moveVehicle(marker, target) {
    cancelAnimationFrame(vehicleFrame);
    const origin = marker.getLatLng();
    if (matchMedia("(prefers-reduced-motion: reduce)").matches || map.distance(origin, target) > 1500) {
      marker.setLatLng(target);
      return;
    }
    const started = performance.now();
    function move(now) {
      const progress = Math.min(1, (now - started) / 420);
      marker.setLatLng([
        origin.lat + (target[0] - origin.lat) * progress,
        origin.lng + (target[1] - origin.lng) * progress
      ]);
      if (progress < 1) vehicleFrame = requestAnimationFrame(move);
    }
    vehicleFrame = requestAnimationFrame(move);
  }

  function updatePin(key, point, label, bearing, kind = key, stop = null, number = null) {
    const saved = pins.get(key);
    if (!point) {
      if (key === "vehicle") cancelAnimationFrame(vehicleFrame);
      if (saved) gl ? saved.marker.remove() : markers.removeLayer(saved.marker);
      pins.delete(key);
      return;
    }
    pinPositions.push(point);
    const appearance = JSON.stringify([label, bearing, stop?.address, stop?.scheduled, kind, number]);
    if (gl) {
      const node = saved?.marker.getElement() || element("div", undefined, "tracking-gl-pin");
      const marker = saved?.marker || new mapboxgl.Marker({ element: node }).setLngLat(toLngLat(point)).addTo(gl);
      if (saved) marker.setLngLat(toLngLat(point));
      if (appearance !== saved?.appearance) {
        node.style.zIndex = kind === "vehicle" ? "2" : "1";
        node.replaceChildren(markerIcon(kind, label, bearing, null, number));
        node.title = label;
        if (stop) marker.setPopup(new mapboxgl.Popup({ offset: 18 }).setDOMContent(stopDetails(label, stop)));
      }
      pins.set(key, { marker, appearance, point });
      return;
    }
    const openPopup = stop ? (event) => {
      event.stopPropagation();
      marker.openPopup();
    } : undefined;
    const marker = saved?.marker || L.marker(point, { icon: markerIcon(kind, label, bearing, openPopup, number),
      keyboard: Boolean(stop), autoPanOnFocus: false, zIndexOffset: kind === "vehicle" ? 300 : 100 }).addTo(markers);
    if (saved && (point[0] !== saved.point[0] || point[1] !== saved.point[1])) {
      if (kind === "vehicle") moveVehicle(marker, point);
      else marker.setLatLng(point);
    }
    if (saved && appearance !== saved.appearance) marker.setIcon(markerIcon(kind, label, bearing, openPopup, number));
    if (stop && appearance !== saved?.appearance) {
      marker.unbindPopup().bindPopup(stopDetails(label, stop));
    }
    pins.set(key, { marker, appearance, point });
  }

  function stopDetails(label, stop) {
    const content = element("div", undefined, "fleet-stop-popup");
    content.append(element("strong", label));
    if (stop.address && stop.address !== label) content.append(element("div", stop.address));
    if (stop.scheduled != null) content.append(element("small", "Scheduled " + stop.scheduled));
    return content;
  }

  function show(position, stops = {}, routes = [], telemetry = {}) {
    latest = [position, stops, routes, telemetry];
    if (!map && !gl) return;
    const mapboxRoute = telemetry.routeSource === "mapbox";
    const restricted = !mapboxRoute && streetTiles && config?.content && config.dataset.overlay !== "1";
    toggle.hidden = Boolean(fallbackMessage) || !restricted || (gl && !routes.some((leg) => leg.segments?.length));
    toggle.textContent = gl ? "View route on OneMap" : "Return to Mapbox";
    if (gl && restricted && telemetry.routeSource === "onemap-fallback" && !toggle.hidden) {
      telemetry.routeSource = "onemap";
      toggle.onclick();
      return;
    }
    if (gl && restricted) stops = telemetry.portalStops || {};
    vehicle = asLatLng(position);
    pinPositions = [];
    updatePin("vehicle", vehicle, telemetry.registration || "Vehicle", telemetry.bearing);
    const nodes = telemetry.nodes || [];
    const visible = new Set(["vehicle"]);
    for (const kind of ["pickup", "dropoff"]) {
      if (!nodes.some((stop) => stop.endpoint === kind)) {
        visible.add(kind);
        const label = kind === "pickup" ? "Pickup" : "Drop-off";
        const address = telemetry[kind];
        updatePin(kind, asLatLng(stops[kind]), address || label, undefined, kind, { address });
      }
    }
    const displayedNodes = nodes.length ? nodes : (stops.via || []);
    let intermediate = 0;
    displayedNodes.forEach((stop, index) => {
      const key = "stop-" + index;
      visible.add(key);
      const kind = stop.role === "dropoff" || stop.role === "pickup" ? stop.role : "stop";
      const label = stop.name || stop.address || (kind === "pickup" ? "Pickup" : kind === "dropoff" ? "Drop-off" : "Stop");
      updatePin(key, asLatLng(stop.point) || asLatLng(stops[stop.endpoint]), label, undefined, kind, stop, stop.endpoint ? null : String(++intermediate));
    });
    for (const key of pins.keys()) {
      if (!visible.has(key)) updatePin(key, null);
    }

    if ((gl && restricted) || (!gl && mapboxRoute)) routes = emptyRoutes;
    if (routes !== lastRoutes) {
      if (!gl) paths.clearLayers();
      const features = [];
      for (const route of [...routes.filter((leg) => !leg.active), ...routes.filter((leg) => leg.active)]) {
        // Keep each road segment separate, even when OneMap snaps a stop to different lanes.
        const segments = route.segments ?? [route.points];
        if (!Array.isArray(segments) || !segments.every(Array.isArray)) continue;
        const points = segments.map((line) => line.map(asLatLng));
        if (!points.length || points.some((line) => line.length < 2 || line.some((point) => !point))) continue;
        if (gl) {
          features.push({ type: "Feature", properties: { active: Boolean(route.active) },
            geometry: { type: "MultiLineString", coordinates: points.map((line) => line.map(toLngLat)) } });
          continue;
        }
        // Draw only the geometry supplied by routing. Dashed comparison legs have no verified progress.
        for (const style of [{ color: "#fff", weight: route.active ? 10 : 6 },
          { color: route.active ? "#2563eb" : "#3982dc", weight: route.active ? 7 : 5 }]) {
          L.polyline(points, { ...style, dashArray: route.active ? null : "7 6", opacity: 0.95,
            interactive: false }).addTo(paths);
        }
      }
      if (gl && styleReady) {
        const data = { type: "FeatureCollection", features };
        const source = gl.getSource("trip-road");
        if (source) source.setData(data);
        else if (features.length) {
          gl.addSource("trip-road", { type: "geojson", data });
          for (const active of [false, true]) {
            gl.addLayer({
              id: active ? "active-road" : "planned-road", type: "line", source: "trip-road", slot: "middle",
              filter: ["==", ["get", "active"], active],
              layout: { "line-join": "round", "line-cap": "round" },
              paint: { "line-color": "#1464ed", "line-width": active ? 7 : 5,
                ...(!active && { "line-dasharray": [2, 2] }) }
            });
          }
        }
      }
      lastRoutes = routes;
    }
    // A route may supply geocoded stops after the first driver fix.
    // Only fit on first appearance, never on routine position updates.
    if (!userMoved && [...pins.keys()].some((key) => !fittedKeys.has(key))) {
      for (const key of pins.keys()) fittedKeys.add(key);
      fit();
    }
    alignLabels();
  }

  function clear() {
    generation++;
    styleReady = false;
    clearTimeout(timeout);
    latest = null;
    fallbackMessage = "";
    toggle.hidden = true;
    toggle.onclick = null;
    resizeObserver?.disconnect();
    gl?.remove();
    gl = null;
    cancelAnimationFrame(vehicleFrame);
    map?.stop();
    map?.remove();
    map = null;
    tileLayer = null;
    vehicle = null;
    pinPositions = [];
    pins = new Map();
    lastRoutes = null;
    fittedKeys.clear();
    userMoved = false;
    container.removeEventListener("wheel", trackInteraction);
    container.removeEventListener("keydown", trackInteraction);
    container.removeEventListener("dblclick", trackInteraction);
    retryButton.hidden = true;
  }

  return {
    initialize, show, clear, resize,
    usingLeaflet() { return Boolean(map); },
    fit() { userMoved = true; fit(); },
    zoom(delta) { if (gl) { userMoved = true; gl.zoomTo(gl.getZoom() + delta); } else if (map) { userMoved = true; map.setZoom(map.getZoom() + delta); } },
    retry() { tileLayer?.redraw(); },
    recenter() { if (gl && vehicle) { userMoved = true; gl.panTo(toLngLat(vehicle)); } else if (map && vehicle) { userMoved = true; map.panTo(vehicle); } }
  };
}
