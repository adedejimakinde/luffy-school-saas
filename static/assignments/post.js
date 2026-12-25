/** The form that posts a note, an assignment or a home activity. Pure, so all of it is testable. */

import { counted } from "../shared/words.js";
import { esc, keepTogether } from "../web/html.js";
import { trayPart } from "./files.js";

const ACCEPT = ".pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.jpg,.jpeg,.png,image/jpeg,image/png";
const KINDS = { assignment: "Assignment", note: "Note", activity: "Home activity" };
const HINTS = {
  assignment: "They send work in, or you mark it in class.",
  note: "Something to read. Nothing comes back and there is no mark.",
  activity: "Something to do at home. Nothing comes back and there is no mark.",
};
const ANSWERS = {
  upload: ["Upload", "Photos of written work, or a PDF"],
  typed: ["Typed answer", "They type it on the page"],
  in_class: ["Marked in class", "Nothing is sent in here. You enter the marks"],
};

export const kindsFor = (arm) => (arm && arm.nursery ? ["note", "activity"] : ["assignment", "note"]);
export const armOf = (form, overview) => overview.arms.find((a) => a.id === form.classId) || null;

export function blankForm(overview, classId = null) {
  const arm = overview.arms.find((a) => a.id === classId) || (overview.arms.length === 1 ? overview.arms[0] : null);
  return onArm({
    kind: "assignment", title: "", text: "", due: "", max: "", late: false, answer: "upload", problem: "", sending: false,
  }, arm);
}

/** The form after a class is chosen: its only subject, and a kind it can have. */
export function onArm(form, arm) {
  const kinds = kindsFor(arm);
  return {
    ...form,
    classId: arm ? arm.id : null,
    subjectId: arm && arm.subjects.length === 1 ? arm.subjects[0].id : null,
    kind: kinds.includes(form.kind) ? form.kind : kinds[0],
  };
}

const choice = (name, value, on, words, hint = "") =>
  `<label class="sf-tick"><input type="radio" name="${name}" value="${esc(value)}"${on ? " checked" : ""}> <span>${esc(words)}${hint ? ` <span class="hint">${esc(hint)}</span>` : ""}</span></label>`;

const option = (value, words, on) => `<option value="${esc(value)}"${on ? " selected" : ""}>${esc(words)}</option>`;

/** A select's options for classes, under each section's name where there is more than one. */
export function classOptions(classes, chosen) {
  const of = (list) => list.map((c) => option(c.id, c.name, c.id === chosen)).join("");
  const sections = [...new Set(classes.map((c) => c.section))];
  if (sections.length < 2) return of(classes);
  return sections.map((s) => `<optgroup label="${esc(s)}">${of(classes.filter((c) => c.section === s))}</optgroup>`).join("");
}

export const filesPart = (files, max) =>
  trayPart(files, { max, accept: ACCEPT, hint: `Optional. Up to ${max} files, 20 MB each: PDF, Word, Excel, PowerPoint, JPG or PNG.` });

/** What depends on the class and on the kind. */
export function whatPart(form, overview) {
  const arm = armOf(form, overview);
  if (!arm) return "";
  const subjects = arm.subjects.length === 1
    ? `<p class="hint">Subject: ${esc(arm.subjects[0].name)}</p>`
    : `<label class="field">Subject${arm.nursery ? " (optional)" : ""}<select name="subject"><option value="">${arm.nursery ? "None" : "Choose a subject"}</option>${arm.subjects.map((s) => option(s.id, s.name, s.id === form.subjectId)).join("")}</select></label>`;
  const kinds = `<fieldset class="sf-ticks"><legend>What is it?</legend>${kindsFor(arm).map((k) => choice("kind", k, k === form.kind, KINDS[k], HINTS[k])).join("")}</fieldset>`;
  return (arm.subjects.length ? subjects : "") + kinds;
}

/** The due date, the marks and how it is answered. */
export function workPart(form) {
  if (form.kind === "note") return "";
  const due = `<label class="field">Due${form.kind === "activity" ? " (optional)" : ""}<input type="datetime-local" name="due" value="${esc(form.due)}"></label>`;
  if (form.kind === "activity") return due;
  return [
    due,
    `<label class="field">Maximum mark<input name="max" inputmode="numeric" maxlength="3" autocomplete="off" value="${esc(form.max)}"><span class="hint">A whole number from 1 to 100.</span></label>`,
    `<fieldset class="sf-ticks"><legend>How do they answer?</legend>${Object.entries(ANSWERS).map(([k, [words, hint]]) => choice("answer", k, k === form.answer, words, hint)).join("")}</fieldset>`,
    form.answer === "in_class"
      ? ""
      : `<label class="sf-tick"><input type="checkbox" name="late"${form.late ? " checked" : ""}> <span>Accept late work <span class="hint">It is taken until you mark it, and shown as late.</span></span></label>`,
  ].join("");
}

