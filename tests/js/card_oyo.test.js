/**
 * The Oyo State sheet on the family's page (`static/card/oyo.js`), and the Oyo
 * pieces of the marking, comments and CBT screens.
 */

import { test } from "node:test";
import assert from "node:assert/strict";

import { card } from "../../static/card/render.js";
import * as marking from "../../static/marking/states.js";
import * as comments from "../../static/comments/states.js";

const subject = (name, over = {}) => ({
  name, parts: ["9", "9", "8", "9", "8", "8"], ca_60: "51", ca_30: "25.5", exam: "49",
  total: "74.5", grade: "B2", remark: "Very good", first: null, second: null, third: null,
  cumulative: null, cumulative_grade: null, ...over,
});

const OYO = {
  school_name: "Crestfield College", address: "12 Ring Road, Ibadan", motto: "Knowledge is power",
  approval_no: "OY/MOEST/0042", crest: null, photo: null, student_name: "Ada Obi",
  admission_number: "CF/0042", class_name: "JSS 2A", sex: "Female", date_of_birth: "02/05/2013",
  state_of_origin: "", lga_of_origin: "Ibadan North", class_size: 31, position: "4th of 31",
  days_opened: 60, days_present: 57, days_absent: 3, open_day_attended: "Yes",
  open_day_date: "14/11/2025", term_ended: "12/12/2025", next_term_begins: "12/01/2026",
  third_term: false, subjects: [subject("Mathematics")],
  totals: { parts: ["9", "9", "8", "9", "8", "8"], ca_60: "51", ca_30: "25.5", exam: "49", total: "74.5", out_of: 100 },
  subject_count: 1, average: "74.50", cumulative_average: "-", cumulative_grade: "", cumulative_notes: [],
  promotion: null, traits: [], key: [], grade_key: ["A1 75 to 100", "B2 70 to 74"],
  column_key: ["Att = Attendance"], ca_note: "CA /30 is the CA /60 divided by 2, as directed by the Oyo State Ministry of Education, Science and Technology.",
};

const PAYLOAD = {
  school_name: "Crestfield College", student_name: "Ada Obi", class_group_name: "JSS 2A",
  academic_session: "2025/2026", term_label: "First term", admission_number: "CF/0042",
  is_revised: false, total_scored: null, total_available: null, percentage: "74.50",
  comments: [], next_term_begins: "2026-01-12", oyo: OYO, ogun: null,
};

test("the Oyo sheet prints CA /30 as it is and never a figure out of 200", () => {
  const html = card(PAYLOAD);

  assert.match(html, /<td class="n">25\.5<\/td>/);
  assert.match(html, /<td class="n">74\.5<\/td>/);
  assert.match(html, /divided by 2, as directed by the Oyo State Ministry/);
  assert.match(html, /OY\/MOEST\/0042/);
  assert.doesNotMatch(html, /\/ ?200|out of 200|obtainable/);
});

test("a blank state of origin prints as a blank line, never None", () => {
  const html = card(PAYLOAD);

  assert.match(html, /<dt>State of origin<\/dt><dd><span class="oyo-fill"/);
  assert.match(html, /Ibadan North/);
  assert.doesNotMatch(html, /None|null|undefined/);
});

test("the third term adds the terms, the cumulative average and the promotion status", () => {
  const html = card({
    ...PAYLOAD,
    oyo: {
      ...OYO, third_term: true, promotion: "Not stated", cumulative_average: "73.25", cumulative_grade: "B2",
      cumulative_notes: ["Average of 2 terms: English Language."],
      subjects: [subject("Mathematics", { first: "74.5", second: "80", third: "90", cumulative: "81.50", cumulative_grade: "A1" })],
    },
  });

  assert.match(html, /<th scope="col">T1<\/th>/);
  assert.match(html, /81\.50/);
  assert.match(html, /Average of 2 terms: English Language\./);
  assert.match(html, /<dt>Promotion status<\/dt><dd>Not stated<\/dd>/);
  assert.match(html, /Position \(on the cumulative average\)/);
});

test("the marking grid shows the Oyo figures in place of the raw sum", () => {
  const html = marking.sheet({
    assessment: "Exam", subject: "Mathematics", term: "First term", class_group: "JSS 2A", max_score: 70,
    rows: [{
      student_membership_id: 1, student: "Ada Obi", value: 49, version: 1, max_score: 70,
      total: { scored: 149, available: 200, marked: 7, oyo: { ca_60: 51, ca_30: "25.5", exam: 49, total: "74.5" } },
    }],
  });

  assert.match(html, /CA 51\/60, 25\.5\/30; total 74\.5\/100/);
  assert.doesNotMatch(html, /149|\/200/);
});

test("the attendance sheet offers the register fill only where the server says so", () => {
  const base = { assessment: "Attendance", subject: "Mathematics", max_score: 10, rows: [] };

  assert.match(marking.sheet({ ...base, fill_from_register: true }), /data-action="fill-from-register"/);
  assert.doesNotMatch(marking.sheet({ ...base, fill_from_register: true, locked: true }), /fill-from-register/);
  assert.doesNotMatch(marking.sheet(base), /fill-from-register/);
});

test("the class teacher enters the Open Day mark; anyone else reads it", () => {
  const child = { student: "Ada Obi", remarks: [], sections: [], scale: [] };

  const theirs = comments.child({ ...child, open_day: { value: 8, may_edit: true, date: "2025-11-14" } });
  const read = comments.child({ ...child, open_day: { value: 8, may_edit: false, date: null } });

  assert.match(theirs, /data-form="open-day"/);
  assert.match(theirs, /value="8"/);
  assert.match(theirs, /14\/11\/2025/);
  assert.doesNotMatch(read, /data-form="open-day"/);
  assert.match(read, /8 out of 10/);
  assert.doesNotMatch(comments.child(child), /Open Day/);
});
