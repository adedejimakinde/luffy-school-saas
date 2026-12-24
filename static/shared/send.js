/** The "Share a file" form: what it shows, and what it sends. Pure, so all of it is testable. */

import { esc, keepTogether } from "../web/html.js";
import { kindOf, sizeOf } from "./received.js";

export const ACCEPT = ".pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.jpg,.jpeg,.png,image/jpeg,image/png";

/** The kinds of audience this person may choose, the likeliest first. */
export function audiencesFor({ classes = [], sees_everything = false }) {
  const staff = [["all_staff", "All staff"], ["roles", "Staff by role"], ["staff", "Chosen staff"]];
  if (!classes.length) return staff;
  const parents = [["parents", "Parents of a class"]];
  // A teacher shares with a class most; the office with everybody.
  return classes.length > 12 || sees_everything ? [...staff, ...parents] : [...parents, ...staff];
}

/** A new form. A teacher of one class has it chosen already. */
export function blankForm(overview) {
  return {
    files: [],
    title: "",
    message: "",
    audience: audiencesFor(overview)[0][0],
    classes: overview.classes.length === 1 ? [overview.classes[0].id] : [],
    roles: [],
    staff: [],
    byEmail: true,
    problem: "",
    sending: false,
  };
}

const STATES = {
  sending: "Sending it up",
  checking: "Being checked",
  ready: "Ready",
};

function chosenFile(f) {
  const about = f.state === "refused"
    ? `<span class="note">${esc(f.problem)}</span>`
    : `<span class="hint">${esc(f.state === "ready" ? `${kindOf(f.file_type)}, ${sizeOf(f.bytes)}. Ready` : `${STATES[f.state]}...`)}</span>`;
  return [
    `<li class="sf-chosen" data-file="${esc(f.id)}">`,
    `<span class="sf-chosen-text"><span class="sf-name">${esc(f.name)}</span>${about}</span>`,
    `<button type="button" class="btn-quiet" data-action="remove-file" data-file="${esc(f.id)}" aria-label="Remove ${esc(f.name)}">Remove</button>`,
    "</li>",
  ].join("");
}

export function filesPart({ files }, maxFiles = 5) {
  const room = files.length < maxFiles;
  const pick = (action, label, extra) =>
    `<label class="btn sf-pick">${label}<input type="file" data-pick="${action}" ${extra}></label>`;
  return [
    files.length ? `<ul class="sf-picked" role="status">${files.map(chosenFile).join("")}</ul>` : "",
    room
      ? `<div class="actions">${pick("photo", files.length ? "Take another photo" : "Take a photo", 'accept="image/jpeg" capture="environment"')}${pick("files", files.length ? "Add files" : "Choose files", `accept="${ACCEPT}" multiple`)}</div>`
      : "",
    `<p class="hint">${room ? `Up to ${maxFiles} files, 20 MB each: PDF, Word, Excel, PowerPoint, JPG or PNG.` : `That is ${maxFiles} files, the most one share can have.`}</p>`,
  ].join("");
}

const box = (name, value, label, on, hint = "") =>
  `<label class="sf-tick"><input type="checkbox" name="${name}" value="${esc(value)}"${on ? " checked" : ""}> <span>${esc(keepTogether(label))}${hint ? ` <span class="hint">${esc(hint)}</span>` : ""}</span></label>`;

const group = (legend, boxes) => `<fieldset class="sf-ticks"><legend>${legend}</legend>${boxes}</fieldset>`;

/** The classes, under the name of each section where there is more than one. */
function classesPart(form, classes) {
  const boxes = (list) => list.map((c) => box("classes", c.id, c.name, form.classes.includes(c.id))).join("");
  const sections = [...new Set(classes.map((c) => c.section))];
  if (sections.length < 2) return group("Which classes?", boxes(classes));
  const listed = sections.map((name) => group(esc(name), boxes(classes.filter((c) => c.section === name)))).join("");
  return `<fieldset class="sf-sections"><legend>Which classes?</legend>${listed}</fieldset>`;
}

