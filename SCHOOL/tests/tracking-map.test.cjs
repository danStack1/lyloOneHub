"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const source = fs.readFileSync(__dirname + "/../vehicle-map.js", "utf8");

function setup(overlay, supported = true) {
  const markers = [], maps = [], sources = {}, toggle = {};
  function element(tag, textContent, className) {
    return { textContent, className, style: {}, classList: { toggle() {} },
      addEventListener() {}, append(...children) { this.children = children; },
      replaceChildren(child) { this.child = child; }, removeEventListener() {} };
  }
  const context = vm.createContext({
    setTimeout, clearTimeout, cancelAnimationFrame() {}, requestAnimationFrame() {},
    document: { querySelector: () => ({ content: "pk.test.mock", dataset: { overlay } }),
      getElementById: () => toggle, createElement: element, head: { append(asset) { asset.onload(); } } },
    L: {
      CRS: {}, latLngBounds() {},
      map: () => ({
        setView() { return this; }, attributionControl: { setPrefix() {} },
        on() {}, stop() {}, remove() {}
      }),
      layerGroup: () => ({ addTo() {} })
    }, DashboardUI: { element, icon: element },
    ResizeObserver: class { observe() {} disconnect() {} },
    mapboxgl: {
      supported: () => supported,
      Map: class {
        constructor(options) { this.options = options; maps.push(this); }
        once(event, handler) { this[event] = handler; }
        on() {} remove() {} resize() {} project() { return { x: 0 }; }
        fitBounds(bounds) { this.bounds = bounds.points; }
        getSource(key) { return sources[key]; }
        addSource(key, {data}) { sources[key] = { data, setData(next) { this.data = next; } }; }
        addLayer() {}
      },
      LngLatBounds: class { points = []; extend(point) { this.points.push(point); } },
      Marker: class {
        constructor({element}) { this.node = element; markers.push(this); }
        setLngLat(point) { this.point = point; return this; }
        getElement() { return this.node; }
        addTo() { return this; }
        setPopup() {}
      },
      Popup: class { setDOMContent() {} }
    }
  });
  vm.runInContext(source, context);
  const note = element();
  const map = context.createVehicleMap(element(), note, element());
  map.initialize(null, supported, async () => ({ allowed: true }));
  return { map, markers, maps, sources, toggle, note };
}

const tick = () => new Promise(resolve => setImmediate(resolve));

test("unsupported WebGL switches to the local Leaflet view", async () => {
  const { map, note, maps } = setup("0", false);
  await tick();
  assert.equal(maps.length, 0);
  assert.match(note.textContent, /Mapbox unavailable.*Local outline/);
  map.clear();
});
const trip = { nodes: [
  { endpoint: "pickup", role: "pickup", name: "A", point: [1.29, 103.78] },
  { role: "pickup", name: "B", point: [1.31, 103.79] },
  { endpoint: "dropoff", role: "dropoff", name: "C", point: [1.32, 103.81] }
] };
const legs = [{ active: true, segments: [[[1.3, 103.77], [1.295, 103.775], [1.29, 103.78]]] }];

test("queued fixes, numbered stops, driver reuse and only supplied geometry", async () => {
  const { map, markers, maps, sources } = setup("1");
  map.show([1.3, 103.77], {}, legs, trip);
  await tick();
  maps[0].load();
  assert.equal(maps[0].options.config.basemap.theme, "faded");
  assert.equal(maps[0].bounds.length, 4);
  assert.equal(markers[2].node.child.children[0].textContent, "1");
  assert.equal(markers[2].node.child.children[1].textContent, "B");
  assert.equal(sources["trip-road"].data.features[0].geometry.coordinates[0][1][0], 103.775);
  map.show([1.301, 103.78], {}, [], trip);
  assert.equal(sources["trip-road"].data.features.length, 0);
  assert.equal(maps.length, 1);
  assert.equal(markers.length, 4);
  assert.deepEqual([...markers[0].point], [103.78, 1.301]);
  map.clear();
});

test("OneMap geometry stays off Mapbox by default", async () => {
  const { map, maps, sources, toggle } = setup("0");
  await tick();
  maps[0].load();
  map.show([1.3, 103.77], {}, legs, trip);
  assert.equal(toggle.hidden, false);
  assert.equal(sources["trip-road"], undefined);
  map.clear();
});

test("closing during asset loading cancels map creation", async () => {
  const { map, maps } = setup("0");
  map.clear();
  await tick();
  assert.equal(maps.length, 0);
});

test("stationary drivers skip routing until cumulative movement or a new trip phase", () => {
  const { needsRoute } = require("../vehicle-tracking.js");
  const state = { routing: true, fix: "mock", lastRoute: { position: [1.3, 103.78] }, position: [1.3001, 103.78] };
  assert.equal(needsRoute(state), false);
  state.position = [1.3003, 103.78];
  assert.equal(needsRoute(state), true);
  state.lastRoute = null;
  assert.equal(needsRoute(state), true);
  state.fix = null;
  assert.equal(needsRoute(state), false);
});

test("Mapbox routes remain visible when OneMap fallback is configured", async () => {
  const { map, maps, sources, toggle } = setup("0");
  await tick();
  maps[0].load();
  map.show([1.3, 103.77], {}, legs, { ...trip, routeSource: "mapbox" });
  assert.equal(toggle.hidden, true);
  assert.equal(sources["trip-road"].data.features.length, 1);
  map.show([1.3, 103.77], {}, legs, trip);
  assert.equal(sources["trip-road"].data.features.length, 0);
  map.clear();
});
