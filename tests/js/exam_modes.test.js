/**
 * UTME-style practice and WASSCE-style objectives on the screen: `docs/cbt.md`, step 6.
 *
 * The exam screen's mode parts (`static/sit/modes.js`, drawn by `static/sit/states.js`),
 * the mode page (`static/test-mode/states.js`), and a score as the results page and the
 * student's scores page show it. What the school decides is `cbt/tests/test_exam_modes.py`.
 */

import { test } from "node:test";
import assert from "node:assert/strict";

import * as modes from "../../static/sit/modes.js";
import * as states from "../../static/sit/states.js";
import { START } from "../../static/sit/calculator.js";
import * as mode from "../../static/test-mode/states.js";
import { modeLine, scoreOf } from "../../static/test-results/states.js";
import { student } from "../../static/test-scores/states.js";

// Use of English 3 questions, then Mathematics 2: a UTME-style sitting of two subjects.
const ITEMS = [
  ...[1, 2, 3].map((n) => ({ id: 10 + n, number: n, section: 0, stem: `English ${n}`, image: null, image_alt: "", marks: 1, options: [0, 1, 2, 3].map((index) => ({ index, text: `E${index}` })) })),
  ...[1, 2].map((n) => ({ id: 20 + n, number: n, section: 1, stem: `Maths ${n}`, image: null, image_alt: "", marks: 1, options: [0, 1, 2, 3].map((index) => ({ index, text: `M${index}` })) })),
];
const SECTIONS = [{ subject: "Use of English", count: 3 }, { subject: "Mathematics", count: 2 }];

function view(over = {}) {
  return {
    school: { name: "St Mary's", crest: "", initials: "SM" },
    title: "Mock UTME",
    student: { name: "Ada Obi", admission_number: "SM/001", class_name: "SSS 3A" },
    mode: "utme_style",
    sections: SECTIONS,
    items: ITEMS,
    answers: {},
    flags: [],
    current: 0,
    leftMs: 90 * 60_000,
    online: true,
    calculator: true,
    calcOpen: false,
    calc: START,
    canGoBack: true,
    grid: true,
    asking: false,
    leftWarning: false,
    closed: false,
    timeUp: false,
    ...over,
  };
}

test("a UTME-style sitting has a tab per subject with its answered count, in a strip that scrolls", () => {
  const html = states.exam(view({ answers: { 11: 0, 12: 1, 21: 2 }, current: 3 }));
  assert.match(html, /<nav class="sit-tabs" aria-label="Subjects"><div class="sit-tabs-in">/);
  assert.match(html, /data-action="subject" data-section="0" aria-label="Use of English, 2 of 3 answered">/);
  assert.match(html, /class="sit-tab current" data-action="subject" data-section="1" aria-current="true"/);
  assert.match(html, /Mathematics<\/span> <span class="sit-tab-count">1\/2/);
  assert.match(html, /Mathematics, question 1 of 2/);
  assert.match(html, /Mathematics: 1 of 2 answered/);
  assert.match(html, /sit-mode-utme_style/);
});

