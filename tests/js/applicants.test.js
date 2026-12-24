/**
 * The applicants page and the application form's one script: docs/admissions.md.
 *
 * The screens are strings, so each is asserted with no browser. What matters most is what
 * a page says before somebody accepts, and that no choice is sent that was not made.
 */

import assert from "node:assert/strict";
import { test } from "node:test";

import { change, listUrl, refusalFor } from "../../static/applicants/api.js";
import { htmlFor, payloadFor } from "../../static/applicants/app.js";
import { actsFor } from "../../static/applicants/panels.js";
import * as states from "../../static/applicants/states.js";
import { fitted, worthShrinking } from "../../static/apply/form-app.js";

const HOSTILE = '<img src=x onerror="alert(1)">';
const APPLICANT = {
  id: 12, reference: "CFC-APP-2027-0042", child: "Amina Bello", class_applied_for: "JSS 1", status: "offered", status_label: "Offered",
  sent_on: "4 Jan 2027", guardian: "Hauwa Bello", phone: "0803 111 2222", fee_received: false, date_of_birth: "2015-03-14", sex: "Female",
  previous_school: "", state_of_origin: "Oyo", lga_of_origin: "Egbeda", relationship: "Mother", email: "", address: "4 Ring Road",
  consented_at: "4 Jan 2027, 10:00", notice_text: "We keep your details.", papers: [], papers_not_kept: [], test_on: null, test_at: "",
  test_venue: "", score: "", out_of: "", offered_class: "JSS 1", resumes_on: "2027-09-14", letter_url: "/api/applicants/12/letter/",
  fee_note: "", fee_setting: "5,000", fee_methods: [{ value: "cash", label: "Cash" }], moves: ["offered", "declined", "withdrawn", "not_admitted"],
  may_accept: true, level: 1, levels: [{ value: "1", label: "JSS 1" }, { value: "2", label: "JSS 2" }], child_word: "student", student_membership_id: null, events: [{ at: "4 Jan 2027, 10:00", by: "Online form", summary: "Applied online for JSS 1.", note: "" }],
};
const CHILD = { student_membership_id: 7, name: "Amina Bello", admission_number: "A/7", class_name: "JSS 1B", on_the_roll: true, why: "Same name and date of birth." };
const ACCEPT = { child: "Amina Bello", offered_class: "JSS 1", section: "Junior secondary", groups: [{ value: "3", label: "JSS 1A" }], terms: [{ value: "5", label: "First term (current)" }], duplicates: [CHILD] };
const LIST = {
  statuses: [{ value: "new", label: "New", count: 2 }, { value: "offered", label: "Offered", count: 1 }], classes: [{ value: "JSS 1", label: "JSS 1", count: 3 }],
  total: 3, page: 1, pages: 1, rows: [APPLICANT], is_open: true, open_sentence: "Open for JSS 1.", may_accept: true, looking_at: "",
};
const NONE = { status: "", className: "", q: "", page: 1 };

test("everything a parent typed is escaped on every screen", () => {
  const theirs = { ...APPLICANT, child: HOSTILE, guardian: HOSTILE, phone: HOSTILE, address: HOSTILE, previous_school: HOSTILE, email: HOSTILE, lga_of_origin: HOSTILE, notice_text: HOSTILE, test_venue: HOSTILE, test_on: "2027-02-06", events: [{ at: "", by: HOSTILE, summary: HOSTILE, note: HOSTILE }], papers_not_kept: [HOSTILE] };
  const accept = { ...ACCEPT, child: HOSTILE, duplicates: [{ ...CHILD, name: HOSTILE, class_name: HOSTILE, admission_number: HOSTILE }] };
  const screens = [
    states.list({ ...LIST, rows: [theirs] }, { ...NONE, q: HOSTILE }),
    states.one(theirs), states.one(theirs, { act: "test" }), states.one(theirs, { act: "accept", accept, problem: HOSTILE }),
    states.one(theirs, { result: { created: true, student: HOSTILE, username: HOSTILE, notes: [HOSTILE] } }),
  ];
  for (const html of screens) assert.doesNotMatch(html, /<img/);
});

test("the counts, the filters and the file are for the same list", () => {
  const html = states.list(LIST, { ...NONE, status: "offered", className: "JSS 1" });
  assert.match(html, /data-status="offered" aria-pressed="true">Offered <b>1<\/b>/);
  assert.match(html, /aria-pressed="false">All <b>3<\/b>/);
  assert.match(html, /href="\/api\/applicants\/csv\/\?status=offered&amp;class_name=JSS\+1" download/);
  assert.equal(listUrl({ ...NONE, page: 2 }), "/api/applicants/?page=2");
  assert.equal(listUrl(NONE), "/api/applicants/");
});

test("only the administrator is offered Accept, and the others are told who does it", () => {
  assert.equal(actsFor(APPLICANT)[0].act, "accept");
  const principal = { ...APPLICANT, may_accept: false };
  assert.ok(!actsFor(principal).some((a) => a.act === "accept"));
  assert.match(states.one(principal), /administrator adds the child to the roll/);
  assert.ok(!actsFor({ ...APPLICANT, status: "scored" }).some((a) => a.act === "accept"));
});

