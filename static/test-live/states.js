/**
 * The live view of a sitting, as a pure function of what the school sent and the time now:
 * one line per student with where they stand, how many questions they have answered out of
 * the paper's total, their time left and the flags the sitting log counts. `/tests/live/`
 * (`docs/cbt.md`, "Live invigilation"). A count only: never a question, an option, a
 * choice or a score, and none of the full log's history.
 */

import { esc, keepTogether } from "../web/html.js";

const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

/** "14:05" in the browser's time, or "". */
export function clockTime(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
}

function dayAndTime(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return keepTogether(d.toLocaleString("en-GB", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }));
}

const two = (n) => String(n).padStart(2, "0");

/** Milliseconds left as "23:05 left", "1:05:30 left", or "Time is up". */
export function timeLeft(ms) {
  if (ms <= 0) return "Time is up";
  const total = Math.ceil(ms / 1000);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  return h ? `${h}:${two(m)}:${two(s)} left` : `${m}:${two(s)} left`;
}

/** The plain words for a student's status. */
export function statusWords(row) {
  switch (row.status) {
    case "writing":
      return "Writing, online now";
    case "offline":
      return row.last_seen_at ? `Offline since ${clockTime(row.last_seen_at)}` : "Offline";
    case "submitted":
      return `Submitted at ${clockTime(row.submitted_at)}`;
    case "clock":
      return `Closed by the clock at ${clockTime(row.submitted_at)}`;
    case "ended":
      return `Ended by staff at ${clockTime(row.submitted_at)}`;
    default:
      return "Not started";
  }
}

const TONE = { writing: "label-brand", offline: "label-stop", submitted: "label-ok", clock: "label-ok", ended: "label-ok", not_started: "label-warn" };

/** Each status's colour is also said in words: the label is never colour alone. */
function statusLabel(row) {
  return `<span class="label ${TONE[row.status] || ""}" data-status="${esc(row.status)}">${esc(statusWords(row))}</span>`;
}

function flags(row) {
  const out = [];
  if (row.left_page) out.push(`<span class="label label-warn" data-flag="left_page">Left the page ${esc(plural(row.left_page, "time", "times"))}</span>`);
  if (row.replaced) out.push(`<span class="label label-warn" data-flag="replaced">Computer replaced</span>`);
  if (row.late_refused) out.push(`<span class="label label-stop" data-flag="late_refused">Late answers refused</span>`);
  return out.length ? `<p class="live-flags">${out.join(" ")}</p>` : "";
}

const OPEN = new Set(["writing", "offline"]);

/** `offset` is the school's clock minus this computer's, in milliseconds. */
function clock(row, now) {
  if (!OPEN.has(row.status) || !row.deadline) return "";
  const deadline = Date.parse(row.deadline);
  const extra = row.extra_minutes ? ` <span class="hint">(${esc(row.extra_minutes)} extra min)</span>` : "";
  return `<span class="live-left" data-deadline="${esc(deadline)}">${esc(timeLeft(deadline - now))}</span>${extra}`;
}

function studentRow(row, questions, now) {
  const answered = row.number ? `<span class="live-answered">Answered ${esc(row.answered)} of ${esc(questions)}</span>` : "";
  return [
    `<li class="live-row live-${esc(row.status)}" data-student="${esc(row.student_id)}">`,
    `<p class="live-who"><strong>${esc(row.name)}</strong> <span class="hint">${esc(keepTogether(row.class_name))}${row.admission_number ? `, ${esc(row.admission_number)}` : ""}</span></p>`,
    `<p class="live-state">${statusLabel(row)}</p>`,
    `<p class="live-figures">${answered}${clock(row, now)}</p>`,
    flags(row),
    "</li>",
  ].join("");
}

const SUMMARY = [
  ["started", "started"],
  ["writing", "writing"],
  ["offline", "offline"],
  ["submitted", "submitted"],
  ["not_started", "not started"],
];

function summary(s) {
  return `<dl class="live-summary">${SUMMARY.map(([k, words]) => `<div data-summary="${k}"><dt>${words}</dt><dd>${esc(s[k])}</dd></div>`).join("")}</dl>`;
}

