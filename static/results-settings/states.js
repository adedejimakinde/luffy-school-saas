/**
 * Every screen of the results settings, as a pure function of an API body and what has
 * been typed. The marks each grade covers, the positions after a tie and which results a
 * change reaches are all the server's: nothing is worked out here.
 */

import { dayFirst, esc, keepTogether } from "../web/html.js";

const held = (text) => keepTogether(esc(text));

/** "88 is 1st, 61 is 2nd, 61 is 2nd, 50 is 4th". */
const placed = (example) => example.map((p) => `${esc(p.score)} is ${esc(p.position)}`).join(", ");

function bandRow(band, i) {
  const field = (name, label, attributes) =>
    `<label class="field" for="${name}-${i}"><span>${label}</span><input id="${name}-${i}" name="${name}_${i}" value="${esc(band[name])}" ${attributes}></label>`;
  return [
    `<li class="band" data-band="${i}">`,
    field("letter", "Grade", 'maxlength="12" autocomplete="off"'),
    field("minimum", "Starts from", 'inputmode="decimal" autocomplete="off"'),
    field("remark", "Remark", 'maxlength="60" autocomplete="off"'),
    `<button type="button" data-action="remove" data-band="${i}" aria-label="Remove grade ${esc(band.letter) || i + 1}">Remove</button>`,
    "</li>",
  ].join("");
}

function tieChoice(choice, chosen) {
  return [
    `<label class="choice"><input type="radio" name="tie_rule" value="${esc(choice.value)}"${choice.value === chosen ? " checked" : ""}>`,
    `<span>${esc(choice.label)}<span class="hint">For example, ${placed(choice.example)}.</span></span></label>`,
  ].join("");
}

/** Who changed what, and when: the latest few, folded away until asked for. */
function changeLog(changes) {
  if (!changes.length) return "";
  // Both in the reader's own zone, so 00:30 in Lagos is on Lagos's day.
  const pad = (n) => String(n).padStart(2, "0");
  const when = (iso) => {
    const at = new Date(iso);
    return `${dayFirst(`${at.getFullYear()}-${pad(at.getMonth() + 1)}-${pad(at.getDate())}`)}, ${pad(at.getHours())}:${pad(at.getMinutes())}`;
  };
  return [
    '<details class="change-log"><summary>Recent changes</summary><ul>',
    ...changes.map((c) => `<li><span class="when">${esc(when(c.at))}</span> ${held(c.summary)} <span class="hint">by ${esc(c.by)}</span></li>`),
    "</ul></details>",
  ].join("");
}

/** The form. `draft` is what has been typed, `note` why it could not be checked or saved. */
export function settings({ draft, tie_choices = [], changes = [], note = null, saved = false } = {}) {
  return [
    '<section class="state state-settings" data-state="settings">',
    '<h1 tabindex="-1" data-focus>Grades and positions</h1>',
    saved ? '<p class="done" role="status">Saved.</p>' : "",
    '<form class="results-settings" data-form="settings" novalidate>',
    "<h2>Grade bands</h2>",
    '<p class="hint">Each grade starts from its own mark and runs up to the next grade. The lowest starts from 0.</p>',
    `<ol class="bands">${draft.bands.map(bandRow).join("")}</ol>`,
    '<button type="button" data-action="add">Add a grade</button>',
    "<h2>After a tie</h2>",
    '<fieldset><legend class="sr">What position follows two students who tie</legend>',
    tie_choices.map((choice) => tieChoice(choice, draft.tie_rule)).join(""),
    "</fieldset>",
    '<p class="hint">Used for class, subject and cumulative positions, on every broadsheet and report card.</p>',
    note ? `<p class="note" role="alert">${held(note)}</p>` : "",
    '<button type="submit" class="btn-primary">Preview changes</button>',
    "</form>",
    changeLog(changes),
    "</section>",
  ].join("");
}

/** What saving would do, and the button that saves it. */
export function preview({ preview: body, note = null } = {}) {
  const nothing = !body.bands_changed && !body.tie_changed;
  const mark = (changed) => (changed ? '<span class="label label-brand">Changed</span>' : '<span class="label">No change</span>');
  return [
    '<section class="state state-preview" data-state="preview">',
    '<h1 tabindex="-1" data-focus>Check before you save</h1>',
    `<h2>Grade bands ${mark(body.bands_changed)}</h2>`,
    '<table class="band-preview"><thead><tr><th scope="col">Grade</th><th scope="col">Marks</th><th scope="col">Remark</th></tr></thead><tbody>',
    ...body.bands.map((b) => `<tr><th scope="row">${esc(b.letter)}</th><td>${esc(b.covers)}</td><td>${esc(b.remark)}</td></tr>`),
    "</tbody></table>",
    `<h2>After a tie ${mark(body.tie_changed)}</h2>`,
    `<p>${esc(body.tie_label)}. For example, ${placed(body.example)}.</p>`,
    nothing
      ? '<p class="msg"><span>You have not changed anything, so there is nothing to save.</span></p>'
      : [
          "<h2>Which results change</h2>",
          `<p>${esc(body.reaches)}</p>`,
          body.classes.length ? `<ul class="reached">${body.classes.map((c) => `<li>${held(c)}</li>`).join("")}</ul>` : "",
          `<p>${esc(body.keeps)}</p>`,
        ].join(""),
    note ? `<p class="note" role="alert">${held(note)}</p>` : "",
    '<div class="actions">',
    nothing ? "" : '<button type="button" class="btn-primary" data-action="save">Save these settings</button>',
    '<button type="button" data-action="edit">Go back and edit</button>',
    "</div></section>",
  ].join("");
}

function plain(state, title, text) {
  return `<section class="state state-${state}" data-state="${state}"><h1>${title}</h1><p>${text}</p></section>`;
}

export const notAllowed = ({ detail = "" } = {}) =>
  plain("not-allowed", "You cannot open these settings", esc(detail) || "They are set by the principal or an administrator.");

export const wrongHost = () =>
  plain("wrong-host", "These settings are on your school's own web address", "Open this page again from your school's address.");

export const signedOut = ({ portal = "", expired = false } = {}) =>
  plain(
    "signed-out",
    expired ? "Your session has ended" : "Please sign in",
    portal ? `<a href="//${esc(portal)}/staff-sign-in/">Sign in again</a>` : "Go back to the sign-in page you came from.",
  );

export const broken = () =>
  plain("broken", "This page is not working", "Something went wrong on our side. Please try again in a few minutes.");