test("a possible duplicate is a choice with nothing chosen for them", () => {
  const html = states.one(APPLICANT, { act: "accept", accept: ACCEPT });
  assert.match(html, /Is this child already on your roll\?/);
  assert.match(html, /JSS 1B, A\/7\. Same name and date of birth\./);
  assert.doesNotMatch(html, /name="who"[^>]*checked/);
  assert.match(html, /counts towards your school&#39;s Classnode bill/);
  assert.doesNotMatch(states.one(APPLICANT, { act: "accept", accept: { ...ACCEPT, duplicates: [] } }), /name="who"/);
});

test("accepting sends the choice that was made, about the children who were shown", () => {
  const typed = { class_group_id: "3", term_id: "5", admission_number: "A/9" };
  const send = (who) => payloadFor("accept", { ...typed, who }, ACCEPT);
  assert.deepEqual([send("new").existing_student_id, send("new").different_from], [null, [7]]);
  assert.deepEqual([send("7").existing_student_id, send("7").different_from], [7, []]);
  assert.deepEqual([send("").existing_student_id, send("").different_from], [null, []]);
  assert.deepEqual([send("new").class_group_id, send("new").term_id], [3, 5]);
});

test("the fee says it is only a note, and the test says whether an email goes", () => {
  assert.match(states.one(APPLICANT, { act: "fee" }), /not a payment in your fee books/);
  assert.match(states.one(APPLICANT, { act: "test" }), /gave no email address, so tell them yourself/);
  assert.match(states.one({ ...APPLICANT, email: "h@example.com" }, { act: "test" }), /are emailed to h@example\.com/);
});

test("the starter notice is marked, and the switch waits for the school to save it", () => {
  const settings = {
    is_on: false, open_levels: [-47], levels: [{ value: "-47", label: "Primary 3" }, { value: "1", label: "JSS 1" }], closes_on: null, reference_letters: "", default_letters: "CC", form_fee: "", offer_text: "",
    default_offer_text: "We are pleased.", notice_text: "Starter.", notice_saved: false, notice_saved_line: "", starter_label: "Starter text: have your school check it",
    may_save_notice: true, open_sentence: "Online applications are switched off.", form_url: "https://x/apply/",
  };
  assert.match(states.settings(settings), /class="starter">Starter text/);
  assert.match(states.settings(settings), /name="is_on" disabled/);
  assert.match(states.settings(settings), /value="-47" checked><span>Primary 3</);
  assert.match(states.settings(settings), /value="1"><span>JSS 1</);
  assert.doesNotMatch(states.settings({ ...settings, notice_saved: true }), /name="is_on" disabled|class="starter"/);
  assert.doesNotMatch(states.settings({ ...settings, may_save_notice: false }), /Save the notice/);
});

test("every refusal has a page, and what was typed is kept when nothing came back", async () => {
  assert.equal(refusalFor(403), "not-yours");
  assert.equal(refusalFor(401, { code: "session_expired" }), "expired");
  assert.match(htmlFor({ step: "not-yours" }), /This page is not yours/);
  assert.match(htmlFor({ step: "missing" }), /Not found/);
  assert.match(htmlFor({ step: "expired" }, { portal: "app.x" }), /\/\/app\.x\/staff-sign-in\//);
  const offline = await change(1, "fee", {}, { fetchImpl: () => Promise.reject(new TypeError("offline")) });
  assert.equal(offline.rejected, true);
  assert.match(offline.body.detail, /did not reach the school/);
});

test("a photo is made smaller only when it is a large picture, and never larger", () => {
  assert.deepEqual(fitted(4000, 3000), { width: 1600, height: 1200 });
  assert.deepEqual(fitted(800, 600), { width: 800, height: 600 });
  assert.equal(worthShrinking({ type: "image/jpeg", size: 4_000_000 }), true);
  assert.equal(worthShrinking({ type: "image/jpeg", size: 90_000 }), false);
  assert.equal(worthShrinking({ type: "application/pdf", size: 4_000_000 }), false);
  assert.equal(worthShrinking(undefined), false);
});

test("a child is a pupil in nursery and primary and a student in secondary, on every screen", () => {
  const result = { created: true, student: "Amina Bello", username: "x/1", notes: [] };
  const screens = (a) => [
    states.one(a), states.one(a, { act: "accept", accept: ACCEPT }), states.one(a, { result }),
    states.one(a, { result: { ...result, created: false } }), states.one(a, { act: "accept", accept: { ...ACCEPT, groups: [] } }),
  ].map((html) => html.replace(/<[^>]*>/g, " "));
  for (const html of screens({ ...APPLICANT, child_word: "pupil" })) {
    assert.match(html, /pupil/);
    assert.doesNotMatch(html, /student/);
  }
  for (const html of screens(APPLICANT)) {
    assert.match(html, /student/);
    assert.doesNotMatch(html, /pupil/);
  }
  assert.match(states.one(APPLICANT, { act: "accept", accept: { ...ACCEPT, groups: [], section: "Primary" } }), /Add a class in Primary on the Setup page first/);
});

test("the offer is made by the level, and an empty section says which it is", () => {
  assert.match(states.one({ ...APPLICANT, level: 2 }, { act: "offer" }), /<option value="2" selected>JSS 2</);
  assert.equal(payloadFor("offer", { offered_level: "-47", resumes_on: "2027-09-14" }).offered_level, -47);
  const none = { ...LIST, statuses: [], classes: [], rows: [], total: 0 };
  assert.match(states.list({ ...none, looking_at: "Primary" }, NONE), /No applicants for Primary yet/);
  assert.match(states.list(none, NONE), /No applicants yet/);
});
