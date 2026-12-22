/** What an editor sees round the week: the lesson form, the draft's bar, fill, publish, versions. */

import { dayFirst, esc } from "../web/html.js";
import { field, select } from "./select.js";
import { count, list } from "./states.js";

const tick = (name, label, on, hint = "") =>
  `<label class="tick"><input type="checkbox" name="${name}"${on ? " checked" : ""}> <span>${label}` +
  `${hint ? ` <span class="quiet">${hint}</span>` : ""}</span></label>`;

const button = (action, label, more = "") => `<button type="button" data-action="${action}" ${more}>${label}</button>`;

/** One lesson's form. `form` holds what is being placed; a refusal leaves it as it was typed. */
export function lessonForm(index, week, form) {
  const named = index.classes.filter((c) => form.class_group_ids.includes(c.id)).map((c) => c.name);
  const down = (week.assigned || []).find((a) => a.subject_id === form.subject_id);
  const teachers = [...index.teachers].sort((a, b) => {
    const has = (t) => (down && down.teacher_ids.includes(t.id) ? 0 : 1);
    return has(a) - has(b);
  });
  const periods = week.rows.filter((r) => r.period).map((r) => [r.period, `${r.label}, ${r.time}`]);
  const rooms = index.all_rooms.filter((r) => r.is_active || r.id === form.room_id);
  return [
    '<form class="lesson-form" data-lesson-form>',
    `<h2 tabindex="-1" data-form-title>${form.lesson_id ? "Change this lesson" : "Add a lesson"}</h2>`,
    form.by_fill ? '<p class="quiet">Placed by the auto-fill. Change it here and it counts as placed by hand.</p>' : "",
    '<div class="fields">',
    field("subject", "Subject", select("subject", 'name="subject_id" data-subject', [["", "Choose a subject"], ...index.subjects.map((s) => [s.id, s.name])], form.subject_id)),
    field("teacher", "Teacher", select("teacher", 'name="teacher_membership_id"', [["", "Choose a teacher"], ...teachers.map((t) => [t.id, t.name])], form.teacher_membership_id)),
    field("weekday", "Day", select("weekday", 'name="weekday"', week.days.map((d) => [d.weekday, d.day]), form.weekday)),
    field("period", "Period", select("period", 'name="first_period"', periods, form.first_period)),
    rooms.length ? field("room", "Room (optional)", select("room", 'name="room_id"', [["", "No room"], ...rooms.map((r) => [r.id, r.name])], form.room_id)) : "",
    "</div>",
    tick("double", "Double period", form.double, "This period and the next"),
    `<details class="classes"${named.length ? "" : " open"}><summary>${named.length ? `Classes: ${esc(named.join(", "))}` : "Choose the class"}</summary>`,
    '<p class="quiet">Tick more than one for a combined lesson. It is one booking for the teacher.</p><div class="ticks">',
    index.classes.map((c) =>
      `<label class="tick"><input type="checkbox" name="class_group_ids" value="${c.id}"${form.class_group_ids.includes(c.id) ? " checked" : ""}> <span>${esc(c.name)}</span></label>`).join(""),
    "</div></details>",
    tick("split", "Elective split", form.split, "The class divides between two subjects in this period"),
    '<div class="actions"><button type="submit">Save</button>',
    form.lesson_id ? button("remove", "Remove") + button("beside", "Add another subject in this period") : "",
    button("cancel", "Cancel"),
    "</div></form>",
  ].join("");
}

function versionLine(index) {
  const p = index.published;
  if (!p) return "Nothing has been published for this term yet.";
  if (p.staff_only) {
    return "Teachers see the timetable as it was before drafts were added. Parents see nothing until you publish.";
  }
  return `Version ${p.number} was published on ${dayFirst(p.at)} by ${p.by}.${index.has_changes ? " The draft has changes since then." : ""}`;
}

