/**
 * The mode page, `/tests/mode/#<test id>`: a class test, UTME-style practice or
 * WASSCE-style objectives. (docs/cbt.md, step 6; the server's rules are `cbt/modes.py`.)
 *
 * Pure: the screen as a function of what the school sent and of the page's working copy
 * (`draftOf()`), which the teacher changes until they save it. No question is on this page.
 */

import { esc } from "../web/html.js";

export const KINDS = [
  ["class", "Class test", "Your questions, your timing. For CA tests and quizzes."],
  ["utme_style", "UTME-style practice", "Up to four subjects on one timer, with a tab for each subject."],
  ["wassce_style", "WASSCE-style objectives", "One subject per paper, its own timer, options A to D."],
];

const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
const note = (n) => (n ? `<p class="note" role="alert">${esc(n)}</p>` : "");
const done = (text) => (text ? `<p class="done" role="status">${esc(text)}</p>` : "");
const whole = (value) => Math.max(0, Math.floor(Number(value) || 0));

/** The page's working copy of the school's answer. */
export function draftOf(view) {
  return {
    kind: view.test.kind,
    question_count: view.lead.question_count,
    duration: view.test.duration,
    calculator: Boolean(view.test.calculator),
    subjects: (view.subjects || []).map((s) => ({ subject_id: s.subject_id, question_count: s.question_count })),
    keep: false,
  };
}

const numbersFor = (view, kind, subjectId) => ((view.defaults || {})[kind] || {})[String(subjectId)] || {};

/**
 * The working copy in another mode, with that mode's starting numbers: a UTME-style
 * sitting's counts and its two hours, a WASSCE-style paper's count and minutes, and a class
 * test's own numbers as the school sent them. The calculator follows each mode's default:
 * on for UTME-style, off for WASSCE-style unless the teacher allows it.
 */
export function withKind(view, draft, kind) {
  if (kind === "class") {
    return { ...draftOf(view), kind, subjects: [], keep: false };
  }
  const lead = numbersFor(view, kind, view.lead.subject_id);
  if (kind === "utme_style") {
    return {
      ...draft,
      kind,
      question_count: lead.question_count || draft.question_count,
      duration: view.utme_minutes,
      calculator: true,
      subjects: draft.kind === "utme_style" ? draft.subjects : [],
    };
  }
  return { ...draft, kind, question_count: lead.question_count || draft.question_count, duration: lead.duration || draft.duration, calculator: false, subjects: [] };
}

/** Add the next subject the login may use, at its default count. */
export function withSubject(view, draft) {
  const taken = new Set([view.lead.subject_id, ...draft.subjects.map((s) => s.subject_id)]);
  const next = (view.banks || []).find((b) => !taken.has(b.subject_id));
  if (!next || draft.subjects.length + 1 >= view.max_subjects) return draft;
  const count = numbersFor(view, "utme_style", next.subject_id).question_count || 40;
  return { ...draft, subjects: [...draft.subjects, { subject_id: next.subject_id, question_count: count }] };
}

/** What the page sends. */
export function modeFrom(draft) {
  return {
    kind: draft.kind,
    question_count: whole(draft.question_count),
    duration: whole(draft.duration),
    calculator: Boolean(draft.calculator),
    subjects: draft.kind === "utme_style" ? draft.subjects.map((s) => ({ subject_id: Number(s.subject_id), question_count: whole(s.question_count) })) : [],
    keep: draft.kind !== "class" && Boolean(draft.keep),
  };
}

/** The sitting in a sentence: how many questions, how long, and how it is scored. */
export function tally(draft) {
  const counts = [whole(draft.question_count), ...(draft.kind === "utme_style" ? draft.subjects.map((s) => whole(s.question_count)) : [])];
  const total = counts.reduce((a, b) => a + b, 0);
  const said = `${plural(total, "question")}, ${plural(whole(draft.duration), "minute")}`;
  if (draft.kind === "utme_style") return `${said} on one timer. Each subject is scored out of 100, ${counts.length * 100} in all.`;
  if (draft.kind === "wassce_style") return `${said}. Scored as marks and a percentage.`;
  return `${said}.`;
}

