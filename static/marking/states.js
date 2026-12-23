/**
 * Every screen the marking flow can show, as a pure function of an API body.
 *
 * Strings rather than DOM, for `card/states.js`' reason: a refusal is the path
 * nobody demos, and a string can be asserted in `node --test` with no browser.
 *
 * No authority question is asked here. Who may mark what is the server's
 * answer on every route this page calls, never the browser's.
 */

import { emptyState, esc, keepTogether, numberOrBlank } from "../web/html.js";
import { heldNote } from "../web/offline.js";
import { copyNote } from "../web/snapshots.js";

/**
 * Which assessment, and which class.
 *
 * A `narrowed` teacher gets one paper per class they hold, and no class list;
 * holding none, they are told to ask the principal.
 */
export function choose({
  term = "", assessments = [], classes = [], asOf = null, timeZone, now, held = [], may_set_up = false, narrowed, pairs = [],
  conflicts = [], paper = null,
} = {}) {
  // Only from a live answer: never from a failed fetch or the phone's copy.
  if ((!assessments.length || !(narrowed || classes.length)) && !asOf) {
    const none = !narrowed && !classes.length, idle = narrowed && !pairs.length;
    return (
      '<section class="state state-choose" data-state="choose"><h1>Enter marks</h1>' +
      emptyState({
        key: "marks",
        icon: "i-marks",
        title: idle ? "No subjects for you yet" : none ? "No classes yet" : "No papers to mark yet",
        text: idle
          ? "Ask the principal to give you your subjects and classes."
          : `Marks are entered for ${none ? "a class" : "a paper, such as First CA"}. Once ${none ? "the classes are" : "this term's papers are"} added, they show here.`,
        action: !narrowed && may_set_up && { href: none ? "/setup/#classes" : "/teaching/#papers", label: none ? "Add your classes" : "Add this term's papers" },
        who: !idle && "The school office adds these.",
      }) +
      "</section>"
    );
  }
  if (paper) {
    // Only the classes that take it, so a mark cannot be put against the wrong section.
    const taking = classes.filter((g) => paper.takes.includes(g.id));
    return [
      '<section class="state state-choose" data-state="choose">',
      '<button type="button" class="again" data-action="back">All papers</button>',
      `<h1>${esc(paper.subject)} &middot; ${esc(paper.name)}</h1>`,
      `<p class="term">${esc(term)}</p>`,
      taking.length ? "<p>Which class?</p>" : "<p>No class takes this subject yet.</p>",
      classList(taking),
      "</section>",
    ].join("");
  }
  return [
    '<section class="state state-choose" data-state="choose">',
    "<h1>Enter marks</h1>",
    copyNote(asOf, { timeZone, now }),
    heldNote(held),
    conflictList(conflicts),
    `<p class="term">${esc(term)}</p>`,
    "<p>Which paper?</p>",
    '<ul class="assessments">',
    assessments
      .map(
        (a) =>
          `<li><button type="button" data-action="pick-assessment" ` +
          `data-assessment="${esc(a.id)}"${a.class_group_id ? ` data-class="${esc(a.class_group_id)}"` : ""}>` +
          `${esc(a.subject)} &middot; ${esc(a.name)}${a.class_group ? `, ${esc(keepTogether(a.class_group))}` : ""} <span class="quiet">out of ${esc(a.max_score)}</span>` +
          `</button></li>`,
      )
      .join(""),
    "</ul>",
    narrowed || assessments.some((a) => a.takes) ? "" : "<p>Which class?</p>",
    assessments.some((a) => a.takes) ? "" : classList(classes),
    "</section>",
  ].join("");
}

const classList = (classes) =>
  `<ul class="classes">${classes.map((g) => `<li><button type="button" data-action="pick-class" data-class="${esc(g.id)}">${esc(g.name)}</button></li>`).join("")}</ul>`;

/** A value for a sentence: a number, or what an emptied box meant. */
const valueText = (value, cleared) => (value === null || value === undefined || value === "" ? cleared : String(value));

/**
 * Every mark of this teacher's the school refused as a conflict (409), wherever its
 * sheet is: the child, the paper, their value and the school's, and the two answers.
 * Not sent again until the teacher chooses (follow-up to #380, `docs/offline.md` D5).
 */
export function conflictList(conflicts = []) {
  if (!conflicts.length) return "";
  return [
    '<section class="conflicts" role="alert">',
    `<h2>${conflicts.length === 1 ? "A mark was not saved" : `${conflicts.length} marks were not saved`}</h2>`,
    "<p>Somebody else changed these marks before yours arrived. The school's mark stands until you choose.</p>",
    '<ul class="conflict-list">',
    conflicts
      .map(
        (c) =>
          '<li class="conflict">' +
          `<p><strong>${esc(c.child) || "A child"}</strong>, ${esc(c.paper) || "a paper"}: ` +
          `you entered ${esc(valueText(c.yours, "a cleared box"))}; ` +
          `the school has ${esc(valueText(c.theirs, "no mark"))}.</p>` +
          `<button type="button" data-action="keep-theirs" data-cell="${esc(c.cell)}">Keep the school's</button>` +
          `<button type="button" data-action="use-mine" data-cell="${esc(c.cell)}">Use mine</button>` +
          "</li>",
      )
      .join(""),
    "</ul>",
    "</section>",
  ].join("");
}

