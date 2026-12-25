/**
 * The timetable page: `timetable/api.py`'s index and week drawn, and the draft edited.
 *
 * **The grid draws what the week holds and nothing it does not**, a refused save is a
 * sentence in the cell it was meant for with the form as it was typed, and after every
 * write the week is fetched again.
 */

import { test } from "node:test";
import assert from "node:assert/strict";

import { mount } from "../../static/timetable/app.js";
import { REFUSAL, refusalFor, url } from "../../static/timetable/api.js";
import * as editor from "../../static/timetable/editor.js";
import { firstDay, grid, stepOf } from "../../static/timetable/grid.js";
import * as states from "../../static/timetable/states.js";
import { fakeRoot } from "./fake_dom.js";
import { EDITOR, INDEX, lesson, server, week } from "./timetable_fixtures.js";

const ROOT = { portal: "app.example.test", onSchool: "yes" };
const TARGETS = { rows: [{ subject_id: 21, subject: "Mathematics", target: 5, placed: 1, teachers: ["Mr Ade"] }] };
const base = (index = INDEX, shown = week()) => ({
  "GET /api/timetable/?": index, "GET /api/timetable/": index, "GET /api/timetable/week/": shown, "GET /api/timetable/targets/": TARGETS,
});

async function open(routes, search = "") {
  const root = fakeRoot(ROOT);
  const site = server(routes);
  await mount(root, { fetchImpl: site.fetchImpl, search });
  return { root, ...site };
}

const form = (values = {}) => ({
  weekday: "1", first_period: "2", subject_id: "21", teacher_membership_id: "31", room_id: "",
  double: { checked: false }, split: { checked: false },
  class_group_ids: [{ value: "3", checked: true }, { value: "4", checked: false }], ...values,
});
const LESSON_FORM = { lessonForm: "" };

// -- the addresses and the refusals ----------------------------------------------

test("a query leaves out what was not chosen", () => {
  assert.equal(url("week/", { term_id: 7, by: "room", key: "ICT Room", draft: false, version: null }), "/api/timetable/week/?term_id=7&by=room&key=ICT%20Room");
  assert.equal(url("bell/"), "/api/timetable/bell/");
});

test("a 404 is one refusal and a 401 is two", () => {
  assert.equal(refusalFor(404, {}), REFUSAL.NOT_YOURS);
  assert.equal(refusalFor(401, { code: "session_expired" }), REFUSAL.EXPIRED);
  assert.equal(refusalFor(401, {}), REFUSAL.SIGNED_OUT);
  assert.equal(refusalFor(500, {}), REFUSAL.BROKEN);
});

