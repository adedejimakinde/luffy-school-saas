/** `/assignments/mine/`: everything it draws. Pure, so all of it is testable. */

import { fileList, trayPart } from "../assignments/files.js";
import { REFUSAL } from "../shared/api.js";
import { counted, said } from "../shared/words.js";
import { emptyState, esc, keepTogether } from "../web/html.js";

export const TABS = [["due", "Due"], ["submitted", "Submitted"], ["returned", "Returned"], ["read", "Notes"]];
const EMPTY = {
  due: ["Nothing is due", "New assignments from the school will be here."],
  submitted: ["Nothing is waiting to be marked", "Work you have submitted stays here until it is returned."],
  returned: ["Nothing has been returned yet", "Marks and comments will be here once the teacher returns them."],
  read: ["No notes yet", "Notes from the school will be here."],
};
export const LOST = "Not submitted yet: the connection dropped. What you typed and chose is still here. Try again.";

const label = (tone, words) => `<span class="label label-${tone}">${words}</span>`;

function labelsOf(item) {
  if (item.state === "returned") return "";
  if (item.missed) return label("stop", "Not submitted");
  if (item.late) return label("warn", "Late");
  if (item.state === "due" && item.due && item.due.passed && item.late_allowed && !item.in_class) return label("warn", "Overdue");
  return "";
}

function row(child, item) {
  const about = [item.subject, item.in_class ? "Marked in class" : "", item.due ? `due ${item.due.said}` : item.state === "read" ? item.posted_at : ""];
  return [
    `<li><a class="hw-row" href="#${esc(child)}/${esc(item.id)}">`,
    `<span class="hw-split"><span class="hw-title">${esc(keepTogether(item.title))}</span> ${item.mark ? `<strong>${esc(item.mark)}</strong>` : ""}</span>`,
    `<span class="hint">${esc(about.filter(Boolean).join(", "))}</span>`,
    labelsOf(item) ? `<span>${labelsOf(item)}</span>` : "",
    "</a></li>",
  ].join("");
}

function top(home, child) {
  if (home.kind === "pupil") {
    return `<div class="hw-split"><p class="hint">${esc(child.name)}${child.class_name ? `, ${esc(keepTogether(child.class_name))}` : ""}</p><button type="button" class="btn-quiet" data-action="sign-out">Sign out</button></div>`;
  }
  if (home.children.length < 2) {
    return `<p class="hint">${esc(child.name)}${child.class_name ? `, ${esc(keepTogether(child.class_name))}` : ""}</p>`;
  }
  const button = (c) =>
    `<button type="button" data-action="child" data-child="${esc(c.id)}" aria-pressed="${c.id === child.id}">${esc(c.name)}</button>`;
  return `<div class="sf-tabs" role="group" aria-label="Which child">${home.children.map(button).join("")}</div>`;
}

export function listPage({ home, child, items, tab }) {
  if (!child) {
    return `<section data-state="list"><h1>Assignments</h1>${emptyState({ key: "children", title: "No child is linked to you here", text: "Ask the school office to link your account to your child." })}</section>`;
  }
  const counts = Object.fromEntries(TABS.map(([key]) => [key, items.filter((i) => i.state === key).length]));
  const shown = items.filter((i) => i.state === tab);
  const button = ([key, words]) =>
    `<button type="button" data-action="tab" data-tab="${key}" aria-pressed="${key === tab}">${words}${counts[key] ? ` (${counts[key]})` : ""}</button>`;
  return [
    '<section data-state="list"><h1>Assignments</h1>',
    top(home, child),
    `<div class="sf-tabs" role="group" aria-label="Which assignments">${TABS.map(button).join("")}</div>`,
    child.class_name
      ? shown.length
        ? `<ul class="hw-rows">${shown.map((i) => row(child.id, i)).join("")}</ul>`
        : emptyState({ key: tab, title: EMPTY[tab][0], text: EMPTY[tab][1] })
      : emptyState({ key: "class", title: "Not in a class this term", text: "Assignments will be here once the school places this child in a class." }),
    "</section>",
  ].join("");
}

function result(p) {
  const r = p.result;
  if (!r) return "";
  return [
    `<section class="card hw-card" data-part="result"><h2>Mark</h2><p class="hw-mark">${esc(r.mark)} out of ${esc(r.out_of)}</p>`,
    r.comment ? `<p class="hw-text">${esc(r.comment)}</p>` : "",
    `<p class="hint">Returned ${esc(r.at)}.${r.for_version ? " This was for work you have since replaced. The new work is still to be marked." : ""}</p></section>`,
  ].join("");
}

function submitted(p) {
  const w = p.work;
  if (!w) return "";
  return [
    `<section class="card hw-card" data-part="work"><h2>Submitted${w.late ? ` ${label("warn", "Late")}` : ""}</h2>`,
    `<p class="hint">The school has it: ${esc(w.at)}${w.by_parent ? `, sent by ${esc(w.by_parent)}` : ""}.${w.version > 1 ? ` This is version ${esc(w.version)}.` : ""}</p>`,
    w.text ? `<p class="hw-text">${esc(w.text)}</p>` : "",
    fileList(w.files),
    "</section>",
  ].join("");
}

