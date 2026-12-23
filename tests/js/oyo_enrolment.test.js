/**
 * The Oyo State calendar on the setup page, the birth certificate name and the
 * photo check on a child's record, and the "Enrolment details" check beside the
 * national CA readiness check.
 */

import { test } from "node:test";
import assert from "node:assert/strict";

import { mount as mountSetup } from "../../static/setup/app.js";
import * as setup from "../../static/setup/states.js";
import { mount as mountRoll } from "../../static/roll/app.js";
import * as roll from "../../static/roll/states.js";
import { mount as mountNational } from "../../static/national-ca/app.js";
import { enrolmentExportUrl } from "../../static/national-ca/api.js";
import * as national from "../../static/national-ca/states.js";
import { forgetToken } from "../../static/web/http.js";
import { fakeRoot } from "./fake_dom.js";

function serve(routes, seen = []) {
  return async (url, options = {}) => {
    seen.push({ url, options });
    if (url === "/api/csrf/") return { status: 200, json: async () => ({ csrf_token: "t" }) };
    for (const [match, answer] of routes) {
      if (url.includes(match)) {
        const value = typeof answer === "function" ? answer(options, url) : answer;
        return { status: value.status, json: async () => value.body };
      }
    }
    throw new Error(`no stub for ${url}`);
  };
}

const writes = (seen) => seen.filter(({ options }) => options.method && options.method !== "GET");

const PREVIEW = {
  session: "2026/2027",
  terms: [
    { name: "second", label: "Second term", fills: ["Open Day: 17 February 2027"], kept: [], days: 63 },
    { name: "third", label: "Third term", fills: [], kept: ["Days opened is kept: 68."], days: null },
  ],
};