function kindChoice(draft, [value, label, hint], editable) {
  return (
    `<label class="choice"><input type="radio" name="kind" value="${value}" data-action="kind"${draft.kind === value ? " checked" : ""}${editable ? "" : " disabled"}> ` +
    `<span>${label}<span class="hint">${hint}</span></span></label>`
  );
}

function number(id, label, value, { max = 200, hint = "", editable = true, field = id } = {}) {
  return [
    `<div class="mode-number"><label for="${id}">${label}${hint ? ` <span class="hint">${esc(hint)}</span>` : ""}</label>`,
    `<input id="${id}" type="number" min="1" max="${max}" inputmode="numeric" value="${esc(value)}" data-field="${field}"${editable ? "" : " disabled"}></div>`,
  ].join("");
}

function inBank(bank) {
  if (!bank) return "";
  const left = bank.in_use - bank.four;
  return `${plural(bank.four, "question")} with A to D${left ? `; ${left} with A to E left out` : ""}`;
}

function subjectRow(view, draft, row, i, editable) {
  const taken = new Set([view.lead.subject_id, ...draft.subjects.filter((_, j) => j !== i).map((s) => s.subject_id)]);
  const banks = (view.banks || []).filter((b) => !taken.has(b.subject_id) || b.subject_id === row.subject_id);
  const known = (view.banks || []).find((b) => b.subject_id === row.subject_id);
  const own = (view.subjects || []).find((s) => s.subject_id === row.subject_id);
  const options = known
    ? banks.map((b) => `<option value="${esc(b.subject_id)}"${b.subject_id === row.subject_id ? " selected" : ""}>${esc(b.subject)}</option>`).join("")
    : `<option value="${esc(row.subject_id)}" selected>${esc(own ? own.subject : "A subject")}</option>`;
  return [
    `<li class="mode-subject" data-row="${i}">`,
    `<div class="mode-number"><label for="subject-${i}">Subject ${i + 2}</label>`,
    `<select id="subject-${i}" data-subject="${i}"${editable ? "" : " disabled"}>${options}</select>`,
    known ? `<span class="hint">${esc(inBank(known))}</span>` : "",
    "</div>",
    number(`count-${i}`, "Questions", row.question_count, { editable, field: `count-${i}` }),
    editable ? `<button type="button" class="again" data-action="remove-subject" data-row="${i}">Remove</button>` : "",
    "</li>",
  ].join("");
}

function utmeBlock(view, draft, editable) {
  const lead = view.lead;
  const rows = draft.subjects.map((row, i) => subjectRow(view, draft, row, i, editable)).join("");
  const room = draft.subjects.length + 1 < view.max_subjects;
  const more = (view.banks || []).some((b) => b.subject_id !== lead.subject_id && !draft.subjects.some((s) => s.subject_id === b.subject_id));
  return [
    '<fieldset class="mode-block"><legend>Subjects and questions</legend>',
    `<p class="hint">${esc(view.said)} A to E questions are left out: a UTME-style sitting has options A to D.</p>`,
    '<ol class="mode-subjects">',
    `<li class="mode-subject"><div class="mode-number"><span class="label">Subject 1</span><strong>${esc(lead.subject)}</strong><span class="hint">This test's own. ${esc(inBank(lead))}</span></div>`,
    number("count-lead", "Questions", draft.question_count, { editable, field: "question_count" }),
    "</li>",
    rows,
    "</ol>",
    editable && view.may_span_subjects && room && more ? '<div class="actions"><button type="button" class="again" data-action="add-subject">Add a subject</button></div>' : "",
    editable && !view.may_span_subjects ? `<p class="hint">${esc(view.spans_why)}</p>` : "",
    editable && view.may_span_subjects && !more && room ? '<p class="hint">No other bank at this level is yours to set from.</p>' : "",
    number("duration", "Time for the whole sitting, in minutes", draft.duration, { max: 300, hint: `Default ${view.utme_minutes / 60} hours.`, editable }),
    "</fieldset>",
  ].join("");
}