/** The second question, which depends on the first: which classes, roles or people. */
export function whoPart(form, overview) {
  if (form.audience === "parents") return classesPart(form, overview.classes);
  if (form.audience === "roles") {
    return group("Which roles?", overview.roles.map((r) => box("roles", r.value, r.label, form.roles.includes(r.value))).join(""));
  }
  if (form.audience === "staff") {
    return group("Who?", overview.staff.map((p) => box("staff", p.id, p.name, form.staff.includes(p.id), p.roles)).join(""));
  }
  return `<p class="hint">Everybody on your school&#39;s staff who can sign in.</p>`;
}

export function sendPage(form, overview) {
  const radios = audiencesFor(overview)
    .map(([value, label]) =>
      `<label class="sf-tick"><input type="radio" name="audience" value="${value}"${form.audience === value ? " checked" : ""}> <span>${label}</span></label>`)
    .join("");
  return [
    '<section data-state="send">',
    '<p><button type="button" class="btn-quiet sf-back" data-action="home">Back to shared files</button></p>',
    "<h1>Share a file</h1>",
    '<form class="sf-form" data-send novalidate>',
    `<div data-part="files">${filesPart(form, overview.max_files)}</div>`,
    `<label class="field">Title<input name="title" maxlength="120" autocomplete="off" value="${esc(form.title)}"></label>`,
    `<fieldset class="sf-ticks"><legend>Who is it for?</legend>${radios}</fieldset>`,
    overview.no_class ? `<p class="hint">${esc(overview.no_class)}</p>` : "",
    `<div data-part="who">${whoPart(form, overview)}</div>`,
    `<label class="field">Message (optional)<textarea name="message" rows="3" maxlength="2000">${esc(form.message)}</textarea></label>`,
    `<label class="sf-tick"><input type="checkbox" name="by_email"${form.byEmail ? " checked" : ""}> <span>Email them that it is here <span class="hint">The file is not attached. They sign in to open it.</span></span></label>`,
    `<div data-part="end">${endPart(form)}</div>`,
    "</form></section>",
  ].join("");
}

export function endPart(form) {
  const busy = form.sending || form.files.some((f) => f.state === "sending" || f.state === "checking");
  return [
    form.problem ? `<p class="problem" role="alert">${esc(form.problem)}</p>` : "",
    `<p class="actions"><button type="submit"${busy ? " disabled" : ""}>${form.sending ? "Sharing..." : busy ? "Waiting for the file" : "Share"}</button></p>`,
  ].join("");
}

/** What is missing, in a sentence, before anything is asked of the server. */
export function whatIsMissing(form) {
  if (!form.files.length) return "Take a photo or choose a file first.";
  if (form.files.some((f) => f.state === "refused")) return "Remove the file that could not be used, then share.";
  if (!form.title.trim()) return "Give it a title, so people know what it is.";
  if (form.audience === "parents" && !form.classes.length) return "Choose at least one class.";
  if (form.audience === "roles" && !form.roles.length) return "Choose at least one role.";
  if (form.audience === "staff" && !form.staff.length) return "Choose at least one member of staff.";
  return "";
}

/** The form as the server reads it: only the half of "who" that was chosen. */
export function payloadOf(form) {
  const only = (name, list) => (form.audience === name ? list : []);
  return {
    title: form.title,
    message: form.message,
    audience: form.audience,
    classes: only("parents", form.classes),
    roles: only("roles", form.roles),
    staff: only("staff", form.staff),
    files: form.files.map((f) => ({ key: f.key, name: f.name })),
    by_email: form.byEmail,
  };
}

/** A title from a document's own name. A camera's ("IMG_2041", "image") says nothing, so none. */
export function titleFrom(name) {
  const stem = String(name).replace(/\.[A-Za-z0-9]{1,5}$/, "").replace(/[_]+/g, " ").trim();
  return /^(img|image|dsc|pxl|photo|picture|scan|screenshot|whatsapp|document|doc|untitled)?[\s\d().:-]*(at)?[\s\d().:-]*$/i.test(stem)
    ? "" : stem.slice(0, 120);
}

