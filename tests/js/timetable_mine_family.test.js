/** A teacher's own timetable, and a parent's children's: read only, and published only. */

import { test } from "node:test";
import assert from "node:assert/strict";

import { mount as mountFamily } from "../../static/timetable-family/app.js";
import { mount as mountMine } from "../../static/timetable-mine/app.js";
import { fakeRoot } from "./fake_dom.js";
import { DAYS, INDEX, lesson, server, week } from "./timetable_fixtures.js";

const MINE = {
  teacher: "Mr Ade", term: "2026/2027 First term", published: INDEX.published, today: DAYS[0], week: week(),
  lessons_today: [{ label: "Period 1", time: "08:00 to 08:40", lessons: [lesson({ room: "Laboratory" })] }],
};

async function open(mount, routes) {
  const root = fakeRoot({ onSchool: "yes", portal: "p.test" });
  const site = server(routes);
  await mount(root, { fetchImpl: site.fetchImpl });
  return { root, ...site };
}

test("today comes first, then the week", async () => {
  const { root, calls } = await open(mountMine, { "GET /api/timetable/mine/": MINE });
  const html = root.innerHTML;
  assert.match(html, /Today, Monday/);
  assert.match(html, /JSS 1A<\/strong> Mathematics, Laboratory/);
  assert.ok(html.indexOf("data-today") < html.indexOf("My week"));
  assert.doesNotMatch(html, /data-action="(add|edit)"/);
  assert.equal(calls.length, 1);
});

test("the weekend, a free day and an unpublished term each say so", async () => {
  const said = async (more) => (await open(mountMine, { "GET /api/timetable/mine/": { ...MINE, ...more } })).root.innerHTML;
  assert.match(await said({ today: null, lessons_today: [] }), /It is the weekend/);
  assert.match(await said({ lessons_today: [] }), /no lessons today, Monday/);
  assert.match(await said({ week: null, published: null }), /has not published this term/);
});

test("somebody who is not a teacher is told whose page it is", async () => {
  assert.match((await open(mountMine, {})).root.innerHTML, /for the school&#39;s teachers|for the school's teachers/);
});

test("a parent sees each child's class and nothing to press but the days", async () => {
  const children = [
    { name: "Ada Obi", class_group: "JSS 1A", week: week() }, { name: "Uche Obi", class_group: "SS 1A", week: null }, { name: "Bola Obi", class_group: "", week: null },
  ];
  const { root } = await open(mountFamily, { "GET /api/timetable/family/": { children } });
  assert.match(root.innerHTML, /Ada Obi/);
  assert.match(root.innerHTML, /has not published this class/);
  assert.match(root.innerHTML, /Not placed in a class/);
  assert.deepEqual([...new Set([...root.innerHTML.matchAll(/data-action="([^"]+)"/g)].map((m) => m[1]))], ["day"]);
  await root.click({ "data-action": "day", "data-weekday": "3" });
  assert.match(root.innerHTML, /data-day="3"/);
});

test("a parent signed out goes to the parents' door", async () => {
  const { root } = await open(mountFamily, { "GET /api/timetable/family/": [401, {}] });
  assert.match(root.innerHTML, /\/\/p\.test\/sign-in\//);
});