/**
 * No current term, so there is nothing to mark against.
 *
 * `Term.is_current` is a column the school sets. This page will not infer one
 * from the calendar: a mark filed against a guessed term carries nothing
 * saying it was a guess.
 */
export function noTerm() {
  return [
    '<section class="state state-no-term" data-state="no-term">',
    "<h1>No term is open</h1>",
    "<p>Your school has not marked a term as the current one, so there is ",
    "nothing to enter marks against yet. The school office sets this.</p>",
    "</section>",
  ].join("");
}

/**
 * The sheet. One row per child, each a cell that saves when it loses focus.
 *
 * **`locked` disables every cell up front**, which is the whole reason the
 * flag is on the payload. Without it a teacher types a mark into a cell that
 * cannot accept it, tabs away, and learns from the 423 — after typing. The
 * number they just entered is the worst moment to find out the sheet shut.
 *
 * `numberOrBlank()` rather than `value || ""`: a mark of **0** is a real mark
 * and an unmarked cell is not the same thing. Truthiness cannot tell them
 * apart, and the nought-versus-null care the card page carries is the same
 * care a blank cell needs here.
 */
export function sheet({
  assessment = "",
  subject = "",
  term = "",
  class_group = "",
  max_score = 0,
  locked = false,
  locked_reason = "",
  rows = [],
  notes = {},
  kept = {},
  session = null,
  portal = "",
  warnings = [],
  notTheAuthor = false,
  asOf = null,
  timeZone,
  now,
  fill_from_register = false,
  fillNote = null,
} = {}) {
  return [
    '<section class="state state-sheet" data-state="sheet">',
    `<h1>${esc(subject)} &middot; ${esc(assessment)}</h1>`,
    `<p class="when">${esc(class_group)} &middot; ${esc(term)} &middot; `,
    `out of ${esc(max_score)}</p>`,
    locked
      ? `<p class="locked" role="status">${esc(locked_reason) ||
          "This sheet has left draft, so its marks cannot be changed here."}</p>`
      : "",
    session ? sessionEndedHere({ portal, expired: session === "expired" }) : "",
    copyNote(asOf, {
      timeZone,
      now,
      saying: "Marks you type are kept on this phone and sent when you are connected.",
    }),
    warnings.map((warning) => `<p class="warning" role="note">${esc(warning)}</p>`).join(""),
    fill_from_register && !locked
      ? '<p class="fill"><button type="button" data-action="fill-from-register">Fill empty marks from the register</button> ' +
        "Days present out of days opened, x 10, rounded half up. Marks already in are kept, and every mark stays editable.</p>"
      : "",
    fillNote ? `<p class="note" role="status">${esc(fillNote)}</p>` : "",
    notTheAuthor
      ? '<p class="not-the-author" role="alert">Somebody else is signed in on this browser now. ' +
        "Marks below that are not sent yet were entered under another account, and are sent " +
        "only when that account is signed in again.</p>"
      : "",
    '<ul class="roster">',
    rows
      .map((row) =>
        cell(row, {
          locked,
          max_score,
          note: notes[row.student_membership_id],
          held: kept[row.student_membership_id],
        }),
      )
      .join(""),
    "</ul>",
    '<button type="button" class="back" data-action="back">Another paper</button>',
    "</section>",
  ].join("");
}

/**
 * One child's cell, and whatever the last save had to say about it.
 *
 * `data-version` is what the next save sends as `expected_version`, and it is
 * deliberately empty rather than `0` for an unmarked child: null is what tells
 * `set_score()` this must be an insert, and `0` would be a version claim.
 *
 * `held` is a mark the teacher typed that did not land (`app.js`, `kept`). When
 * typing again is the remedy it is what the box shows, so the teacher's number
 * is still there to correct or resend. Otherwise the note carries it and the box
 * shows the server's. Either way there is a **Dismiss**, because only the
 * teacher can decide their number is no longer wanted.
 */
/**
 * The running total beside a cell. On an Oyo State paper it is the sheet's own
 * figures (CA /60, CA /30 and total /100, `gradebook/api.py` `OyoTotalOut`), never
 * the raw sum, which counts the exam twice and is not a figure the school uses.
 */
function total(t) {
  if (t && t.oyo) {
    const o = t.oyo;
    const shown = (v) => (v === null || v === undefined ? "-" : esc(v));
    return (
      `<span class="total">CA ${shown(o.ca_60)}/60, ${shown(o.ca_30)}/30; ` +
      `total ${shown(o.total)}/100</span>`
    );
  }
  return (
    `<span class="total">${numberOrBlank(t && t.scored)}` +
    `/${numberOrBlank(t && t.available)}</span>`
  );
}

