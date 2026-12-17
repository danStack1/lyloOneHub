"use strict";

const assert = require("node:assert/strict");
const test = require("node:test");
const { STREET_ZOOM, DEFAULT_TILE_URL, createTileStatus } = require("../SCHOOL/vehicle-map.js");

test("street maps use OneMap's documented Default endpoint and zoom bounds", () => {
  assert.equal(DEFAULT_TILE_URL, "https://www.onemap.gov.sg/maps/tiles/Default/{z}/{x}/{y}.png");
  assert.deepEqual(STREET_ZOOM, { min: 11, max: 19 });
});

test("failed and partial tile batches are reported and a new successful view clears the warning", () => {
  const messages = [];
  const tiles = createTileStatus((message, retry) => messages.push({message, retry}));
  tiles.start();
  tiles.failed();
  tiles.complete();
  assert.match(messages.at(-1).message, /could not load/);
  assert.equal(messages.at(-1).retry, true);
  tiles.start();
  tiles.failed();
  tiles.loaded();
  tiles.complete();
  assert.match(messages.at(-1).message, /Retry street tiles/);
  assert.equal(messages.at(-1).retry, true);
  tiles.start();
  tiles.loaded();
  tiles.complete();
  assert.deepEqual(messages.at(-1), {message: "OneMap Default streets", retry: false});
});