function classTabs(view) {
  if (view.classes.length < 2) return "";
  const link = (href, label, current) => `<a href="${esc(href)}"${current ? ' aria-current="page"' : ""}>${esc(keepTogether(label))}</a>`;
  return `<nav class="live-classes" aria-label="Classes">${[
    link(`#${view.test_id}`, "All classes", view.class_id == null),
    ...view.classes.map((c) => link(`#${view.test_id}/${c.id}`, c.name, view.class_id === c.id)),
  ].join("")}</nav>`;
}

function gapWords(seconds) {
  const n = Number(seconds) || 60;
  if (n === 60) return "a minute";
  return n % 60 === 0 ? plural(n / 60, "minute", "minutes") : plural(n, "second", "seconds");
}

/** What the refreshing is doing, in words. */
export function refreshWords({ view, paused = false, stopped = false, wait = 0, failedAt = "", updatedAt = "" }) {
  if (wait) return `Too many screens are refreshing this view under your account. Trying again in ${plural(wait, "second", "seconds")}.`;
  if (failedAt) return `Could not reach the school at ${failedAt}. Showing what it last said; trying again.`;
  if (stopped || !view.live) return `Updated ${updatedAt}. No longer refreshing: nobody is writing and nobody else can start.`;
  if (paused) return `Updated ${updatedAt}. Paused while this tab is hidden; it refreshes when you come back.`;
  return `Updated ${updatedAt}. Refreshes every ${plural(view.refresh_seconds, "second", "seconds")}.`;
}

/**
 * The live view. `now` is the school's time in milliseconds, as this computer reckons it
 * from the offset measured on the last answer.
 */
export function liveView(view, { now = Date.parse(view.now), status = {} } = {}) {
  const shown = view.class_id == null ? null : view.classes.find((c) => c.id === view.class_id);
  const open = view.classes.filter((c) => c.open).map((c) => c.name);
  return [
    '<section class="state state-live" data-state="live">',
    view.may_read_log ? `<p><a href="../sitting/#${esc(view.test_id)}">The full sitting log</a></p>` : "",
    `<h1>${esc(view.title)}: live${shown ? `, ${esc(keepTogether(shown.name))}` : ""}</h1>`,
    `<p class="hint">Opens ${esc(dayAndTime(view.opens_at))}, closes ${esc(dayAndTime(view.closes_at))}. ${open.length ? `Open now to ${esc(keepTogether(open.join(", ")))}.` : "Closed to new starts now."} ${esc(plural(view.questions, "question", "questions"))} on the paper.</p>`,
    `<p class="live-refresh" role="status" data-refresh>${esc(refreshWords({ view, ...status }))}</p>`,
    classTabs(view),
    summary(view.summary),
    `<p class="hint">Offline means their computer has not been heard from for over ${esc(gapWords(view.gap_seconds))}. Answers are counted, never shown.</p>`,
    view.rows.length
      ? `<ul class="live-rows">${view.rows.map((r) => studentRow(r, view.questions, now)).join("")}</ul>`
      : '<p class="blank">Nobody is placed in this class this term.</p>',
    "</section>",
  ].join("");
}

/** The tests this login invigilates, to choose one. */
export function mineView(tests) {
  return [
    '<section class="state state-live-list" data-state="mine">',
    "<h1>Invigilate</h1>",
    '<p class="hint">The tests you are named invigilator of. Each shows who is writing, who is offline and how long they have left.</p>',
    `<ul class="live-tests">${tests
      .map((t) => `<li><a href="#${esc(t.test_id)}"><strong>${esc(t.title)}</strong></a> <span class="hint">${esc(dayAndTime(t.opens_at))} to ${esc(dayAndTime(t.closes_at))}</span></li>`)
      .join("")}</ul>`,
    "</section>",
  ].join("");
}

// -- refusals --

export function noTests() {
  return [
    '<section class="state state-refused" role="alert" data-state="none">',
    "<h1>No test to invigilate</h1>",
    "<p>No test is given to you to invigilate. The principal or an exam officer names invigilators on a test&#39;s sitting page. Staff who run a sitting open it from the Tests page.</p>",
    "</section>",
  ].join("");
}

export function notYours({ detail = "" } = {}) {
  return `<section class="state state-refused" role="alert"><h1>This page is not yours</h1><p>${esc(detail) || "There is no such test of yours here."}</p></section>`;
}

export function signedOut({ portal = "", expired = false } = {}) {
  const link = portal ? `<a href="//${esc(portal)}/staff-sign-in/">Sign in</a>` : "Sign in";
  return `<section class="state state-refused" role="alert"><h1>${expired ? "Your session has ended" : "You are signed out"}</h1><p>${link} again to carry on.</p></section>`;
}

export function broken() {
  return '<section class="state state-refused" role="alert"><h1>Something went wrong</h1><p>The page could not load. Try again in a moment.</p></section>';
}
