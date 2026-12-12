/**
 * What the two exam modes add to the exam screen (`docs/cbt.md`, step 6). Pure, like
 * `states.js`, which draws them where the mode asks; a class test draws none of this.
 *
 * - **UTME-style practice:** a tab per subject across the top (scrolling sideways on a
 *   phone), the number grid of the subject shown, "Mathematics, question 13 of 40", the
 *   key S to submit, and a submit question that names each subject's unanswered.
 * - **WASSCE-style objectives:** the exam hall header: candidate, admission number,
 *   subject, paper and time left.
 *
 * Nothing imitates an exam body's or a centre's branding (`docs/cbt.md`, "Names and
 * claims"): the header is the school's crest and colours, with plain labels.
 */

import { esc } from "../web/html.js";

export const UTME = "utme_style";
export const WASSCE = "wassce_style";

const isAnswered = (view, item) => view.answers[String(item.id)] !== undefined && view.answers[String(item.id)] !== null;

/** Does this paper have subject tabs? A UTME-style sitting, of one subject or more. */
export const hasTabs = (view) => view.mode === UTME && (view.sections || []).length > 0;

/** The items' indexes in the flat paper, subject by subject: `[[0, 1, ...], [60, ...]]`. */
export function bySection(view) {
  const out = (view.sections || []).map(() => []);
  view.items.forEach((item, i) => {
    const at = Number(item.section) || 0;
    if (out[at]) out[at].push(i);
  });
  return out;
}

/** The section the question shown is in. */
export const sectionOf = (view) => Number((view.items[view.current] || {}).section) || 0;

/** Where a subject's tab takes the student: its first question not answered, else its first. */
export function firstOf(view, section) {
  const indexes = bySection(view)[section] || [];
  const open = indexes.find((i) => !isAnswered(view, view.items[i]));
  return open !== undefined ? open : indexes[0];
}

/** Per subject: `{subject, count, answered, unanswered, flagged}`. */
export function tallies(view) {
  return bySection(view).map((indexes, s) => {
    const items = indexes.map((i) => view.items[i]);
    const answered = items.filter((item) => isAnswered(view, item)).length;
    return {
      subject: view.sections[s].subject,
      count: items.length,
      answered,
      unanswered: items.length - answered,
      flagged: items.filter((item) => view.flags.includes(item.id)).length,
    };
  });
}

/** The subject tabs: "Use of English 41/60". A strip that scrolls sideways when narrow. */
export function tabs(view) {
  const current = sectionOf(view);
  return [
    '<nav class="sit-tabs" aria-label="Subjects"><div class="sit-tabs-in">',
    tallies(view)
      .map(
        (t, s) =>
          `<button type="button" class="sit-tab${s === current ? " current" : ""}" data-action="subject" data-section="${s}"${s === current ? ' aria-current="true"' : ""} aria-label="${esc(`${t.subject}, ${t.answered} of ${t.count} answered`)}">` +
          `<span class="sit-tab-name">${esc(t.subject)}</span> <span class="sit-tab-count">${t.answered}/${t.count}</span></button>`,
      )
      .join(""),
    "</div></nav>",
  ].join("");
}

/** The indexes of the items the grid shows: the current subject's, or every item. */
export function shownIndexes(view) {
  if (!hasTabs(view)) return view.items.map((_, i) => i);
  return bySection(view)[sectionOf(view)] || [];
}

/** "Mathematics, question 13 of 40", or "Question 7 of 20". */
export function countLine(view) {
  const item = view.items[view.current];
  if (!hasTabs(view)) return `Question ${view.current + 1} of ${view.items.length}`;
  const s = sectionOf(view);
  return `${view.sections[s].subject}, question ${item.number} of ${(bySection(view)[s] || []).length}`;
}

/** The grid's title: the subject and its count, or "Questions". */
export function gridTitle(view) {
  if (!hasTabs(view)) return "Questions";
  const t = tallies(view)[sectionOf(view)];
  return `${t.subject}: ${t.answered} of ${t.count} answered`;
}

/** The keys: A to D, N, P, F, and S for a UTME-style sitting. */
export function keyHints(view) {
  return [
    '<section class="sit-keys" aria-label="Keyboard shortcuts">',
    '<p><span class="kbd">A</span><span class="kbd">B</span><span class="kbd">C</span><span class="kbd">D</span> choose</p>',
    '<p><span class="kbd">N</span> next</p>',
    '<p><span class="kbd">P</span> previous</p>',
    '<p><span class="kbd">F</span> flag</p>',
    view.mode === UTME ? '<p><span class="kbd">S</span> submit, then confirm</p>' : "",
    "</section>",
  ].join("");
}

/**
 * The submit question for a sitting of several subjects: one submit for the whole
 * sitting, with each subject's unanswered named.
 */
export function submitAsk(view) {
  const rows = tallies(view);
  const left = rows.reduce((n, t) => n + t.unanswered, 0);
  const flagged = view.flags.length;
  const ask = left
    ? `You have ${left} unanswered question${left === 1 ? "" : "s"}${flagged ? ` and ${flagged} flagged` : ""}. Submit the whole sitting anyway?`
    : `Every question is answered${flagged ? `, and ${flagged} ${flagged === 1 ? "is" : "are"} flagged` : ""}. Submit the whole sitting? You cannot change your answers after.`;
  return [
    '<div class="sit-dialog-back">',
    '<section class="card sit-dialog" role="alertdialog" aria-modal="true" aria-labelledby="submit-ask">',
    `<p id="submit-ask" class="sit-dialog-ask">${esc(ask)}</p>`,
    `<ul class="sit-dialog-subjects">${rows
      .map((t) => `<li><span>${esc(t.subject)}</span> <span>${t.unanswered ? `${t.unanswered} unanswered` : "All answered"}</span></li>`)
      .join("")}</ul>`,
    '<div class="sit-actions">',
    '<button type="button" class="btn btn-primary" data-action="submit">Submit all subjects</button>',
    '<button type="button" class="btn" data-action="keep">Go back to the test</button>',
    "</div>",
    "</section>",
    "</div>",
  ].join("");
}

/**
 * The exam hall header of a WASSCE-style paper: candidate, admission number, subject,
 * paper and time left, each labelled, in the school's own top bar. `timer` is the
 * countdown's markup, drawn by `states.js`.
 */
export function hallBar(view, { crest, timer }) {
  const subject = ((view.sections || [])[0] || {}).subject || "";
  const facts = [
    ["Candidate", view.student.name],
    ["Admission number", view.student.admission_number],
    ["Subject", subject],
    ["Paper", view.title],
  ];
  return [
    '<header class="sit-top sit-hall">',
    '<div class="sit-top-in">',
    `<div class="sit-brand">${crest}<dl class="sit-hall-facts">${facts
      .map(([k, v]) => `<div><dt>${k}</dt><dd>${esc(v)}</dd></div>`)
      .join("")}</dl></div>`,
    timer,
    "</div>",
    "</header>",
  ].join("");
}
