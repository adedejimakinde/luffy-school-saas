/** Send to CA: the part, the old and new marks, and the yes. The words are `test-results/states.js`'s. Pure. */

import { counted, said } from "../shared/words.js";
import { esc, keepTogether } from "../web/html.js";

const WILL = {
  new: ["ok", "New"], replace: ["warn", "Will be replaced"], same: ["", "The same"], kept: ["", "Kept"],
  locked: ["stop", "Locked"], no_mark: ["", "No mark"],
};
const cell = (n) => (n === null || n === undefined ? "None" : esc(n));

function line(l) {
  const [tone, words] = WILL[l.will];
  return [
    `<tr><td data-label="Name">${esc(l.name)}</td><td data-label="Assignment" class="num">${cell(l.earned)}</td>`,
    `<td data-label="CA mark" class="num">${cell(l.mark)}</td><td data-label="In CA now" class="num">${cell(l.current)}</td>`,
    `<td data-label="What happens"><span class="label${tone ? ` label-${tone}` : ""}">${words}</span></td></tr>`,
  ].join("");
}

export const toWrite = (preview) => (preview.counts.new || 0) + (preview.counts.replace || 0);

export function caPage(post, { parts, preview = null, existing = "keep", partId = null, confirming = false, sent = null, busy = false, problem = "" }) {
  const back = `<p><a class="hw-back" href="#post/${esc(post.id)}">Back to ${esc(keepTogether(post.title))}</a></p>`;
  const top = `<section data-state="ca">${back}<h1>Send to CA</h1><p class="hint">${esc(keepTogether([post.title, post.class_name, post.subject].join(", ")))}</p>${said("", problem)}`;
  if (sent) {
    return [
      top, `<p class="msg" role="status">${esc(sent.detail)}</p>`,
      sent.not_sent.length ? `<h2>Not sent</h2><ul class="hw-history">${sent.not_sent.map((s) => `<li>${esc(s)}</li>`).join("")}</ul>` : "",
      "</section>",
    ].join("");
  }
  if (!parts.length) return `${top}<p class="blank">This subject has no CA part these marks can go into this term. The parts are set on Teaching.</p></section>`;
  const radio = (value, words, hint) =>
    `<label class="sf-tick"><input type="radio" name="existing" value="${value}"${existing === value ? " checked" : ""}> <span>${words} <span class="hint">${hint}</span></span></label>`;
  const form = [
    '<form class="hw-form" data-form="ca-preview" novalidate>',
    `<label class="field">CA part<select name="part">${parts.map((p) => `<option value="${esc(p.id)}"${p.id === partId ? " selected" : ""}>${esc(p.name)}, out of ${esc(p.max_score)}</option>`).join("")}</select></label>`,
    `<fieldset class="sf-ticks"><legend>Where there is a mark in it already</legend>${radio("keep", "Keep that mark", "Nothing they have is changed.")}${radio("replace", "Replace it with this one", "You see the old and the new first.")}</fieldset>`,
    '<p class="hint">Marks are scaled to the part, to the nearest whole mark, halves up. Anybody with no mark gets none, not a zero.</p>',
    `<button type="submit"${busy ? " disabled" : ""}>Preview</button></form>`,
  ].join("");
  return `${top}${form}${preview ? previewPart(post, preview, { confirming, busy }) : ""}</section>`;
}

function previewPart(post, preview, { confirming, busy }) {
  const n = toWrite(preview);
  const c = preview.counts;
  const table = `<table class="stack"><thead><tr><th>Name</th><th class="num">Assignment</th><th class="num">CA mark</th><th class="num">In CA now</th><th>What happens</th></tr></thead><tbody>${preview.lines.map(line).join("")}</tbody></table>`;
  const says = [
    `${c.new || 0} new`, `${c.replace || 0} replaced`, `${(c.kept || 0) + (c.same || 0)} left as they are`, `${c.no_mark || 0} with no mark`,
    c.locked ? `${c.locked} locked` : "",
  ].filter(Boolean).join(", ");
  const head = `<h2>What will happen</h2><p class="hint">Nothing is written until you send. ${esc(preview.part.name)} is out of ${esc(preview.part.max_score)}, and this assignment is out of ${esc(preview.out_of)}.</p>`;
  const end = !n
    ? '<p class="hint">There is nothing to write.</p>'
    : confirming
      ? [
        '<form class="card hw-form hw-card" data-form="ca-send">',
        `<p>Send ${counted(n, "mark")} to ${esc(preview.part.name)}? They go onto the marking sheet like any mark you type, and reach report cards only through the class&#39;s results.</p>`,
        preview.replaces
          ? `<label class="sf-tick"><input type="checkbox" name="confirm_replace" required> <span>Replace the ${counted(preview.replaces, "mark")} already in ${esc(preview.part.name)}, old and new shown above</span></label>`
          : "",
        `<div class="actions"><button type="submit"${busy ? " disabled" : ""}>Send ${counted(n, "mark")}</button><button type="button" class="btn-quiet" data-action="keep">Go back</button></div></form>`,
      ].join("")
      : `<p><button type="button" class="btn-primary" data-action="ask-send">Send ${counted(n, "mark")}</button></p>`;
  return `${head}${table}<p>${esc(says)}.</p>${end}`;
}

/** What the preview showed, by pupil: the server writes nothing if any of it has moved since. */
export const shownIn = (preview) =>
  Object.fromEntries(preview.lines.map((l) => [l.id, { earned: l.earned, mark: l.mark, current: l.current, version: l.version }]));
