"use strict";

// Leaflet and the fallback outline are served locally. OneMap tiles are opt-in.
function createVehicleMap(container, note) {
  const singapore = L.latLngBounds([1.144, 103.535], [1.494, 104.502]);
  const tilesUrl = "https://www.onemap.gov.sg/maps/tiles/Default/{z}/{x}/{y}.png";
  let map, markers, paths, tileLayer, vehicle, pinPositions;
  let fittedStops = "";

  function asLatLng(value) {
    if (Array.isArray(value) && value.length === 2 && value.every(Number.isFinite)) return value;
    return null;
  }

  function initialize(outline, streetTiles) {
    clear();
    map = L.map(container, { minZoom: 9, maxZoom: 19, attributionControl: true }).setView([1.32, 103.81], 11);
    map.attributionControl.setPrefix(false);
    if (outline?.polygons?.length) {
      L.geoJSON({ type: "MultiPolygon", coordinates: outline.polygons }, {
        interactive: false, style: { color: "#96aea6", weight: 1, fillColor: "#e2eee0", fillOpacity: 0.85 },
        attribution: "Regional outline · Natural Earth"
      }).addTo(map);
    }
    if (streetTiles) {
      tileLayer = L.tileLayer(tilesUrl, {
        bounds: singapore, minNativeZoom: 11, maxNativeZoom: 19, noWrap: true, referrerPolicy: "no-referrer",
        attribution: '<img class="onemap-attribution-logo" src="/SCHOOL/vendor/onemap-logo.png" alt="OneMap"> ' +
          '<a href="https://www.onemap.gov.sg/" target="_blank" rel="noopener noreferrer">OneMap</a> © contributors | ' +
          '<a href="https://www.sla.gov.sg/" target="_blank" rel="noopener noreferrer">Singapore Land Authority</a>'
      });
      tileLayer.on("loading", () => { note.textContent = "Loading OneMap streets…"; });
      tileLayer.on("load", () => {
        if (!note.textContent.includes("unavailable")) note.textContent = "OneMap street view.";
      });
      tileLayer.on("tileerror", () => { note.textContent = "Some OneMap tiles are unavailable. Local outline shown where available."; });
      tileLayer.addTo(map);
    } else {
      note.textContent = "Local outline · OneMap street tiles are off.";
    }
    markers = L.layerGroup().addTo(map);
    paths = L.layerGroup().addTo(map);
  }

  function fit() {
    if (!map || !pinPositions?.length) return;
    map.invalidateSize();
    if (pinPositions.length === 1) map.setView(pinPositions[0], 15);
    else map.fitBounds(L.latLngBounds(pinPositions), { padding: [30, 30], maxZoom: 15 });
  }

  function show(position, stops = {}, routes = []) {
    if (!map) return;
    markers.clearLayers();
    paths.clearLayers();
    pinPositions = [];
    vehicle = asLatLng(position);
    for (const [point, color, label] of [
      [asLatLng(stops.pickup), "#15803d", "Pickup"], [asLatLng(stops.dropoff), "#b91c1c", "Drop-off"],
      [vehicle, "#2563eb", "Vehicle"]
    ]) {
      if (!point) continue;
      pinPositions.push(point);
      L.circleMarker(point, { color: "#fff", weight: 2, radius: label === "Vehicle" ? 9 : 8, fillColor: color,
        fillOpacity: 1 }).bindTooltip(label).addTo(markers);
    }
    for (const route of routes) {
      const points = Array.isArray(route.points) ? route.points.map(asLatLng).filter(Boolean) : [];
      if (points.length > 1) {
        L.polyline(points, { weight: route.active ? 5 : 3, color: route.active ? "#2563eb" : "#64748b",
          dashArray: route.active ? null : "6 5", opacity: 0.88 }).addTo(paths);
      }
    }
    const signature = JSON.stringify([Boolean(vehicle), stops.pickup, stops.dropoff]);
    if (signature !== fittedStops) { fittedStops = signature; fit(); }
  }

  function clear() {
    map?.remove();
    map = null;
    vehicle = null;
    pinPositions = [];
    fittedStops = "";
  }

  return {
    initialize, show, clear, fit,
    resize() { map?.invalidateSize(); },
    recenter() { if (map && vehicle) map.setView(vehicle, Math.max(map.getZoom(), 15)); }
  };
}