test("the grid shows the subject on screen, numbered from 1", () => {
  const html = states.exam(view({ current: 4 }));
  const tiles = [...html.matchAll(/aria-label="Question (\d+)[^"]*"/g)].map((m) => Number(m[1]));
  assert.deepEqual([...new Set(tiles)], [1, 2], "only Mathematics, 1 and 2");
  assert.deepEqual(modes.shownIndexes(view({ current: 4 })), [3, 4]);
  assert.deepEqual(modes.shownIndexes(view({ current: 0 })), [0, 1, 2]);
});

test("a tab takes the student to the subject's first question not answered", () => {
  assert.equal(modes.firstOf(view({ answers: { 21: 0 } }), 1), 4);
  assert.equal(modes.firstOf(view({ answers: { 21: 0, 22: 1 } }), 1), 3, "all answered: its first");
  assert.equal(modes.firstOf(view(), 0), 0);
});

test("the keys are said on screen, with S to submit in a UTME-style sitting only", () => {
  const utme = states.exam(view());
  for (const key of ["A", "B", "C", "D", "N", "P", "S"]) assert.match(utme, new RegExp(`<span class="kbd">${key}</span>`));
  assert.match(utme, /<span class="kbd">S<\/span> submit, then confirm/);
  const plain = states.exam(view({ mode: "class", sections: [{ subject: "Mathematics", count: 5 }] }));
  assert.doesNotMatch(plain, /<span class="kbd">S<\/span>/);
  assert.doesNotMatch(plain, /sit-tabs/);
  assert.match(plain, /Question 1 of 5/);
});

test("one submit for the whole sitting, with each subject's unanswered named", () => {
  const html = states.exam(view({ asking: true, answers: { 11: 0, 12: 0, 13: 0, 21: 1 }, flags: [12] }));
  assert.match(html, /role="alertdialog"/);
  assert.match(html, /You have 1 unanswered question and 1 flagged\. Submit the whole sitting anyway\?/);
  assert.match(html, /<li><span>Use of English<\/span> <span>All answered<\/span><\/li>/);
  assert.match(html, /<li><span>Mathematics<\/span> <span>1 unanswered<\/span><\/li>/);
  assert.match(html, /data-action="submit">Submit all subjects</);
  assert.match(html, /data-action="keep">Go back to the test</);
  const all = Object.fromEntries(ITEMS.map((i) => [String(i.id), 0]));
  assert.match(modes.submitAsk(view({ answers: all })), /Every question is answered\. Submit the whole sitting\?/);
});

test("the door names the sitting's subjects and the keys", () => {
  const html = states.confirm({ who: { name: "Ada Obi", admission_number: "SM/001", class_name: "SSS 3A" }, test: { title: "Mock UTME", duration: 120, questions: 5, calculator: true, mode: "utme_style", subjects: ["Use of English", "Mathematics"] } });
  assert.match(html, /Use of English/);
  assert.match(html, /S submit/);
});

test("a WASSCE-style paper has the exam hall header: candidate, number, subject, paper, time left", () => {
  const html = states.exam(view({ mode: "wassce_style", sections: [{ subject: "Mathematics", count: 5 }], calculator: false, title: "Mathematics Paper 1" }));
  assert.match(html, /sit-hall/);
  for (const [k, v] of [["Candidate", "Ada Obi"], ["Admission number", "SM/001"], ["Subject", "Mathematics"], ["Paper", "Mathematics Paper 1"]]) {
    assert.match(html, new RegExp(`<dt>${k}</dt><dd>${v.replace("/", "\\/")}</dd>`));
  }
  assert.match(html, /data-timer-value/);
  assert.doesNotMatch(html, /Calculator/, "off unless the teacher allows it");
  assert.doesNotMatch(html, /sit-tabs/);
  assert.doesNotMatch(html, /WAEC|JAMB/, "no exam body's name or branding");
});

// -- the mode page -------------------------------------------------------------------

const MODE_VIEW = {
  test: { id: 7, title: "Mock UTME", state: "draft", kind: "class", duration: 40, calculator: false, window_minutes: 180, level_name: "SSS 3" },
  editable: true,
  may_span_subjects: true,
  spans_why: "",
  max_subjects: 4,
  lead: { subject_id: 1, subject: "English Language", question_count: 20, in_use: 70, four: 64 },
  subjects: [],
  banks: [{ subject_id: 2, subject: "Mathematics", in_use: 50, four: 50 }, { subject_id: 3, subject: "Physics", in_use: 45, four: 40 }],
  defaults: { utme_style: { 1: { question_count: 60, duration: null, school: false }, 2: { question_count: 40, duration: null, school: false } }, wassce_style: { 1: { question_count: 50, duration: 60, school: false } } },
  utme_minutes: 120,
  said: "UTME-style practice follows the published format.",
  said_wassce: "WASSCE-style objectives follow the published format.",
};

test("the mode page: three modes, a UTME-style sitting starts at its defaults and adds a subject", () => {
  let draft = mode.draftOf(MODE_VIEW);
  assert.match(mode.modeView({ view: MODE_VIEW, draft }), /Class test[\s\S]*UTME-style practice[\s\S]*WASSCE-style objectives/);
  draft = mode.withKind(MODE_VIEW, draft, "utme_style");
  assert.deepEqual([draft.question_count, draft.duration, draft.calculator], [60, 120, true]);
  draft = mode.withSubject(MODE_VIEW, draft);
  assert.deepEqual(draft.subjects, [{ subject_id: 2, question_count: 40 }]);
  assert.equal(mode.tally(draft), "100 questions, 120 minutes on one timer. Each subject is scored out of 100, 200 in all.");
  const html = mode.modeView({ view: MODE_VIEW, draft });
  assert.match(html, /6 with A to E left out/);
  assert.match(html, /never the total/);
  assert.deepEqual(mode.modeFrom(draft).subjects, [{ subject_id: 2, question_count: 40 }]);
});

test("a teacher who may not span subjects is told who may, and a sent test's mode is fixed", () => {
  const view = { ...MODE_VIEW, may_span_subjects: false, banks: [], spans_why: "Set by the principal, or by an exam officer." };
  const draft = mode.withKind(view, mode.draftOf(view), "utme_style");
  const html = mode.modeView({ view, draft });
  assert.doesNotMatch(html, /Add a subject/);
  assert.match(html, /Set by the principal, or by an exam officer\./);
  const sent = mode.modeView({ view: { ...MODE_VIEW, editable: false }, draft: mode.draftOf(MODE_VIEW) });
  assert.match(sent, /its mode is fixed/);
  assert.doesNotMatch(sent, /Save the mode/);
  const wassce = mode.withKind(MODE_VIEW, mode.draftOf(MODE_VIEW), "wassce_style");
  assert.deepEqual([wassce.question_count, wassce.duration, wassce.calculator, wassce.subjects], [50, 60, false, []]);
});

// -- scores ---------------------------------------------------------------------------

test("results: UTME-style each subject out of 100 and the total, WASSCE-style marks and a percentage", () => {
  const utme = { mode: "utme_style", subject: "English Language", subjects: [{ subject: "English Language" }, { subject: "Mathematics" }] };
  const row = { score: 133, out_of: 200, sections: [{ subject: "English Language", score: 83, out_of: 100 }, { subject: "Mathematics", score: 50, out_of: 100 }] };
  assert.equal(scoreOf(utme, row), '133/200<span class="hint subject-scores">English Language 83/100<br>Mathematics 50/100</span>');
  assert.equal(modeLine(utme), "UTME-style practice: English Language, Mathematics, each out of 100, 200 in all");
  assert.equal(scoreOf({ mode: "wassce_style" }, { score: 30, out_of: 50, percent: 60 }), '30/50 <span class="hint">60%</span>');
  assert.equal(scoreOf({ mode: "class" }, { score: 3, out_of: 4, percent: 75 }), "3/4");
});

test("a student's released sitting shows each subject, and each correction names its subject", () => {
  const html = student({
    name: "Ada Obi", class_name: "SSS 3A", earlier: [],
    this: {
      test_title: "Mock UTME", subject: "English Language, Mathematics", score: 133, out_of: 200, percent: 67,
      released_at: "2026-12-01T10:00:00Z", released_by: "Kemi Bello", right: 3, questions: 5,
      sections: [{ subject: "English Language", score: 83, out_of: 100 }, { subject: "Mathematics", score: 50, out_of: 100 }],
      corrections: [{ number: 2, subject: "Mathematics", right: false, stem: "2 + 2", chosen: "B", chosen_text: "5", right_letter: "A", right_text: "4", explanation: "" }],
    },
  });
  assert.match(html, /<ul class="subject-scores"><li><span>English Language<\/span> <strong>83\/100<\/strong><\/li>/);
  assert.match(html, /Mathematics, your question 2/);
});