function wassceBlock(view, draft, editable) {
  return [
    '<fieldset class="mode-block"><legend>This paper</legend>',
    `<p class="hint">${esc(view.said_wassce)} Options A to D: ${esc(inBank(view.lead))}.</p>`,
    `<p>${esc(view.lead.subject)}</p>`,
    number("count-lead", "Questions", draft.question_count, { editable, field: "question_count" }),
    number("duration", "Minutes", draft.duration, { max: 300, editable }),
    "</fieldset>",
  ].join("");
}

function classBlock(view, draft, editable) {
  return [
    '<fieldset class="mode-block"><legend>This test</legend>',
    `<p>${esc(view.lead.subject)}</p>`,
    number("count-lead", "Questions", draft.question_count, { editable, field: "question_count" }),
    number("duration", "Minutes for each student", draft.duration, { max: 300, editable }),
    "</fieldset>",
  ].join("");
}

/** The screen. `state` is `{ view, draft, detail, done }`. */
export function modeView({ view, draft, detail = "", done: said = "" }) {
  const editable = Boolean(view.editable);
  const back = `<a class="btn" href="../#test/${esc(view.test.id)}">Back to the test</a>`;
  const calcHint = draft.kind === "wassce_style" ? "Off unless you allow it." : "A basic calculator on screen.";
  return [
    '<section class="state state-mode" data-state="mode">',
    `<p><a href="../#test/${esc(view.test.id)}">${esc(view.test.title)}</a></p>`,
    "<h1>Exam mode</h1>",
    editable
      ? `<p class="hint">${esc(view.test.level_name)}. Set while the test is a draft; once it is sent for approval its mode is fixed.</p>`
      : '<p class="hint">It has been sent for approval, so its mode is fixed. Withdraw it from approval to change it.</p>',
    done(said),
    '<fieldset class="ways"><legend>Mode</legend>',
    KINDS.map((k) => kindChoice(draft, k, editable)).join(""),
    "</fieldset>",
    draft.kind === "utme_style" ? utmeBlock(view, draft, editable) : draft.kind === "wassce_style" ? wassceBlock(view, draft, editable) : classBlock(view, draft, editable),
    `<label class="choice"><input type="checkbox" data-field="calculator"${draft.calculator ? " checked" : ""}${editable ? "" : " disabled"}> <span>Calculator<span class="hint">${calcHint}</span></span></label>`,
    draft.kind !== "class" && editable
      ? `<label class="choice"><input type="checkbox" data-field="keep"${draft.keep ? " checked" : ""}> <span>Keep these numbers as the school's<span class="hint">Offered next time anyone sets this mode in these subjects.</span></span></label>`
      : "",
    draft.kind === "utme_style" ? '<p class="hint">A practice score, not an exam result. Each subject’s score goes to its own CA column, never the total.</p>' : "",
    `<p class="tally" role="status" data-tally>${esc(tally(draft))}</p>`,
    note(detail),
    `<div class="actions">${editable ? '<button type="button" class="submit" data-action="save-mode">Save the mode</button>' : ""}${back}</div>`,
    "</section>",
  ].join("");
}

// -- refusals --

export function notYours({ detail = "" } = {}) {
  return [
    '<section class="state state-refused" role="alert">',
    "<h1>This page is not yours</h1>",
    `<p>${esc(detail) || "A test's mode is set by its teacher and the principal."}</p>`,
    '<p><a href="../">Tests</a></p>',
    "</section>",
  ].join("");
}

export function wrongHost() {
  return '<section class="state state-refused" role="alert"><h1>This is not a school&#39;s address</h1><p>Open this page from your school&#39;s own address.</p></section>';
}

export function signedOut({ portal = "", expired = false } = {}) {
  const link = portal ? `<a href="//${esc(portal)}/staff-sign-in/">Sign in</a>` : "Sign in";
  return `<section class="state state-refused" role="alert"><h1>${expired ? "Your session has ended" : "You are signed out"}</h1><p>${link} again to carry on.</p></section>`;
}

export function broken() {
  return '<section class="state state-refused" role="alert"><h1>Something went wrong</h1><p>The page could not load. Try again in a moment.</p></section>';
}