export function endPart(form, busy) {
  const words = form.sending ? "Posting..." : busy ? "Waiting for the files" : "Post";
  return `${form.problem ? `<p class="problem" role="alert">${esc(form.problem)}</p>` : ""}<p class="hint">What it says cannot be changed once it is posted. You can move the due date, or take it down.</p><button type="submit"${form.sending || busy ? " disabled" : ""}>${words}</button>`;
}

export function formPage(form, overview, { files, busy }) {
  const arm = armOf(form, overview);
  return [
    '<section data-state="form"><p><a class="hw-back" href="#">Back to assignments</a></p><h1>Post to a class</h1>',
    '<form class="hw-form" data-form="post" novalidate>',
    `<label class="field">Class<select name="class">${arm ? "" : '<option value="">Choose a class</option>'}${classOptions(overview.arms, form.classId)}</select></label>`,
    `<div data-part="what">${whatPart(form, overview)}</div>`,
    `<label class="field">Title<input name="title" maxlength="120" autocomplete="off" value="${esc(form.title)}"></label>`,
    `<label class="field">What it says<textarea name="text" rows="6" maxlength="10000">${esc(form.text)}</textarea></label>`,
    `<div data-part="files">${filesPart(files, overview.max_files)}</div>`,
    `<div data-part="work">${workPart(form)}</div>`,
    `<div data-part="end">${endPart(form, busy)}</div></form></section>`,
  ].join("");
}

/** What is missing, in a sentence, before anything is asked of the server. */
export function whatIsMissing(form, overview, files) {
  const arm = armOf(form, overview);
  if (!arm) return "Choose a class.";
  if (!form.subjectId && !arm.nursery) return "Choose a subject.";
  if (!form.title.trim()) return "Give it a title.";
  if (!form.text.trim() && !files.length) return "Write something, or add a file.";
  if (files.some((f) => f.state === "refused")) return "Remove the file that could not be used, then post.";
  if (files.some((f) => f.state === "lost")) return `${counted(files.filter((f) => f.state === "lost").length, "file has", "files have")} not gone up yet. Press Try again above.`;
  if (form.kind !== "assignment") return "";
  if (!form.due) return "Choose the due date and time.";
  if (!/^\d{1,3}$/.test(form.max.trim()) || +form.max < 1 || +form.max > 100) return "Type the maximum mark: a whole number from 1 to 100.";
  return "";
}

/** The form as the server reads it: only what its kind has. */
export function payloadOf(form, files) {
  const work = form.kind === "assignment";
  return {
    kind: form.kind, class_id: form.classId, subject_id: form.subjectId, title: form.title, text: form.text, files,
    due: form.kind === "note" ? "" : form.due,
    max_mark: work ? Number(form.max) : null,
    answer_by: work ? form.answer : "",
    late_allowed: work && form.answer !== "in_class" && form.late,
  };
}

// -- the class's list ----------------------------------------------------------------------

/** "12 of 30 submitted, 2 late, 18 not submitted". */
export function countsInWords(p) {
  const c = p.counts;
  if (!c) return "";
  if (p.answer_by === "in_class") return `${c.marked} of ${c.in_class} marked`;
  return `${c.submitted} submitted, ${c.late} late, ${c.not_submitted} not submitted`;
}

function line(p) {
  const about = [p.subject, p.kind === "assignment" ? "" : KINDS[p.kind].toLowerCase(), p.due ? `due ${p.due.said}` : `posted ${p.posted_at}`];
  const waiting = p.counts && p.answer_by !== "in_class" && p.counts.to_mark;
  const labels = [
    p.taken_down ? '<span class="label label-stop">Taken down</span>' : "",
    waiting ? `<span class="label label-brand">${esc(p.counts.to_mark)} to mark</span>` : "",
  ].join("");
  return [
    `<li><a class="hw-row" href="#post/${esc(p.id)}"><span class="hw-title">${esc(keepTogether(p.title))}</span>`,
    `<span class="hint">${esc(about.filter(Boolean).join(", "))}</span>`,
    p.counts ? `<span>${esc(countsInWords(p))}</span>` : "",
    labels ? `<span>${labels}</span>` : "",
    "</a></li>",
  ].join("");
}

export function listPart({ posts, more }) {
  if (!posts.length) return '<p class="blank">Nothing has been posted to this class this term.</p>';
  return `<ul class="hw-rows">${posts.map(line).join("")}</ul>${more ? '<p><button type="button" data-action="older">Show older</button></p>' : ""}`;
}
