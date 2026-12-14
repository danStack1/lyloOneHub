"use strict";

const assert = require("node:assert/strict");
const test = require("node:test");
const { createTrackingPoll } = require("../SCHOOL/vehicle-tracking.js");

function fakeTimers() {
  const jobs = new Map();
  let index = 0;
  return { jobs, timers: {
    schedule(fn) { jobs.set(++index, fn); return index; },
    cancel(id) { jobs.delete(id); }
  } };
}

test("tracking queues the next cycle only after the current request settles", async () => {
  const { jobs, timers } = fakeTimers();
  let finish;
  let calls = 0;
  const poll = createTrackingPoll(() => {
    calls++;
    return new Promise((resolve) => { finish = resolve; });
  }, timers);
  const initial = poll.start();
  poll.start();
  assert.equal(calls, 1);
  assert.equal(jobs.size, 0);
  finish(1000);
  await initial;
  assert.equal(jobs.size, 1);
  const [key, next] = jobs.entries().next().value;
  jobs.delete(key);
  const inFlight = next();
  assert.equal(calls, 2);
  assert.equal(jobs.size, 0);
  poll.stop();
  assert.equal(poll.signal.aborted, true);
  finish(1000);
  await inFlight;
  assert.equal(jobs.size, 0);
});

test("closing a tracking panel cancels the scheduled refresh", async () => {
  const { jobs, timers } = fakeTimers();
  const poll = createTrackingPoll(async () => 1000, timers);
  await poll.start();
  assert.equal(jobs.size, 1);
  poll.stop();
  assert.equal(jobs.size, 0);
  assert.equal(poll.signal.aborted, true);
});
