/** One post as staff read it, its list of pupils, and one pupil's work to mark. Pure. */

import { counted, said } from "../shared/words.js";
import { esc, keepTogether } from "../web/html.js";
import { fileList } from "./files.js";
import { countsInWords } from "./post.js";

const PICTURE = new Set(["jpg", "png"]);
const label = (tone, words) => `<span class="label label-${tone}">${esc(words)}</span>`;

export const toReturn = (post) => post.pupils.filter((p) => p.mark !== null && !p.returned);
/** There is something of theirs to mark now. */
const waits = (post, p) => p.mark === null && (post.answer_by === "in_class" || p.state !== "none");

const FILTERS = {
  all: ["All", () => true],
  mark: ["To mark", waits],
  late: ["Late", (post, p) => p.state === "late"],
  none: ["Not submitted", (post, p) => p.state === "none"],
};

/** The next pupil down the list with something to mark, going round from the end. */
export function nextToMark(post, after) {
  const at = post.pupils.findIndex((p) => p.id === after);
  return [...post.pupils.slice(at + 1), ...post.pupils.slice(0, Math.max(at, 0))].find((p) => waits(post, p)) || null;
}

function pupilRow(post, p) {
  const about = [
    p.state === "none" ? "" : p.at ? `Sent ${p.at}` : "", p.by_parent ? `by ${p.by_parent}` : "",
    p.version > 1 ? `version ${p.version}` : "", p.moved ? "no longer in this class" : "",
  ].filter(Boolean).join(", ");
  const labels = [
    p.state === "none" ? label("stop", "Not submitted") : p.state === "late" ? label("warn", "Late") : "",
    waits(post, p) && p.state !== "in_class" ? label("brand", "To mark") : "",
    p.returned ? label("ok", "Returned") : p.mark !== null ? label("brand", "Marked, not returned") : "",
  ].join("");
  const inside = [
    `<span class="hw-split"><span class="hw-title">${esc(p.name)}</span> ${p.mark !== null ? `<strong>${esc(p.mark)} out of ${esc(post.max_mark)}</strong>` : ""}</span>`,
    about ? `<span class="hint">${esc(about)}</span>` : "",
    labels ? `<span>${labels}</span>` : "",
  ].join("");
  return p.state === "none"
    ? `<li><div class="hw-row">${inside}</div></li>`
    : `<li><a class="hw-row" href="#post/${esc(post.id)}/${esc(p.id)}">${inside}</a></li>`;
}

function roster(post, filter) {
  if (post.kind !== "assignment") return "";
  if (!post.pupils.length) return `<h2>${esc(cap(post.children_word))}</h2><p class="blank">Nobody is placed in this class this term.</p>`;
  const keys = Object.keys(FILTERS).filter((k) => k === "all" || post.pupils.some((p) => FILTERS[k][1](post, p)));
  const on = keys.includes(filter) ? filter : "all";
  const shown = post.pupils.filter((p) => FILTERS[on][1](post, p));
  const button = (k) =>
    `<button type="button" data-action="filter" data-filter="${k}" aria-pressed="${k === on}">${FILTERS[k][0]} (${post.pupils.filter((p) => FILTERS[k][1](post, p)).length})</button>`;
  return [
    `<h2>${esc(cap(post.children_word))}</h2><p class="hint">${esc(countsInWords(post))}</p>`,
    keys.length > 1 ? `<div class="sf-tabs" role="group" aria-label="Show">${keys.map(button).join("")}</div>` : "",
    `<ul class="hw-rows">${shown.map((p) => pupilRow(post, p)).join("")}</ul>`,
  ].join("");
}

const cap = (words) => words.charAt(0).toUpperCase() + words.slice(1);

function changing(post, asking, busy) {
  if (!post.mine || post.taken_down) return "";
  const off = busy ? " disabled" : "";
  if (asking === "due") {
    return `<form class="card hw-form hw-card" data-form="due" novalidate><label class="field">New due date<input type="datetime-local" name="due" value="${esc(post.due ? post.due.field : "")}"></label><div class="actions"><button type="submit"${off}>Move it</button><button type="button" class="btn-quiet" data-action="keep">Leave it</button></div></form>`;
  }
  if (asking === "down") {
    return `<div class="card hw-card"><p>Take this down? ${esc(cap(post.children_word))} and their parents will stop seeing it, and no more work can be sent in. Nothing is deleted, but it cannot be put back.</p><div class="actions"><button type="button" class="btn-primary" data-action="take-down"${off}>Take it down</button><button type="button" class="btn-quiet" data-action="keep">Leave it</button></div></div>`;
  }
  return [
    '<div class="actions hw-card">',
    post.kind === "note" ? "" : `<button type="button" data-action="ask-due">${post.due ? "Move the due date" : "Set a date"}</button>`,
    '<button type="button" class="btn-quiet" data-action="ask-down">Take it down</button></div>',
  ].join("");
}

