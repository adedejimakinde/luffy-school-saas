/**
 * The live view of a sitting (`cbt/live_api.py`, `/tests/live/`): each student's status in
 * plain words, answered out of the paper, time left counted down between answers, the
 * flags, and the refresh: every 15 seconds, paused while the tab is hidden, stopped once
 * the school says nobody is writing and nobody else can start, and waiting on a 429.
 */

import { test } from "node:test";
import assert from "node:assert/strict";

import { mount, routeOf } from "../../static/test-live/app.js";
import * as states from "../../static/test-live/states.js";
import { fakeRoot } from "./fake_dom.js";

const NOW = "2026-11-09T08:20:00+00:00";

const VIEW = {
  test_id: 9,
  title: "First CA <i>test</i>",
  now: NOW,
  opens_at: "2026-11-09T08:00:00+00:00",
  closes_at: "2026-11-09T11:00:00+00:00",
  questions: 40,
  class_id: null,
  classes: [
    { id: 3, name: "JSS 1A", open: true },
    { id: 4, name: "JSS 1B", open: false },
  ],
  summary: { started: 3, writing: 1, offline: 1, submitted: 1, not_started: 1 },
  rows: [
    { student_id: 42, name: "Emeka Nwosu", admission_number: "SM/002", class_name: "JSS 1A", status: "offline", number: 1, answered: 7, deadline: "2026-11-09T08:45:00+00:00", last_seen_at: "2026-11-09T08:12:00+00:00", submitted_at: null, extra_minutes: 0, left_page: 0, replaced: 1, late_refused: 0 },
    { student_id: 44, name: "Tunde Cole", admission_number: "SM/004", class_name: "JSS 1A", status: "not_started", number: 0, answered: 0, deadline: null, last_seen_at: null, submitted_at: null, extra_minutes: 0, left_page: 0, replaced: 0, late_refused: 0 },
    { student_id: 41, name: "Ada <b>Obi</b>", admission_number: "SM/001", class_name: "JSS 1A", status: "writing", number: 1, answered: 12, deadline: "2026-11-09T08:55:00+00:00", last_seen_at: "2026-11-09T08:19:50+00:00", submitted_at: null, extra_minutes: 10, left_page: 3, replaced: 0, late_refused: 2 },
    { student_id: 43, name: "Bisi Ade", admission_number: "SM/003", class_name: "JSS 1A", status: "submitted", number: 1, answered: 40, deadline: "2026-11-09T08:35:00+00:00", last_seen_at: "2026-11-09T08:15:00+00:00", submitted_at: "2026-11-09T08:15:00+00:00", extra_minutes: 0, left_page: 0, replaced: 0, late_refused: 0 },
  ],
  live: true,
  may_read_log: false,
  refresh_seconds: 15,
  gap_seconds: 60,
};

test("each status in plain words, answered out of the paper, time left and the flags", () => {
  const html = states.liveView(VIEW, { now: Date.parse(NOW), status: { updatedAt: "08:20:00" } });
  assert.match(html, /First CA &lt;i&gt;test&lt;\/i&gt;: live/);
  assert.match(html, /Ada &lt;b&gt;Obi&lt;\/b&gt;/, "a name is text");
  assert.match(html, /Writing, online now/);
  assert.match(html, /Offline since \d\d:\d\d/);
  assert.match(html, /Not started/);
  assert.match(html, /Submitted at \d\d:\d\d/);
  assert.match(html, /Answered 12 of 40/);
  assert.match(html, /35:00 left/, "08:55 less 08:20");
  assert.match(html, /\(10 extra min\)/);
  assert.match(html, /Left the page 3 times/);
  assert.match(html, /Computer replaced/);
  assert.match(html, /Late answers refused/);
  assert.match(html, /data-summary="offline"><dt>offline<\/dt><dd>1</);
  assert.match(html, /data-summary="not_started"><dt>not started<\/dt><dd>1</);
  assert.match(html, /Refreshes every 15 seconds/);
  assert.match(html, /over a minute/);
  assert.doesNotMatch(html, /full sitting log/, "an invigilator gets no link to the log");
  assert.doesNotMatch(html, /Answered 0 of/, "nothing to count before they start");
  assert.doesNotMatch(html, /correct|chosen|score|option/i);
  assert.doesNotMatch(html, /[\u2013\u2014]/, "no dashes");
  // Offline first, as the school sorted them: the page keeps the order it was sent.
  assert.ok(html.indexOf("Emeka") < html.indexOf("Tunde") && html.indexOf("Tunde") < html.indexOf("Ada"));
});

test("time left reads plainly, and nothing is left once it is up", () => {
  assert.equal(states.timeLeft(65_000), "1:05 left");
  assert.equal(states.timeLeft(3_725_000), "1:02:05 left");
  assert.equal(states.timeLeft(0), "Time is up");
  assert.equal(states.timeLeft(-5), "Time is up");
  assert.equal(states.statusWords({ status: "clock", submitted_at: "2026-11-09T08:50:00+00:00" }).startsWith("Closed by the clock at "), true);
  assert.equal(states.statusWords({ status: "ended", submitted_at: "2026-11-09T08:50:00+00:00" }).startsWith("Ended by staff at "), true);
  assert.equal(states.statusWords({ status: "offline", last_seen_at: null }), "Offline");
});