function cell(row, { locked, max_score, note, held }) {
  const id = row.student_membership_id;
  const shown = held && held.inBox ? held.value : row.value;
  const value = shown === null || shown === undefined ? "" : shown;
  return [
    `<li class="row${note ? ` ${esc(note.kind)}` : ""}">`,
    `<label for="mark-${esc(id)}">${esc(row.student) || "(no name on record)"}</label>`,
    `<input id="mark-${esc(id)}" type="number" min="0" max="${esc(max_score)}" `,
    `inputmode="numeric" value="${esc(value)}" `,
    `data-child="${esc(id)}" `,
    `data-version="${row.version === null || row.version === undefined ? "" : esc(row.version)}"`,
    locked ? " disabled" : "",
    ">",
    total(row.total),
    note
      ? `<span class="note" role="${note.kind === "queued" ? "status" : "alert"}">${esc(note.detail)}</span>`
      : "",
    held && held.retry && !locked
      ? `<button type="button" class="retry" data-action="retry" data-child="${esc(id)}">Try again</button>`
      : "",
    // A conflict is two answers, both named: the school's mark stays, or the teacher's
    // goes over it as a fresh edit (follow-up to #380).
    held && !held.queued && note && note.kind === "conflict"
      ? `<button type="button" class="dismiss" data-action="keep-theirs" data-child="${esc(id)}">Keep the school's</button>` +
        `<button type="button" class="retry" data-action="use-mine" data-child="${esc(id)}">Use mine</button>`
      : held && !held.queued
        ? `<button type="button" class="dismiss" data-action="dismiss" data-child="${esc(id)}">Dismiss</button>`
        : "",
    "</li>",
  ].join("");
}

/**
 * The session lapsed while the sheet was open, and the sheet stays.
 *
 * It used to be replaced by the signed-out screen, and every mark not yet saved
 * went with it. Now the marks stay in their boxes. The way back opens in a new
 * tab, so this one, and what is typed in it, is still here to press Try again
 * on once the teacher has signed in.
 */
function sessionEndedHere({ portal = "", expired = false } = {}) {
  const link = portal
    ? `<a href="//${esc(portal)}/staff-sign-in/" target="_blank" rel="noopener">Sign in again</a> ` +
      "in a new tab, then come back here and press Try again on each mark."
    : "Sign in again in a new tab, then come back here and press Try again on each mark.";
  return [
    '<div class="session-ended" role="alert">',
    `<p><strong>${expired ? "Your session has ended." : "You are signed out."}</strong> `,
    "Marks you had already saved were saved as you entered them. ",
    "The ones below marked <em>Not saved</em> are still on this page.</p>",
    `<p>${link}</p>`,
    "</div>",
  ].join("");
}

/**
 * Signed in, and not somebody who enters marks here.
 *
 * It does not offer the staff door: she is signed in with a password already,
 * and what she lacks is a role only the school can give her — the false-remedy
 * rule `accounts/refusals.py` turns on.
 */
export function notAMarker({ detail = "" } = {}) {
  return [
    '<section class="state state-not-a-marker" data-state="not-a-marker">',
    "<h1>You cannot enter marks here</h1>",
    `<p>${esc(detail) ||
      "Marking is done by a teacher, a principal or an administrator of the " +
        "school that set the paper."}</p>`,
    "<p>If that should be you, the school office is who can arrange it.</p>",
    "</section>",
  ].join("");
}

/** This host is not a school's, so there is no gradebook behind this URL. */
export function wrongHost() {
  return [
    '<section class="state state-wrong-host" data-state="wrong-host">',
    "<h1>Marks live on your school's own web address</h1>",
    "<p>This page is open on the sign-in site. Open it again from your ",
    "school's own address, the link on the page you signed in on.</p>",
    "</section>",
  ].join("");
}

/** Signed out, or never signed in. The way back is on another host. */
export function signedOut({ portal = "", expired = false } = {}) {
  return [
    '<section class="state state-signed-out" data-state="signed-out">',
    `<h1>${expired ? "Your session has ended" : "Please sign in"}</h1>`,
    expired
      ? "<p>You were signed out after a period of inactivity. Marks you had " +
        "already saved were saved as you entered them.</p>"
      : "<p>Sign in with your password to enter marks.</p>",
    wayBack(portal),
    "</section>",
  ].join("");
}

/**
 * The link back to the staff door, which is on another host — or a sentence,
 * if this deployment cannot say which host.
 *
 * With no portal domain configured there is no link, only the sentence: a dead
 * link is worse than being told to go back the way you came, which is the rule
 * `schools.hosts.portal_host()` states and the card page, the 403 page and the
 * register all keep.
 */
function wayBack(portal) {
  if (!portal) return "<p>Go back to the sign-in page you came from.</p>";
  return `<p><a href="//${esc(portal)}/staff-sign-in/">Sign in again</a></p>`;
}

/** Anything the page cannot explain: a 500, a dead transport, an unreadable body. */
export function broken() {
  return [
    '<section class="state state-broken" data-state="broken">',
    "<h1>This page is not working</h1>",
    "<p>Something went wrong on our side. Please try again in a few minutes, ",
    "and tell your school if it keeps happening.</p>",
    "</section>",
  ].join("");
}
