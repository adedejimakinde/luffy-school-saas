/** What the four timetable pages say when they have no timetable to draw, and the parts they share. */

import { esc } from "../web/html.js";
import { REFUSAL } from "./api.js";

const section = (name, heading, ...body) =>
  `<section class="state state-${name}" data-state="${name}"><h1>${heading}</h1>${body.join("")}</section>`;

export const DAY_NAMES = ["", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday"];

/** "1 lesson", "4 lessons". */
export const count = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

export function select(id, attributes, options, chosen) {
  const rows = options.map(
    ([value, label]) =>
      `<option value="${esc(value)}"${String(value) === String(chosen) ? " selected" : ""}>${esc(label)}</option>`,
  );
  return `<select id="${id}" ${attributes}>${rows.join("")}</select>`;
}

export const field = (id, label, control) => `<div class="field"><label for="${id}">${label}</label>${control}</div>`;

export const termField = (index) =>
  field("term", "Term", select(
    "term", "data-term", index.terms.map((t) => [t.term_id, `${t.term}${t.is_current ? " (current)" : ""}`]), index.term_id,
  ));

/** What the last action did, and what refused it. */
export const said = (note, problem) =>
  (note ? `<p class="msg" role="status">${esc(note)}</p>` : "") +
  (problem ? `<p class="problem" role="alert">${esc(problem)}</p>` : "");

export const list = (rows) => `<ul class="plain">${rows.map((row) => `<li>${esc(row)}</li>`).join("")}</ul>`;

export function noTerm() {
  return section("no-term", "Timetable",
    "<p>Your school has not set up a term, so there is no timetable yet. The school office sets terms up.</p>");
}

/** Refused, or no such thing: one state, because the server gives one answer for both. */
export function notYours(who) {
  return section("not-yours", "This is not a timetable you can open", `<p>${esc(who)}</p>`);
}

function signedOut({ portal, expired, family }) {
  const door = family ? "sign-in" : "staff-sign-in";
  return section("signed-out", expired ? "Your session has ended" : "Please sign in",
    expired ? "<p>You were signed out after a period of inactivity.</p>" : "<p>Sign in to see the timetable.</p>",
    portal ? `<p><a href="//${esc(portal)}/${door}/">Sign in${expired ? " again" : ""}</a></p>`
      : "<p>Go back to the sign-in page you came from.</p>");
}

/** The state for a refusal. `who` is the page's own sentence about whom it is for. */
export function refused(refusal, { portal = "", who = "", family = false } = {}) {
  if (refusal === REFUSAL.NOT_YOURS) return notYours(who);
  if (refusal === REFUSAL.WRONG_HOST) {
    return section("wrong-host", "The timetable is on your school's own web address",
      "<p>This page is open on the sign-in site. Open it again from your school's own address.</p>");
  }
  if (refusal === REFUSAL.EXPIRED || refusal === REFUSAL.SIGNED_OUT) {
    return signedOut({ portal, family, expired: refusal === REFUSAL.EXPIRED });
  }
  return section("broken", "This page is not working",
    "<p>Something went wrong on our side. Please try again in a few minutes, and tell the school office if it keeps happening.</p>");
}
