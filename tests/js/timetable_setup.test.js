/** The timetable's setup: the bell saved whole, and a drop asked about before it happens. */

import { test } from "node:test";
import assert from "node:assert/strict";

import { later, mount } from "../../static/timetable-setup/app.js";
import { numbered } from "../../static/timetable-setup/states.js";
import { fakeRoot } from "./fake_dom.js";
import { DAYS, EDITOR, INDEX, server } from "./timetable_fixtures.js";

const slot = (kind, starts_at, ends_at, label = "") => ({ kind, starts_at, ends_at, label, number: null });
const MONDAY = numbered([slot("period", "08:00", "08:40"), slot("short_break", "08:40", "09:00", "Short break"), slot("period", "09:00", "09:40")]);
const BELL = { is_set: true, days: DAYS.map((d) => ({ ...d, slots: d.weekday === 1 ? MONDAY : [] })) };
const TARGETS = { rows: [{ subject_id: 21, subject: "Mathematics", target: 5, placed: 1, teachers: [] }] };

async function open(routes = {}) {
  const root = fakeRoot({ onSchool: "yes" });
  const site = server({ "GET /api/timetable/": EDITOR, "GET /api/timetable/bell/": BELL, "GET /api/timetable/targets/": TARGETS, ...routes });
  await mount(root, { fetchImpl: site.fetchImpl });
  return { root, ...site };
}

test("somebody who only reads is not shown it", async () => {
  const { root } = await open({ "GET /api/timetable/": INDEX });
  assert.match(root.innerHTML, /data-state="not-yours"/);
});

test("periods are numbered by the clock and breaks are not", () => {
  assert.deepEqual(numbered([slot("period", "09:00", "09:40"), slot("lunch", "08:40", "09:00"), slot("period", "08:00", "08:40")]).map((s) => s.number), [1, null, 2]);
});

test("a period added starts where the day ends", async () => {
  assert.equal(later("10:20", 40), "11:00");
  assert.equal(later("23:50", 40), "23:59");
  const { root } = await open();
  await root.click({ "data-action": "add-slot", "data-kind": "period" });
  assert.match(root.innerHTML, /Period 3/);
  assert.match(root.innerHTML, /value="10:20"/);
});

test("Monday is copied to all days, and nothing is sent until it is saved", async () => {
  const { root, sent } = await open({ "PUT /api/timetable/bell/": { dropped: 0 } });
  await root.click({ "data-action": "copy-monday" });
  assert.equal(sent("PUT").length, 0);
  await root.click({ "data-action": "save-bell" });
  const { days, confirmed } = sent("PUT")[0].body;
  assert.deepEqual(days.map((d) => d.slots.length), [3, 3, 3, 3, 3]);
  assert.deepEqual(confirmed, []);
  assert.match(root.innerHTML, /Bell schedule saved/);
});

test("lessons that would be dropped are listed, and only a yes drops them", async () => {
  const drop = { detail: "This schedule has no place for 1 lesson already in the draft.", dropped: [{ lesson_id: 91, says: "JSS 1A Mathematics, Monday period 2" }] };
  const { root, sent } = await open({ "PUT /api/timetable/bell/": (call) => (call.body.confirmed.length ? { dropped: 1 } : [409, drop]) });
  await root.click({ "data-action": "remove-slot", "data-slot": "2" });
  await root.click({ "data-action": "save-bell" });
  assert.match(root.innerHTML, /JSS 1A Mathematics, Monday period 2/);
  await root.click({ "data-action": "keep-bell" });
  assert.doesNotMatch(root.innerHTML, /data-dropped/);
  assert.equal(sent("PUT").length, 1);
  await root.click({ "data-action": "save-bell" });
  await root.click({ "data-action": "drop-and-save" });
  assert.deepEqual(sent("PUT")[2].body.confirmed, [91]);
  assert.match(root.innerHTML, /1 lesson dropped from the draft/);
});

test("a time that does not fit is the server's sentence, and the day stays as typed", async () => {
  const { root } = await open({ "PUT /api/timetable/bell/": [422, { detail: "Monday: period 2 starts before period 1 ends." }] });
  await root.change({ "data-slot": "2", "data-part": "ends_at" }, "09:55");
  await root.click({ "data-action": "save-bell" });
  assert.match(root.innerHTML, /period 2 starts before period 1 ends/);
  assert.match(root.innerHTML, /value="09:55"/);
});

test("periods a week are saved for this class and the ones ticked", async () => {
  const { root, sent } = await open({ "PUT /api/timetable/targets/": {} });
  const boxes = {
    "[name=target]": [{ dataset: { subject: "21" }, value: "4" }], "[name=also]": [{ value: "4", checked: true }],
  };
  await root.submit({}, { targetsForm: "" }, { querySelectorAll: (s) => boxes[s] });
  assert.deepEqual(sent("PUT").at(-1).body, { term_id: 7, class_group_ids: [3, 4], targets: [{ subject_id: 21, periods: 4 }] });
  assert.match(root.innerHTML, /saved for 2 classes/);
});

test("a room is added and set aside, and the daily maximum saved", async () => {
  const { root, sent } = await open({ "POST /api/timetable/rooms/": { id: 6 }, "PUT /api/timetable/rooms/5/": {}, "PUT /api/timetable/settings/": {} });
  await root.submit({ room: "ICT Room" }, { roomForm: "" });
  assert.deepEqual(sent("POST")[0].body, { name: "ICT Room" });
  await root.click({ "data-action": "toggle-room", "data-room": "5" });
  assert.deepEqual(sent("PUT")[0].body, { name: "Laboratory", is_active: false });
  await root.submit({ maximum: "5" }, { maximumForm: "" });
  assert.deepEqual(sent("PUT")[1].body, { daily_maximum: 5 });
});
