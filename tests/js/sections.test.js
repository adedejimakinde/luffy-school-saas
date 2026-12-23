/**
 * Sections (`docs/sections.md`) on the script-drawn pages: what each says for nursery and
 * primary, and that a school with secondary only is drawn what it always was.
 */

import { test } from "node:test";
import assert from "node:assert/strict";

import * as index from "../../static/index/states.js";
import * as marking from "../../static/marking/states.js";
import * as results from "../../static/results/states.js";
import * as setup from "../../static/setup/states.js";
import * as teaching from "../../static/teaching/states.js";
import * as tests from "../../static/tests/states.js";

const UNSAFE = '<img src=x onerror="alert(1)">';

// -- the family's cards --

test("a family whose children are all in nursery is told the report is coming", () => {
  const html = index.nothing({ hasChildren: true, nursery: [{ student_name: UNSAFE }], all: 1 });
  assert.match(html, /Nursery report coming soon/);
  assert.ok(!html.includes(UNSAFE), "a child's name is escaped");
});

test("a family with one in nursery and one in primary is told both", () => {
  const html = index.nothing({ hasChildren: true, nursery: [{ student_name: "Tobi Ade" }], all: 2 });
  assert.match(html, /Tobi Ade: Nursery report coming soon\./);
  assert.match(html, /released/);
});

test("a family with nobody in nursery is told what it always was", () => {
  const html = index.nothing({ hasChildren: true });
  assert.doesNotMatch(html, /[Nn]ursery/);
  assert.equal(html, index.nothing({ hasChildren: true, nursery: [], all: 2 }));
});

// -- Results --

test("Results says the nursery report is coming, and only for nursery", () => {
  const nothingYet = { term: "Nursery · First term 2026/2027", rows: [] };
  assert.match(results.chain({ ...nothingYet, nursery: true }), /Nursery report coming soon/);
  assert.doesNotMatch(results.chain(nothingYet), /coming soon/);
});

// -- Marks --

const CLASSES = [
  { id: 1, name: "Primary 3A" },
  { id: 2, name: "JSS 1A" },
];
const PAPERS = [
  { id: 10, name: "Exam", subject: "Mathematics", max_score: 60, takes: [1] },
  { id: 11, name: "Exam", subject: "Mathematics", max_score: 60, takes: [2] },
];

test("where papers say who takes them, the class is asked after the paper", () => {
  const first = marking.choose({ term: "First term", classes: CLASSES, assessments: PAPERS });
  assert.doesNotMatch(first, /data-action="pick-class"/);
  const then = marking.choose({ term: "First term", classes: CLASSES, assessments: PAPERS, paper: PAPERS[0] });
  assert.match(then, /Primary 3A/);
  assert.doesNotMatch(then, /JSS 1A/, "a class in another section is not offered for this paper");
  assert.match(then, /data-action="back"/);
});

test("a paper no class takes says so", () => {
  const html = marking.choose({ term: "t", classes: CLASSES, assessments: PAPERS, paper: { ...PAPERS[0], takes: [] } });
  assert.match(html, /No class takes this subject yet/);
});

test("a secondary school's Marks page still offers every class beside its papers", () => {
  const plain = PAPERS.map(({ takes, ...paper }) => paper);
  const html = marking.choose({ term: "First term", classes: CLASSES, assessments: plain });
  assert.equal(html.match(/data-action="pick-class"/g).length, 2);
});

// -- Setup --

const SHAPE = { terms: [], classes: [], may_set_up: true, card: { template: "standard", show_position: true } };

test("Setup keeps the class form and the state templates for a school with secondary", () => {
  const html = setup.shape(SHAPE);
  assert.match(html, /value="ogun"/);
  assert.match(html, /data-form="new-class"|id="class_name"/);
  assert.match(html, /href="\/setup\/sections\/"/);
});

test("Setup shows a school with no secondary no state template and no secondary class form", () => {
  const html = setup.shape({ ...SHAPE, secondary: false, sections: "Nursery and Primary" });
  assert.doesNotMatch(html, /value="ogun"|value="oyo"/);
  assert.doesNotMatch(html, /data-form="new-class"|id="class_name"/);
  assert.match(html, /You run Nursery and Primary\./);
});

// -- Subjects and teachers --

const PRIMARY = { key: "primary", label: "Primary", papers: true, levels: [{ number: -49, name: "Primary 1" }, { number: -48, name: "Primary 2" }] };
const NURSERY = { key: "nursery", label: "Nursery", papers: false, levels: [{ number: -97, name: "Nursery 1" }] };
const SUBJECT = { id: 4, name: "Phonics", code: "PHO", is_active: true, section: "primary", levels: [], papers: [], removal: {} };

test("a subject says which levels take it, and ticks them", () => {
  const all = teaching.overview({ subjects: [SUBJECT], sections: [PRIMARY] });
  assert.match(all, /Every level/);
  const one = teaching.overview({ subjects: [{ ...SUBJECT, levels: [-48] }], sections: [PRIMARY] });
  assert.match(one, /Primary 2/);
  const page = teaching.subject({ ...SUBJECT, levels: [-48] }, { sections: [PRIMARY] });
  assert.match(page, /value="-48" checked/);
  assert.doesNotMatch(page, /value="-49" checked/);
});

test("a nursery subject has no papers, and says why", () => {
  const html = teaching.subject({ ...SUBJECT, section: "nursery" }, { sections: [NURSERY] });
  assert.match(html, /Nursery report coming soon/);
  assert.doesNotMatch(html, /Add a paper|Add paper/);
});

test("a secondary school's subjects page says nothing of sections", () => {
  const { section, levels, ...plain } = SUBJECT;
  assert.doesNotMatch(teaching.overview({ subjects: [plain] }), /Every level|name="section"/);
  assert.doesNotMatch(teaching.subject(plain), /name="level"/);
});

// -- Tests --

test("exam modes are offered on a secondary test and not on a primary one", () => {
  const t = {
    id: 5, title: "Fractions", subject: "Mathematics", state: "draft", state_label: "Draft", mode: "class", mode_label: "Class test",
    may_edit: true, items: [], classes: [], class_group_ids: [], changes: [], comments: [], state_changes: [], history: [],
  };
  const link = /href="mode\/#5"/;
  assert.match(tests.testView({ ...t, level: 2 }), link);
  assert.doesNotMatch(tests.testView({ ...t, level: -47 }), link);
});