test("only a school offered the calendar sees the button, with the circular line under it", () => {
  assert.doesNotMatch(setup.shape({ calendar: null }), /load-calendar/);
  const html = setup.shape({ calendar: "2026/2027" });

  assert.match(html, />Load Oyo State 2026\/2027 calendar<\/button>/);
  assert.match(html, /Check these dates against the Ministry&#39;s circular\./);
  assert.ok(html.indexOf("load-calendar") < html.indexOf("Ministry&#39;s circular"));
});

test("the preview says what would be filled and leaves every days box unticked", () => {
  const html = setup.shape({ calendar: "2026/2027", preview: PREVIEW });

  assert.match(html, /Nothing is saved until you confirm/);
  assert.match(html, /Open Day: 17 February 2027/);
  assert.match(html, /name="days_second" type="number" min="1" value="63"/);
  assert.match(html, /name="ok_second">/);
  assert.doesNotMatch(html, /name="ok_second" checked/);
  assert.doesNotMatch(html, /days_third/);
  assert.match(html, /Subtract public holidays/);
});

const SHAPE = { terms: [], classes: [], may_set_up: true, calendar: "2026/2027" };

test("loading writes nothing, and confirming sends only the ticked days", async () => {
  forgetToken();
  const seen = [];
  const root = fakeRoot({});
  await mountSetup(root, {
    fetchImpl: serve(
      [
        ["/calendar-preset/", (options) => (options.method === "POST" ? { status: 200, body: { done: ["Second term opened."] } } : { status: 200, body: PREVIEW })],
        ["/academics/setup/", { status: 200, body: SHAPE }],
      ],
      seen,
    ),
  });
  await root.click({ "data-action": "load-calendar" });

  assert.match(root.innerHTML, /data-form="calendar"/);
  assert.equal(writes(seen).length, 0);

  await root.submit(
    { days_second: "61", ok_second: { checked: false } },
    { form: "calendar" },
  );
  assert.deepEqual(JSON.parse(writes(seen)[0].options.body), { days: {} });

  await root.click({ "data-action": "load-calendar" });
  await root.submit({ days_second: "61", ok_second: { checked: true } }, { form: "calendar" });
  assert.deepEqual(JSON.parse(writes(seen)[1].options.body), { days: { second: 61 } });
  assert.match(root.innerHTML, /Second term opened\./);
});

test("not now puts the preview away without writing", async () => {
  forgetToken();
  const seen = [];
  const root = fakeRoot({});
  await mountSetup(root, {
    fetchImpl: serve([["/calendar-preset/", { status: 200, body: PREVIEW }], ["/academics/setup/", { status: 200, body: SHAPE }]], seen),
  });
  await root.click({ "data-action": "load-calendar" });
  await root.click({ "data-action": "keep-calendar" });

  assert.doesNotMatch(root.innerHTML, /data-form="calendar"/);
  assert.equal(writes(seen).length, 0);
});

const DETAILS = {
  student_membership_id: 1,
  student: "Ada Obi",
  learner_id: "",
  sex: "",
  date_of_birth: null,
  name_as_on_birth_certificate: "Adaeze <Obi>",
  has_photo: true,
  photo_version: "1",
  photo_flags: ["This photo is too small (200 x 200 pixels). It needs at least 300 x 300."],
  may_edit: true,
};

test("the student form has the certificate name beside the usual one, and the photo guide", () => {
  const html = roll.detailsPanel({ body: DETAILS });

  assert.match(html, /name="name_as_on_birth_certificate" value="Adaeze &lt;Obi&gt;"/);
  assert.match(html, /Type it exactly as written\. Usual name: Ada Obi\./);
  assert.match(html, /Plain light background, face centred, no cap\./);
  assert.match(html, /too small \(200 x 200 pixels\)/);
});

test("a photo still being prepared is not judged yet, and a reader sees the flags", () => {
  assert.doesNotMatch(roll.detailsPanel({ body: { ...DETAILS, photo_processing: true } }), /too small/);
  const reading = roll.detailsPanel({ body: { ...DETAILS, may_edit: false } });
  assert.match(reading, /<dt>Name as on birth certificate<\/dt><dd>Adaeze &lt;Obi&gt;<\/dd>/);
  assert.match(reading, /too small/);
});

test("a photo over the upload limit is flagged without being sent", async () => {
  forgetToken();
  const seen = [];
  const root = fakeRoot({});
  await mountRoll(root, {
    search: "?child=1",
    fetchImpl: serve(
      [
        ["/1/details/", { status: 200, body: DETAILS }],
        ["/1/national/", { status: 403, body: {} }],
        ["/1/prior-ca/", { status: 403, body: {} }],
        ["/api/enrolment/roll/", { status: 200, body: { term: "", children: [], classes: [], may_admit: true, may_place: true } }],
      ],
      seen,
    ),
  });
  await root.submit({ photo: { files: [{ size: 15 * 1024 * 1024 + 1 }] } }, { form: "photo" });

  assert.match(root.innerHTML, /over 15 MB/);
  assert.equal(writes(seen).length, 0);
});

const ENROLMENT = {
  term: "2026/2027 First term",
  classes: [
    { class_group_id: 11, name: "JSS 1A", size: 4, students: [{ student_membership_id: 7, name: "<b>Ada</b>", reference: "", missing: ["photo", "NIN"] }] },
    { class_group_id: 12, name: "JSS 1B", size: 2, students: [] },
  ],
};

test("the check lists each student with what is missing, a link and the CSV", () => {
  const html = national.enrolmentCard({ ...ENROLMENT, exportUrl: enrolmentExportUrl({ termId: 3, classGroupId: "" }) });

  assert.match(html, /href="\/roll\/\?child=7">&lt;b&gt;Ada&lt;\/b&gt;<\/a>: photo, NIN/);
  assert.match(html, /href="\/api\/academics\/enrolment-details\/export\/\?term_id=3" download/);
  assert.match(html, /1 of 4 students incomplete/);
  assert.doesNotMatch(html, /JSS(?: |&nbsp;|\u00a0)1B/);
});

const DOOR = {
  terms: [{ term_id: 3, session: "2026/2027", name: "first", label: "First term", is_current: true }],
  classes: [],
};
const CHECK = { term: "2026/2027 First term", problems: [], classes: [] };

test("the office sees it under the readiness check, and anybody else does not", async () => {
  for (const [status, shown] of [[200, true], [403, false]]) {
    forgetToken();
    const root = fakeRoot({});
    await mountNational(root, {
      fetchImpl: serve([
        ["/enrolment-details/", { status, body: status === 200 ? ENROLMENT : { detail: "no" } }],
        ["/national-ca/check/", { status: 200, body: CHECK }],
        ["/national-ca/", { status: 200, body: DOOR }],
      ]),
    });

    assert.equal(root.innerHTML.includes("Enrolment details"), shown);
    if (shown) assert.ok(root.innerHTML.indexOf("Readiness check") < root.innerHTML.indexOf("Enrolment details"));
  }
});