export const filesPart = (files, max) =>
  trayPart(files, {
    max, accept: ".pdf,.jpg,.jpeg,.png,image/jpeg,image/png", choose: "Choose photos or a PDF",
    hint: `Up to ${max} photos or PDFs. Photos are made smaller before they are sent.`,
  });

export function endPart({ sending = false, busy = false, problem = "", again = false } = {}) {
  const words = sending ? "Submitting..." : busy ? "Waiting for your files" : again ? "Submit again" : "Submit";
  return `${problem ? `<p class="problem" role="alert">${esc(problem)}</p>` : ""}<button type="submit"${sending || busy ? " disabled" : ""}>${words}</button>`;
}

function answer(p, form) {
  if (!p.can_send) return p.why_not ? `<p class="hw-card">${esc(p.why_not)}</p>` : "";
  if (p.work && !form.open) return '<p class="hw-card"><button type="button" data-action="replace">Replace your work</button></p>';
  return [
    `<form class="card hw-card hw-form" data-form="work" novalidate><h2>${p.work ? "Replace your work" : "Your work"}</h2>`,
    p.work ? '<p class="hint">The teacher marks the latest. What you sent before is kept.</p>' : "",
    p.answer_by === "typed"
      ? `<label class="field">Your answer<textarea name="text" rows="8" maxlength="20000">${esc(form.text)}</textarea></label>`
      : `<div data-part="files">${filesPart(form.files, form.max)}</div>`,
    `<div data-part="end">${endPart({ ...form, again: Boolean(p.work) })}</div></form>`,
  ].join("");
}

export function postPage({ post: p, form, note = "" }) {
  const about = [p.subject, p.teacher, p.posted_at].filter(Boolean).join(", ");
  return [
    `<section data-state="post"><p><a class="hw-back" href="#${esc(p.child.id)}">Back to assignments</a></p>`,
    `<h1>${esc(p.title)}</h1><p class="hint">${esc(p.child.name)}. ${esc(about)}.</p>`,
    said(note, ""),
    p.due ? `<p><strong>Due ${esc(p.due.said)}</strong> ${labelsOf(p)}</p>` : "",
    p.max_mark ? `<p class="hint">Marked out of ${esc(p.max_mark)}.${p.in_class ? " Done in class: there is nothing to submit here." : p.late_allowed ? " Late work is accepted, and marked as late." : ""}</p>` : "",
    p.text ? `<p class="hw-text">${esc(p.text)}</p>` : "",
    fileList(p.files),
    result(p),
    submitted(p),
    answer(p, form),
    "</section>",
  ].join("");
}

/** What is missing before anything is asked of the server, or "". */
export function whatIsMissing(p, form) {
  if (p.answer_by === "typed") return form.text.trim() ? "" : "Type your answer first.";
  if (!form.files.length) return "Take a photo of your work, or choose a file, first.";
  if (form.files.some((f) => f.state === "refused")) return "Remove the file that could not be used, then submit.";
  if (form.files.some((f) => f.state === "lost")) return `${counted(form.files.filter((f) => f.state === "lost").length, "file has", "files have")} not gone up yet. Press Try again above.`;
  return "";
}

export function signInPage({ portal = "", problem = "", busy = false, number = "", note = "" } = {}) {
  return [
    '<section data-state="sign-in"><h1>Assignments</h1>',
    said(note, ""),
    '<form class="card hw-form hw-narrow" data-form="sign-in" autocomplete="off" novalidate>',
    "<h2>Pupils</h2>",
    `<label class="field">Admission number<input name="admission_number" autocapitalize="characters" autocorrect="off" spellcheck="false" value="${esc(number)}"></label>`,
    '<label class="field">PIN<input name="pin" type="password" inputmode="numeric" autocomplete="off"><span class="hint">The 8 numbers on this term&#39;s exam slip.</span></label>',
    problem ? `<p class="problem" role="alert">${esc(problem)}</p>` : "",
    `<button type="submit"${busy ? " disabled" : ""}>${busy ? "Signing in..." : "Sign in"}</button>`,
    '<p class="hint">You stay signed in on this phone for 30 days. On a phone that is not yours, sign out when you finish.</p>',
    "</form>",
    `<p>Parents ${portal ? `<a href="//${esc(portal)}/sign-in/">sign in with their own account</a>` : "sign in with their own account"}, then open Assignments.</p>`,
    "</section>",
  ].join("");
}

export function refused(refusal) {
  const says = (title, text) =>
    `<section class="state state-refused" role="alert" data-state="${esc(refusal)}"><h1>${title}</h1><p>${text}</p><p><button type="button" data-action="reload">Try again</button></p></section>`;
  if (refusal === REFUSAL.NOT_HERE) return says("This is not here", "It may have been taken down. <a href=\"#\">See all assignments</a>.");
  return says("This page could not be loaded", "Check your connection. Anything you typed is still here.");
}