export function postPage(post, { filter = "all", asking = "", busy = false, note = "", problem = "", back = "" } = {}) {
  const answers = { upload: "They upload photos or a PDF", typed: "They type an answer", in_class: "Marked in class" }[post.answer_by];
  const about = [
    answers, post.max_mark ? `out of ${post.max_mark}` : "", post.late_allowed ? "late work accepted" : "",
  ].filter(Boolean).join(", ");
  const n = toReturn(post).length;
  const marked = post.pupils.some((p) => p.mark !== null);
  const next = post.mine && post.kind === "assignment" ? nextToMark(post, null) : null;
  return [
    `<section data-state="post"><p><a class="hw-back" href="#${esc(back)}">Back to assignments</a></p>`,
    `<h1>${esc(post.title)}</h1>`,
    `<p class="hint">${esc(keepTogether([post.class_name, post.subject, `posted by ${post.by}`, post.posted_at].filter(Boolean).join(", ")))}.</p>`,
    said(note, problem),
    post.taken_down ? `<p>${label("stop", "Taken down")}</p>` : "",
    post.due ? `<p><strong>Due ${esc(post.due.said)}</strong></p>` : "",
    about ? `<p class="hint">${esc(about)}.</p>` : "",
    post.text ? `<p class="hw-text">${esc(post.text)}</p>` : "",
    fileList(post.files),
    changing(post, asking, busy),
    next || (post.mine && n) || (post.may_send_to_ca && marked)
      ? [
        '<div class="actions hw-card">',
        next ? `<a class="btn btn-primary" href="#post/${esc(post.id)}/${esc(next.id)}">Start marking</a>` : "",
        post.mine && n ? `<button type="button" class="${next ? "" : "btn-primary"}" data-action="return"${busy ? " disabled" : ""}>Return ${counted(n, "mark")}</button>` : "",
        post.may_send_to_ca && marked ? `<a class="btn" href="#post/${esc(post.id)}/ca">Send to CA</a>` : "",
        "</div>",
        post.mine && n ? `<p class="hint">Marks are seen by nobody at home until you return them.</p>` : "",
      ].join("")
      : "",
    roster(post, filter),
    post.history.length ? `<ul class="hw-history">${post.history.map((h) => `<li>${esc(h)}</li>`).join("")}</ul>` : "",
    "</section>",
  ].join("");
}

// -- one pupil -----------------------------------------------------------------------------

function versionPart(v) {
  const photos = v.files.filter((f) => f.url && PICTURE.has(f.file_type));
  const rest = v.files.filter((f) => !photos.includes(f));
  return [
    `<p class="hint">Version ${esc(v.version)}, sent ${esc(v.at)} by ${esc(v.by)}. ${v.late ? label("warn", "Late") : ""}</p>`,
    v.text ? `<p class="hw-text">${esc(v.text)}</p>` : "",
    photos.length
      ? `<ul class="hw-photos">${photos.map((f, i) => `<li><img src="${esc(f.url)}" alt="Photo ${i + 1} of the work" loading="lazy"><a href="${esc(f.url)}" download="${esc(f.name)}">Save ${esc(f.name)}</a></li>`).join("")}</ul>`
      : "",
    fileList(rest),
  ].join("");
}

export function pupilPage(post, work, { form, busy = false, note = "", problem = "" }) {
  const p = work.pupil;
  const [latest, ...before] = work.versions;
  const old = work.marks.length > 1 || (work.marks.length === 1 && p.mark === null) ? work.marks.filter((m, i) => i > 0 || p.mark === null) : [];
  return [
    `<section data-state="pupil"><p><a class="hw-back" href="#post/${esc(post.id)}">Back to ${esc(keepTogether(post.title))}</a></p>`,
    `<h1>${esc(p.name)}</h1><p class="hint">${esc(keepTogether(`${post.title}, ${post.class_name}`))}</p>`,
    said(note, problem),
    latest ? versionPart(latest) : post.answer_by === "in_class" ? '<p class="hint">Marked in class: there is nothing here to read.</p>' : "",
    post.mine
      ? [
        '<form class="card hw-form hw-card" data-form="mark" novalidate>',
        `<label class="field hw-narrow">Mark out of ${esc(work.max_mark)}<input name="mark" inputmode="numeric" maxlength="3" autocomplete="off" value="${esc(form.mark)}"></label>`,
        `<label class="field">Comment (optional)<textarea name="comment" rows="3" maxlength="1000">${esc(form.comment)}</textarea></label>`,
        `<button type="submit"${busy ? " disabled" : ""}>${busy ? "Saving..." : "Save and go on"}</button>`,
        `<p class="hint">${p.returned ? "This mark has been returned. A new one is seen at home only once you return it too." : "Nobody at home sees it until you return it."}</p></form>`,
      ].join("")
      : p.mark !== null
        ? `<section class="card hw-card"><h2>Mark</h2><p class="hw-mark">${esc(p.mark)} out of ${esc(work.max_mark)}</p>${p.comment ? `<p class="hw-text">${esc(p.comment)}</p>` : ""}</section>`
        : "",
    before.length ? `<details class="hw-card"><summary>${counted(before.length, "earlier version")}</summary>${before.map(versionPart).join("")}</details>` : "",
    old.length
      ? `<h2>Earlier marks</h2><ul class="hw-history">${old.map((m) => `<li>${esc(m.mark)} out of ${esc(work.max_mark)}, ${esc(m.by)}, ${esc(m.at)}${m.version ? `, for version ${esc(m.version)}` : ""}${m.returned_at ? ", returned" : ""}.${m.comment ? ` ${esc(m.comment)}` : ""}</li>`).join("")}</ul>`
      : "",
    "</section>",
  ].join("");
}

/** The typed mark as a number, or the sentence that says what is wrong with it. */
export function markOf(typed, max) {
  const text = String(typed).trim();
  if (!text) return { problem: "Type a mark." };
  if (!/^\d{1,3}$/.test(text) || Number(text) > max) return { problem: `The mark is a whole number from 0 to ${max}.` };
  return { mark: Number(text) };
}
