/**
 * The parts of the exam screen that are the same wherever it is drawn: the timer, the
 * grid's legend, the on-screen calculator and the submit question. `sit/states.js`
 * draws them on a school's `/sit/` and re-exports them; the free CBT practice on
 * www.classnode.co draws them too (`practice/states.js`), so its screen is this one, with the
 * same classes (`sit.css`), and without carrying the rest of `/sit/`'s screens.
 */

import { esc } from "../web/html.js";
import { KEYS } from "./calculator.js";
import { formatLeft, WARN_MS } from "./clock.js";

export const LETTERS = "ABCDE";

export function legend() {
  return [
    '<p class="sit-legend">',
    '<span><i class="key answered" aria-hidden="true"></i>Answered</span>',
    '<span><i class="key" aria-hidden="true"></i>Not answered</span>',
    '<span><i class="key flagged" aria-hidden="true"></i>Flagged</span>',
    '<span><i class="key current" aria-hidden="true"></i>This question</span>',
    "</p>",
  ].join("");
}

/** The countdown: navy, tabular, amber under five minutes. */
export function timer(leftMs, { compact = false } = {}) {
  const warn = leftMs <= WARN_MS;
  return `<p class="sit-timer${warn ? " warn" : ""}${compact ? " compact" : ""}" data-timer><span class="sit-timer-label">Time left</span> <span class="sit-timer-value" data-timer-value>${formatLeft(leftMs)}</span></p>`;
}

export function calculator(calc) {
  return [
    '<section class="card sit-calc" role="dialog" aria-label="Calculator" data-calculator>',
    '<div class="sit-calc-head"><p class="sit-calc-title">Calculator</p><button type="button" class="btn btn-quiet" data-action="calculator">Close</button></div>',
    `<output class="sit-calc-shown" aria-live="polite">${esc(calc.shown)}</output>`,
    '<div class="sit-calc-keys">',
    KEYS.flat()
      .map(([label, key, said]) => `<button type="button" class="sit-calc-key${key === "=" ? " eq" : ""}${key === "0" ? " zero" : ""}" data-action="calc" data-calc="${esc(key)}"${said ? ` aria-label="${esc(said)}"` : ""}>${esc(label)}</button>`)
      .join(""),
    "</div>",
    "</section>",
  ].join("");
}

/** "You have 3 unanswered and 2 flagged questions. Submit anyway?" */
export function submitQuestion(view) {
  const unanswered = view.items.filter((i) => view.answers[String(i.id)] === undefined || view.answers[String(i.id)] === null).length;
  const flagged = view.flags.length;
  let ask = "Submit your test? You cannot change your answers after.";
  if (unanswered || flagged) {
    const parts = [];
    if (unanswered) parts.push(`${unanswered} unanswered`);
    if (flagged) parts.push(`${flagged} flagged`);
    ask = `You have ${parts.join(" and ")} question${unanswered + flagged === 1 && parts.length === 1 ? "" : "s"}. Submit anyway?`;
  }
  return [
    '<div class="sit-dialog-back">',
    '<section class="card sit-dialog" role="alertdialog" aria-modal="true" aria-labelledby="submit-ask">',
    `<p id="submit-ask" class="sit-dialog-ask">${esc(ask)}</p>`,
    '<div class="sit-actions">',
    '<button type="button" class="btn btn-primary" data-action="submit">Submit</button>',
    '<button type="button" class="btn" data-action="keep">Go back to the test</button>',
    "</div>",
    "</section>",
    "</div>",
  ].join("");
}