test("each refusal is a page, and a parent is sent to the parents' door", () => {
  for (const refusal of Object.values(REFUSAL)) assert.match(states.refused(refusal, { portal: "p.test", who: "Staff." }), /<h1>/, refusal);
  assert.match(states.refused(REFUSAL.SIGNED_OUT, { portal: "p.test" }), /\/\/p\.test\/staff-sign-in\//);
  assert.match(states.refused(REFUSAL.SIGNED_OUT, { portal: "p.test", family: true }), /\/\/p\.test\/sign-in\//);
});

test("off a school's host nothing is fetched", async () => {
  const root = fakeRoot({ onSchool: "" });
  await mount(root, { fetchImpl: () => assert.fail("asked") });
  assert.match(root.innerHTML, /data-state="wrong-host"/);
});

// -- the grid --------------------------------------------------------------------

test("a break is one row across, and a free period says so to a reader", () => {
  const html = grid(week(), { day: 1 });
  assert.match(html, /<td class="across" colspan="5">Short break<\/td>/);
  assert.match(html, /Mathematics/);
  assert.match(html, /Free/);
  assert.doesNotMatch(html, /data-action="add"/);
});

test("the grid opens on today, and on Monday at the weekend", () => {
  assert.equal(firstDay(week(), new Date(2027, 0, 6)), 3);
  assert.equal(firstDay(week(), new Date(2027, 0, 9)), 1);
  assert.match(grid(week(), { day: 4 }), /class="week" data-day="4"/);
  assert.match(grid(week(), { day: 4 }), /data-weekday="4" aria-pressed="true" aria-label="Thursday"/);
});

test("a class's cell names the teacher, a teacher's the class, a room's both", () => {
  const both = week({ 1: [lesson({ classes: ["SS 2A", "SS 2B"], room: "Laboratory", double: true })] });
  const cls = grid(both, { by: "class", day: 1 });
  assert.match(cls, /Mr Ade/);
  assert.match(cls, /With SS\u00a02A, SS\u00a02B/);
  assert.match(cls, /Laboratory/);
  assert.match(cls, /Double/);
  const teacher = grid(both, { by: "teacher", day: 1 });
  assert.match(teacher, /SS\u00a02A, SS\u00a02B/);
  assert.doesNotMatch(teacher, /Mr Ade/);
  const room = grid(both, { by: "room", day: 1 });
  assert.match(room, /SS\u00a02A, SS\u00a02B/);
  assert.match(room, /Mr Ade/);
});

test("what a school typed is text and never markup", () => {
  const html = grid(week({ 1: [lesson({ subject: "<b>x</b>", teacher: '"><i>' })] }), { day: 1 });
  assert.doesNotMatch(html, /<b>x|<i>/);
});

test("a swipe across changes the day, and a scroll or a tap does not", () => {
  assert.equal(stepOf(-80, 10), 1);
  assert.equal(stepOf(80, 10), -1);
  assert.equal(stepOf(-20, 0), 0);
  assert.equal(stepOf(-80, 90), 0);
});

// -- reading ---------------------------------------------------------------------

test("a teacher reads the published week and is offered no way to change it", async () => {
  const { root, calls } = await open(base());
  assert.match(root.innerHTML, /data-state="week"/);
  assert.doesNotMatch(root.innerHTML, /data-action="(add|edit|fill|publish)"/);
  const asked = calls.find((c) => c.address.includes("/week/")).address;
  assert.equal(asked, "/api/timetable/week/?term_id=7&by=class&key=3");
  assert.ok(!calls.some((c) => c.address.includes("/targets/")));
});

test("nothing published is said, and the week is not asked for", async () => {
  const { root, calls } = await open(base({ ...INDEX, published: null }));
  assert.match(root.innerHTML, /No timetable has been published for this term yet/);
  assert.ok(!calls.some((c) => c.address.includes("/week/")));
});

test("no term, and a refusal, are states of their own", async () => {
  assert.match((await open({ "GET /api/timetable/": { ...INDEX, term_id: null } })).root.innerHTML, /data-state="no-term"/);
  assert.match((await open({})).root.innerHTML, /data-state="not-yours"/);
});

test("the address opens a week, and the menus move between them", async () => {
  const { root, calls } = await open(base(), "?term=8&by=teacher&key=31");
  assert.ok(calls[0].address.endsWith("?term_id=8"));
  assert.ok(calls.some((c) => c.address.includes("by=teacher&key=31")));
  await root.change({ "data-by": "" }, "room");
  assert.ok(calls.at(-1).address.includes("by=room&key=Laboratory"));
  await root.change({ "data-term": "" }, "8");
  assert.ok(calls.some((c) => c.address === "/api/timetable/?term_id=8"));
});

test("every sheet can be printed, and a room has none of its own", async () => {
  const { root } = await open(base());
  assert.match(root.innerHTML, /print\/\?term_id=7&amp;by=class&amp;key=3"/);
  assert.match(root.innerHTML, /print\/\?term_id=7&amp;by=teacher"/);
  await root.change({ "data-by": "" }, "room");
  assert.doesNotMatch(root.innerHTML, />This room</);
});

test("a day tapped is the day shown", async () => {
  const { root } = await open(base());
  await root.click({ "data-action": "day", "data-weekday": "5" });
  assert.match(root.innerHTML, /data-day="5"/);
});

// -- the draft -------------------------------------------------------------------

test("an editor sees the draft, what is placed against target, and what is live", async () => {
  const { root, calls } = await open(base(EDITOR));
  assert.ok(calls.some((c) => c.address.includes("draft=true")));
  assert.match(root.innerHTML, /Version 2 was published on .* by Mrs Bello\. The draft has changes since then/);
  assert.match(root.innerHTML, /1 of 5/);
  assert.match(root.innerHTML, /4 to place/);
  assert.match(root.innerHTML, /data-action="publish"/);
  await root.click({ "data-action": "source", "data-draft": "" });
  assert.ok(!calls.at(-1).address.includes("draft"));
  assert.doesNotMatch(root.innerHTML, /data-action="add"/);
});

test("a staff-only version says that parents see nothing yet", async () => {
  const { root } = await open(base({ ...EDITOR, published: { ...EDITOR.published, staff_only: true, by: "" } }));
  assert.match(root.innerHTML, /Parents see nothing until you publish/);
});

test("without a bell the editor is sent to set one", async () => {
  const { root } = await open(base({ ...EDITOR, has_bell: false, published: null }));
  assert.match(root.innerHTML, /href="\/timetable\/setup\/\?term=7"/);
  assert.match(root.innerHTML, /data-empty="no-bell"/);
});

test("a lesson is added in the period tapped, and the week is read again", async () => {
  const { root, calls, sent } = await open({ ...base(EDITOR), "POST /api/timetable/lessons/": { id: 1 } });
  await root.click({ "data-action": "add", "data-weekday": "1", "data-period": "2" });
  assert.match(root.innerHTML, /data-lesson-form/);
  assert.match(root.innerHTML, /<option value="2" selected>Period 2/);
  const before = calls.length;
  await root.submit(form(), LESSON_FORM);
  assert.deepEqual(sent("POST")[0].body, {
    term_id: 7, weekday: 1, first_period: 2, double: false, split: false, subject_id: 21, teacher_membership_id: 31, room_id: null, class_group_ids: [3],
  });
  assert.ok(calls.slice(before + 1).some((c) => c.address.includes("/week/")), "the week was not read again");
  assert.match(root.innerHTML, /Saved to the draft/);
  assert.doesNotMatch(root.innerHTML, /data-lesson-form/);
});

test("a clash is said in the cell, and the form keeps what was typed", async () => {
  const says = "Mr Ade is already teaching JSS 1B Mathematics in period 2 on Tuesday.";
  const { root } = await open({ ...base(EDITOR), "POST /api/timetable/lessons/": [409, { detail: says }] });
  await root.click({ "data-action": "add", "data-weekday": "1", "data-period": "2" });
  await root.submit(form({ weekday: "2", double: { checked: true } }), LESSON_FORM);
  assert.match(root.innerHTML, new RegExp(`<td class="day d2 is-open">.*?<p class="problem" role="alert">${says}`, "s"));
  assert.match(root.innerHTML, /name="double" checked/);
  assert.match(root.innerHTML, /data-day="2"/, "the phone shows the day the clash is on");
});

test("a form with something missing is said here and never sent", async () => {
  const { root, sent } = await open(base(EDITOR));
  await root.click({ "data-action": "add", "data-weekday": "1", "data-period": "2" });
  await root.submit(form({ subject_id: "" }), LESSON_FORM);
  assert.match(root.innerHTML, /Choose a subject\./);
  await root.submit(form({ class_group_ids: [{ value: "3", checked: false }] }), LESSON_FORM);
  assert.match(root.innerHTML, /Choose at least one class\./);
  assert.equal(sent("POST").length, 0);
});

test("Save tapped twice is one request", async () => {
  const { root, sent } = await open({ ...base(EDITOR), "POST /api/timetable/lessons/": { id: 1 } });
  await root.click({ "data-action": "add", "data-weekday": "1", "data-period": "2" });
  await Promise.all([root.submit(form(), LESSON_FORM), root.submit(form(), LESSON_FORM)]);
  assert.equal(sent("POST").length, 1);
});

test("a lesson is changed, removed, and divided with another", async () => {
  const { root, sent } = await open({
    ...base(EDITOR), "PUT /api/timetable/lessons/91/": { id: 91 }, "DELETE /api/timetable/lessons/91/": {},
  });
  await root.click({ "data-action": "edit", "data-lesson": "91" });
  assert.match(root.innerHTML, /Change this lesson/);
  await root.submit(form({ room_id: "5" }), LESSON_FORM);
  assert.equal(sent("PUT")[0].body.room_id, 5);
  await root.click({ "data-action": "edit", "data-lesson": "91" });
  await root.click({ "data-action": "beside" });
  assert.match(root.innerHTML, /Add a lesson/);
  assert.match(root.innerHTML, /name="split" checked/);
  await root.click({ "data-action": "edit", "data-lesson": "91" });
  await root.click({ "data-action": "remove" });
  assert.equal(sent("DELETE")[0].address, "/api/timetable/lessons/91/?term_id=7");
});

test("choosing a subject fills in who teaches it, and never over a choice", async () => {
  const { root } = await open(base(EDITOR, week({}, { assigned: [{ subject_id: 22, teacher_ids: [32] }] })));
  await root.click({ "data-action": "add", "data-weekday": "1", "data-period": "2" });
  const teacher = { value: "" };
  await root.change({ "data-subject": "" }, "22", { form: { teacher_membership_id: teacher } });
  assert.equal(teacher.value, "32");
  teacher.value = "31";
  await root.change({ "data-subject": "" }, "22", { form: { teacher_membership_id: teacher } });
  assert.equal(teacher.value, "31");
});

// -- fill, publish and versions ----------------------------------------------------

const PREVIEW = {
  revision: 12, warnings: [], missed: [{ periods: 2, says: "Chemistry SS 2B: Mr Ade has no free period left on Tuesday or Thursday." }],
  lessons: [{ weekday: 2, first_period: 1, class_group_id: 3, subject_id: 21, teacher_membership_id: 31, says: "JSS 1A Mathematics, Tuesday period 1" }],
};

test("the fill is shown first, and saving sends back what was shown", async () => {
  const { root, sent } = await open({
    ...base({ ...EDITOR, last_fill: { placed: 1 } }), "POST /api/timetable/terms/7/fill/preview/": PREVIEW,
    "POST /api/timetable/terms/7/fill/confirm/": { count: 1 }, "POST /api/timetable/terms/7/fill/undo/": { count: 1 },
  });
  await root.click({ "data-action": "fill" });
  assert.match(root.innerHTML, /Nothing has been saved yet/);
  assert.match(root.innerHTML, /no free period left on Tuesday or Thursday/);
  assert.match(root.innerHTML, /Could not place 2 periods/);
  assert.equal(sent("POST").length, 1);
  await root.click({ "data-action": "fill-now" });
  const { says, ...placed } = PREVIEW.lessons[0];
  assert.deepEqual(sent("POST")[1].body, { revision: 12, lessons: [placed] });
  await root.click({ "data-action": "undo-fill" });
  assert.match(root.innerHTML, /Undone: 1 lesson taken out of the draft/);
});

test("a preview closed places nothing", async () => {
  const { root, sent } = await open({ ...base(EDITOR), "POST /api/timetable/terms/7/fill/preview/": PREVIEW });
  await root.click({ "data-action": "fill" });
  await root.click({ "data-action": "close-panel" });
  assert.doesNotMatch(root.innerHTML, /data-panel="fill"/);
  assert.equal(sent("POST").length, 1);
});

test("publishing is asked twice, and a draft that moved is said", async () => {
  const routes = { ...base(EDITOR), "POST /api/timetable/terms/7/publish/": { number: 3 } };
  const { root, sent } = await open(routes);
  await root.click({ "data-action": "publish" });
  assert.match(root.innerHTML, /parents will see their own child/);
  assert.equal(sent("POST").length, 0);
  await root.click({ "data-action": "publish-now" });
  assert.deepEqual(sent("POST")[0].body, { revision: 12 });
  assert.match(root.innerHTML, /Published as version 3/);
  routes["POST /api/timetable/terms/7/publish/"] = [409, { detail: "Somebody changed the draft." }];
  await root.click({ "data-action": "publish" });
  await root.click({ "data-action": "publish-now" });
  assert.match(root.innerHTML, /role="alert">Somebody changed the draft/);
});

test("an earlier version opens to read", async () => {
  const { root, calls } = await open({
    ...base(EDITOR), "GET /api/timetable/versions/": [{ number: 1, at: "2027-01-02T09:00:00Z", by: "Mrs Bello", lessons: 38, staff_only: false }],
  });
  await root.click({ "data-action": "versions" });
  assert.match(root.innerHTML, /Version 1, .*Mrs Bello, 38 lessons/);
  await root.click({ "data-action": "open-version", "data-version": "1" });
  assert.ok(calls.at(-1).address.includes("version=1"));
  assert.match(root.innerHTML, /You are looking at version 1/);
  assert.doesNotMatch(root.innerHTML, /data-action="add"/);
});

test("a copy says what it left behind", async () => {
  const done = { copied: 12, from_term: "2025/2026 Third term", skipped_class: 0, skipped_subject: 0, skipped_teacher: 2, skipped_period: 0 };
  assert.equal(editor.copiedSentence(done), "Copied 12 lessons from 2025/2026 Third term. Left behind: 2 by a teacher who has left.");
  const { root } = await open({ ...base({ ...EDITOR, can_copy_from: "2025/2026 Third term" }), "POST /api/timetable/terms/7/copy/": done });
  await root.click({ "data-action": "copy" });
  assert.match(root.innerHTML, /Copied 12 lessons/);
});
