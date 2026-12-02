/**
 * The free CBT practice before the test: Start for one subject, the full mock's subject
 * picker, and a test that could not start (`docs/cbt-practice.md`). Small on purpose:
 * this and `app.js` are all the page fetches before Start; the exam screen and the
 * result (`exam.js`, `states.js`) come with the paper.
 */

import { esc } from "../web/html.js";

const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

export const TEXT = {
  NO_NETWORK: "You need a connection to start. The questions load once when you press Start, and then the test works offline.",
  NO_EXAM: "Your answers are kept on this device. Reconnect and open this page again to carry on with your test.",
};

const noteOf = (detail) => (detail ? `<p class="sit-note sit-note-stop" role="alert">${esc(detail)}</p>` : "");

/** One subject: what the test is, and Start. */
export function ready({ name, questions, duration, detail = "", busy = false }) {
  return [
    '<section class="card practice-ready" data-state="ready" aria-labelledby="practice-ready-title">',
    `<h2 id="practice-ready-title">${esc(name)} practice test</h2>`,
    '<dl class="sit-who">',
    `<div><dt>Questions</dt><dd>${esc(questions)}</dd></div>`,
    `<div><dt>Time</dt><dd>${esc(duration)}</dd></div>`,
    "<div><dt>Calculator</dt><dd>On screen</dd></div>",
    "</dl>",
    "<p>All the questions load when you press Start. After that the test keeps working if your network drops, and your answers stay on this device.</p>",
    noteOf(detail),
    `<button type="button" class="submit" data-action="start"${busy ? " disabled" : ""}>${busy ? "Loading the questions&hellip;" : "Start the test"}</button>`,
    "</section>",
  ].join("");
}

/** The full mock: English, and three subjects to choose. */
export function readyMock({ options, picked = [], need = 3, english = "Use of English", detail = "", busy = false }) {
  const full = picked.length >= need;
  const boxes = options
    .map((o) => {
      const on = picked.includes(o.slug);
      return `<label class="practice-pick"><input type="checkbox" name="subject" value="${esc(o.slug)}" data-action="pick"${on ? " checked" : ""}${!on && full ? " disabled" : ""}> ${esc(o.name)}</label>`;
    })
    .join("");
  const left = need - picked.length;
  return [
    '<section class="card practice-ready" data-state="ready" aria-labelledby="practice-ready-title">',
    '<h2 id="practice-ready-title">Choose your subjects</h2>',
    `<p>${esc(english)} is always in the mock. Choose ${need} more, then start: 180 questions in 2 hours.</p>`,
    '<fieldset class="practice-picks">',
    `<legend>Your ${need} other subjects</legend>`,
    `<label class="practice-pick"><input type="checkbox" checked disabled> ${esc(english)}</label>`,
    boxes,
    "</fieldset>",
    `<p class="practice-left" role="status">${left > 0 ? `Choose ${plural(left, "more subject", "more subjects")}.` : "Ready to start."}</p>`,
    noteOf(detail),
    `<button type="button" class="submit" data-action="start"${busy || !full ? " disabled" : ""}>${busy ? "Loading the questions&hellip;" : "Start the mock"}</button>`,
    "</section>",
  ].join("");
}

/** A kept test that cannot reopen without a network: Try again asks once more, and nothing is lost. */
export function broken(detail) {
  return `<section class="card practice-ready" data-state="broken" role="alert"><h2>Your test is waiting</h2><p>${esc(detail)}</p><button type="button" class="submit" data-action="reopen">Try again</button></section>`;
}