/** Draft or published, what is live, and what can be done with the draft. */
export function bar(state) {
  const { index, draft, version } = state;
  const which = (value, label) => button("source", label, `data-draft="${value ? "yes" : ""}" aria-pressed="${!version && draft === value}"`);
  return [
    '<section class="card draft-bar" aria-label="The draft">',
    `<div class="switch" role="group" aria-label="Which timetable">${which(true, "Draft")}${index.published ? which(false, "Published") : ""}</div>`,
    `<p>${esc(versionLine(index))}</p>`,
    version ? `<p><strong>You are looking at version ${esc(version)}.</strong></p>` : "",
    '<div class="actions">',
    draft && !version ? [
      index.has_bell ? button("fill", "Fill the rest") : "",
      index.last_fill ? button("undo-fill", "Undo the auto-fill", `title="${esc(count(index.last_fill.placed, "lesson"))}"`) : "",
      index.has_changes ? button("publish", "Publish", 'class="btn-primary"') : "",
    ].join("") : "",
    index.published ? button("versions", "Earlier versions") : "",
    `<a class="btn" href="/timetable/setup/?term=${esc(index.term_id)}">Periods, targets and rooms</a>`,
    "</div></section>",
  ].join("");
}

export function publishPanel(index) {
  return [
    '<section class="card" data-panel="publish"><h2 tabindex="-1" data-form-title>Publish this timetable?</h2>',
    `<p>Every teacher will see it, and parents will see their own child's class, for ${esc(index.terms.find((t) => t.term_id === index.term_id).term)}. `,
    "Changes you make afterwards stay in the draft until you publish again.</p>",
    `<div class="actions">${button("publish-now", "Publish now", 'class="btn-primary"')}${button("close-panel", "Not yet")}</div></section>`,
  ].join("");
}

export function versionsPanel(versions) {
  const rows = versions.map((v) =>
    `<li><span>Version ${v.number}, ${dayFirst(v.at)}${v.by ? `, ${esc(v.by)}` : ""}, ${count(v.lessons, "lesson")}` +
    `${v.staff_only ? ", staff only" : ""}</span> ${button("open-version", "Open", `data-version="${v.number}" aria-label="Open version ${v.number}"`)}</li>`);
  return `<section class="card" data-panel="versions"><h2 tabindex="-1" data-form-title>Published versions</h2>` +
    `<ul class="plain rows">${rows.join("")}</ul><div class="actions">${button("close-panel", "Close")}</div></section>`;
}

/** What "Fill the rest" would do. Nothing is saved until "Place these lessons". */
export function fillPanel(preview) {
  const n = preview.lessons.length;
  const missed = preview.missed.reduce((sum, m) => sum + m.periods, 0);
  return [
    '<section class="card" data-panel="fill"><h2 tabindex="-1" data-form-title>Fill the rest: preview</h2>',
    `<p>${n ? `This would place ${count(n, "lesson")}. Nothing has been saved yet, and no lesson already placed would move.` : missed ? "Nothing more can be placed." : "Every period in your targets is already placed."}</p>`,
    missed ? `<h3>Could not place ${count(missed, "period")}</h3>${list(preview.missed.map((m) => m.says))}` : "",
    preview.warnings.length ? `<details><summary>${count(preview.warnings.length, "warning")}</summary>${list(preview.warnings)}</details>` : "",
    n ? `<details><summary>See the lessons</summary>${list(preview.lessons.map((l) => l.says))}</details>` : "",
    `<div class="actions">${n ? button("fill-now", `Place ${n === 1 ? "this lesson" : `these ${n} lessons`}`, 'class="btn-primary"') : ""}${button("close-panel", n ? "Cancel" : "Close")}</div></section>`,
  ].join("");
}

/** Placed against target for one class. */
export function targets(rows) {
  const some = rows.filter((r) => r.target || r.placed);
  if (!some.length) return "";
  const body = some.map((r) => {
    const tag = r.placed === r.target ? '<span class="label label-ok">Done</span>'
      : r.placed > r.target ? `<span class="label label-warn">${r.target ? `${r.placed - r.target} over` : "No target"}</span>`
        : `<span class="label label-warn">${r.target - r.placed} to place</span>`;
    return `<li><span>${esc(r.subject)}</span><span>${r.placed} of ${r.target}</span>${tag}</li>`;
  });
  return `<section data-panel="targets"><h2>Periods a week</h2><ul class="plain rows">${body.join("")}</ul></section>`;
}

/** "Copied 12 lessons from 2026/2027 First term." and what was left behind. */
export function copiedSentence(done) {
  const left = [
    [done.skipped_class, "in a class no longer in use"], [done.skipped_subject, "of a subject no longer taught"],
    [done.skipped_teacher, "by a teacher who has left"], [done.skipped_period, "in a period this term does not have"],
  ].filter(([n]) => n).map(([n, why]) => `${n} ${why}`);
  const base = `Copied ${count(done.copied, "lesson")} from ${done.from_term}.`;
  return left.length ? `${base} Left behind: ${left.join("; ")}.` : base;
}
