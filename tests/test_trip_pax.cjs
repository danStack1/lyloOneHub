"use strict";
const assert = require("node:assert/strict");
const test = require("node:test");
const { runPaxQueue } = require("../SCHOOL/trip-pax.js");

test("date change aborts in-flight updates and discards all remaining trips", async () => {
  const controller = new AbortController();
  const started = [];
  const events = [];
  const pending = [];
  const queue = runPaxQueue(["1", "2", "3", "4"], 2, controller.signal,
    trip => new Promise(resolve => { started.push(trip); pending.push(resolve); }),
    (trip, state) => events.push([trip, state]));
  assert.deepEqual(started, ["1", "2"]);
  controller.abort();
  for (const finish of pending) finish(10);
  await queue;
  assert.deepEqual(started, ["1", "2"]);
  assert.deepEqual(events, [["1", "loading"], ["2", "loading"]]);
});

test("rate-limit response stops the remaining queued work", async () => {
  const controller = new AbortController();
  const received = [];
  const paused = await runPaxQueue(["1", "2"], 1, controller.signal, async trip => {
    received.push(trip);
    throw Object.assign(new Error("Wait before retrying"), { pause: true });
  }, () => {});
  assert.deepEqual(received, ["1"]);
  assert.equal(paused, "Wait before retrying");
});