test("the classes are links, and the one shown is marked", () => {
  const one = states.liveView({ ...VIEW, class_id: 3 }, { now: Date.parse(NOW) });
  assert.match(one, /<a href="#9">All classes<\/a>/);
  assert.match(one, /<a href="#9\/3" aria-current="page">JSS\u00a01A<\/a>/);
  assert.match(one, /: live, JSS\u00a01A/);
  assert.deepEqual(routeOf("#9/3"), ["9", "3"]);
});

// -- the refresh ---------------------------------------------------------------------------

function fakeTimers() {
  const pending = new Map();
  let next = 1;
  return {
    pending,
    setTimeout(fn, ms) {
      const id = next++;
      pending.set(id, { fn, ms });
      return id;
    },
    clearTimeout(id) {
      pending.delete(id);
    },
    setInterval() {
      return 0;
    },
    clearInterval() {},
    /** Run the one timer waiting, as if its time had come. */
    async fire() {
      const [[id, { fn }]] = [...pending.entries()];
      pending.delete(id);
      await fn();
    },
  };
}

function fakeDocument() {
  const listeners = [];
  return {
    visibilityState: "visible",
    addEventListener(type, fn) {
      if (type === "visibilitychange") listeners.push(fn);
    },
    async become(state) {
      this.visibilityState = state;
      for (const fn of listeners) await fn();
    },
  };
}

function school(answers) {
  const asked = [];
  const fetchImpl = async (url) => {
    asked.push(url);
    const { status, body } = answers.length > 1 ? answers.shift() : answers[0];
    return { status, json: async () => body, text: async () => JSON.stringify(body), headers: { get: () => "application/json" } };
  };
  return { asked, fetchImpl };
}

test("it asks again every 15 seconds, pauses while hidden and asks at once when shown", async () => {
  const timers = fakeTimers();
  const doc = fakeDocument();
  const { asked, fetchImpl } = school([{ status: 200, body: VIEW }]);
  const root = fakeRoot();
  const page = await mount(root, { fetchImpl, location: { hash: "#9" }, doc, timers, clock: () => Date.parse(NOW) });

  assert.deepEqual(asked, ["/api/cbt/tests/9/live/"]);
  assert.equal([...timers.pending.values()][0].ms, 15_000);
  await timers.fire();
  assert.equal(asked.length, 2);

  await doc.become("hidden");
  assert.equal(timers.pending.size, 0, "nothing asked while hidden");
  assert.match(root.innerHTML, /Paused while this tab is hidden/);
  await doc.become("visible");
  assert.equal(asked.length, 3, "asked as soon as it is shown");
  assert.equal(timers.pending.size, 1);
  page.stop();
});

test("it stops once nobody is writing and nobody else can start", async () => {
  const timers = fakeTimers();
  const { asked, fetchImpl } = school([{ status: 200, body: VIEW }, { status: 200, body: { ...VIEW, live: false } }]);
  const root = fakeRoot();
  await mount(root, { fetchImpl, location: { hash: "#9/3" }, doc: fakeDocument(), timers, clock: () => Date.parse(NOW) });
  assert.deepEqual(asked, ["/api/cbt/tests/9/live/?class_id=3"]);
  await timers.fire();
  assert.equal(timers.pending.size, 0, "no further asking");
  assert.match(root.innerHTML, /No longer refreshing/);
});

test("a 429 waits exactly as long as the school says, keeping what it last showed", async () => {
  const timers = fakeTimers();
  const { fetchImpl } = school([{ status: 200, body: VIEW }, { status: 429, body: { detail: "wait", retry_after: 40 } }, { status: 200, body: VIEW }]);
  const root = fakeRoot();
  await mount(root, { fetchImpl, location: { hash: "#9" }, doc: fakeDocument(), timers, clock: () => Date.parse(NOW) });
  await timers.fire();
  assert.equal([...timers.pending.values()][0].ms, 40_000);
  assert.match(root.innerHTML, /Trying again in 40 seconds/);
  assert.match(root.innerHTML, /Emeka Nwosu/, "the last view stays");
  await timers.fire();
  assert.match(root.innerHTML, /Refreshes every 15 seconds/);
});

test("the time left is the school's, whatever this computer's clock says", async () => {
  const timers = fakeTimers();
  const { fetchImpl } = school([{ status: 200, body: VIEW }]);
  const root = fakeRoot();
  // This computer's clock is an hour fast.
  await mount(root, { fetchImpl, location: { hash: "#9" }, doc: fakeDocument(), timers, clock: () => Date.parse(NOW) + 3_600_000 });
  assert.match(root.innerHTML, /35:00 left/);
});

test("a test nobody gave you, and no test at all, say so in words", async () => {
  const none = fakeRoot();
  await mount(none, { ...school([{ status: 404, body: { detail: "No test is given to you to invigilate." } }]), location: { hash: "" }, doc: fakeDocument(), timers: fakeTimers() });
  assert.match(none.innerHTML, /No test to invigilate/);
  const other = fakeRoot();
  await mount(other, { ...school([{ status: 404, body: { detail: "There is no such test of yours here." } }]), location: { hash: "#7" }, doc: fakeDocument(), timers: fakeTimers() });
  assert.match(other.innerHTML, /There is no such test of yours here/);
  const mine = fakeRoot();
  await mount(mine, { ...school([{ status: 200, body: { tests: [{ test_id: 9, title: "First CA", opens_at: VIEW.opens_at, closes_at: VIEW.closes_at }] } }]), location: { hash: "" }, doc: fakeDocument(), timers: fakeTimers() });
  assert.match(mine.innerHTML, /<a href="#9"><strong>First CA<\/strong><\/a>/);
});
