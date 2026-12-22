/**
 * Every screen of the free CBT practice, as a pure function of the paper and what the
 * candidate has done (`docs/cbt-practice.md`).
 *
 * **The exam screen is the school's exam screen** (`static/sit/`): the same top bar and
 * timer, question card, options, flag for review, number grid and legend, phone strip and
 * foot bar, calculator, and submit question, drawn with the same classes (`sit/sit.css`)
 * and, where the markup is the same, the same functions (`sit/screen.js`). What is its
 * own: the subject tabs of a full mock, the grid of one subject at a time, the words that
 * speak of practice rather than of a school, and the results with the review. Start is
 * `ready.js`, which the page draws before this module is fetched.
 *
 * Every value from the paper goes through `esc()`: a question is plain text, drawn as
 * text, never as markup.
 *
 * **Pictures** (`practice/pictures.py`): the stem's under the stem, and each option's inside
 * its option, with the description as its `alt`. Only the question shown is drawn, so a
 * picture is fetched when its question is first shown and not before; `loading="lazy"`
 * keeps the review's from coming all at once. Its width and height hold its place while
 * it loads. A picture that could not be fetched (`missing`, offline before it was ever
 * shown) is said by its description in its place, as on `/sit/`.
 */

import { esc } from "../web/html.js";
import { mathsHtml } from "../web/maths.js";
import { calculator, LETTERS, legend, submitQuestion, timer } from "../sit/screen.js";
import { WARN_MS } from "../sit/clock.js";
import { itemsOf, outcome, score, timeUsed } from "./paper.js";

const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
const icon = (name) => `<svg class="icon" aria-hidden="true"><use href="#${name}"/></svg>`;

/** How wide each kind of picture is drawn, for the browser to choose between its two sizes. */
const SIZES = { "sit-picture": "(max-width: 40rem) 100vw, 48rem", "sit-option-picture": "(max-width: 30rem) 80vw, 20rem" };

/**
 * One picture of the paper (`{ src, small, alt, width, height, small_width }`), or its
 * description where it could not be fetched. `""` where there is none.
 */
export function picture(p, className, missing = []) {
  if (!p || !p.src) return "";
  if (missing.includes(p.src)) return `<span class="${className} sit-picture-missing">Picture: ${esc(p.alt || "")}</span>`;
  const size = p.width && p.height ? ` width="${esc(p.width)}" height="${esc(p.height)}"` : "";
  const choice = p.small && p.small_width && p.width
    ? ` srcset="${esc(p.small)} ${esc(p.small_width)}w, ${esc(p.src)} ${esc(p.width)}w" sizes="${SIZES[className]}"`
    : "";
  return `<img class="${className}" src="${esc(p.src)}"${choice}${size} alt="${esc(p.alt || "")}" loading="lazy" decoding="async">`;
}

export const TEXT = {
  OFFLINE: "You are offline. Your answers are kept on this device, and you can finish and see your score without a connection.",
  WARN: "Less than 5 minutes left. Your test submits itself at 00:00.",
  CTA_LINK: "CBT software for secondary schools",
};

// -- the exam screen ----------------------------------------------------------------

const answeredOf = (answers, item) => answers[String(item.id)] !== undefined && answers[String(item.id)] !== null;

/** One numbered tile: the school's tile, numbered within its subject. */
function tile(item, index, view) {
  const answered = answeredOf(view.answers, item);
  const flagged = view.flags.includes(item.id);
  const current = index === view.current;
  const said = [`Question ${item.number}`, answered ? "answered" : "not answered", flagged ? "flagged for review" : "", current ? "the one shown" : ""]
    .filter(Boolean)
    .join(", ");
  const cls = ["tile", answered ? "answered" : "", flagged ? "flagged" : "", current ? "current" : ""].filter(Boolean).join(" ");
  return `<button type="button" class="${cls}" data-action="go" data-index="${index}" aria-label="${esc(said)}"${current ? ' aria-current="true"' : ""}>${item.number}</button>`;
}

function tiles(view) {
  const section = view.items[view.current].section;
  return view.items.map((item, i) => (item.section === section ? tile(item, i, view) : "")).join("");
}

function tabs(view) {
  if (view.sections.length < 2) return "";
  const section = view.items[view.current].section;
  return [
    '<nav class="practice-tabs" aria-label="Subjects">',
    view.sections
      .map((s, i) => {
        const items = view.items.filter((it) => it.section === i);
        const done = items.filter((it) => answeredOf(view.answers, it)).length;
        return `<button type="button" class="practice-tab${i === section ? " on" : ""}" data-action="section" data-index="${i}"${i === section ? ' aria-current="true"' : ""}><span>${esc(s.name)}</span> <span class="practice-tab-count">${done}/${items.length}</span></button>`;
      })
      .join(""),
    "</nav>",
  ].join("");
}

function topBar(view) {
  return [
    '<header class="sit-top">',
    '<div class="sit-top-in">',
    `<div class="sit-brand"><span class="crest" aria-hidden="true">CBT</span><div class="sit-brand-words"><p class="sit-test">${esc(view.title)}</p><p class="sit-school">Free practice on Classnode</p></div></div>`,
    timer(view.leftMs),
    `<div class="sit-student"><p class="sit-student-name">Practice test</p><p class="sit-student-meta"><span>${plural(view.items.length, "question", "questions")}</span></p></div>`,
    "</div>",
    "</header>",
  ].join("");
}

function banners(view) {
  const out = [];
  if (!view.online) out.push(`<p class="sit-banner sit-banner-offline" role="status">${icon("i-sit-offline")}<span>${esc(TEXT.OFFLINE)}</span></p>`);
  if (view.leftMs <= WARN_MS && view.leftMs > 0) out.push(`<p class="sit-banner sit-banner-warn" role="status">${esc(TEXT.WARN)}</p>`);
  return out.join("");
}

function question(view) {
  const item = view.items[view.current];
  const missing = view.missing || [];
  const chosen = view.answers[String(item.id)];
  const flagged = view.flags.includes(item.id);
  const section = view.sections[item.section];
  const saved = chosen === undefined || chosen === null
    ? '<p class="sit-saved sit-saved-none" data-saved>Not answered yet</p>'
    : `<p class="sit-saved" data-saved role="status">${icon("i-sit-check")}Answer kept</p>`;
  const last = view.current === view.items.length - 1;
  return [
    `<section class="card sit-question" aria-labelledby="stem-${esc(item.id)}">`,
    '<div class="sit-question-head">',
    `<p class="sit-count">${view.sections.length > 1 ? `${esc(section.name)}: ` : ""}Question ${item.number} of ${item.of}</p>`,
    `<button type="button" class="sit-flag${flagged ? " on" : ""}" data-action="flag" aria-pressed="${flagged ? "true" : "false"}">${flagged ? "Flagged for review" : "Flag for review"}</button>`,
    "</div>",
    `<p class="sit-stem" id="stem-${esc(item.id)}">${mathsHtml(item.stem, { lines: true })}</p>`,
    picture(item.picture, "sit-picture", missing),
    `<div class="sit-options" role="radiogroup" aria-labelledby="stem-${esc(item.id)}">`,
    item.options
      .map((o, i) => {
        const on = chosen === o.index;
        return `<button type="button" class="sit-option${on ? " chosen" : ""}" role="radio" aria-checked="${on ? "true" : "false"}" data-action="choose" data-option="${esc(o.index)}" data-key="${LETTERS[i]}"${view.closed ? " disabled" : ""}><span class="sit-letter" aria-hidden="true">${LETTERS[i]}</span><span class="sit-option-text"><span class="sr">Option ${LETTERS[i]}: </span>${mathsHtml(o.text)}${picture(o.picture, "sit-option-picture", missing)}</span></button>`;
      })
      .join(""),
    "</div>",
    '<div class="sit-question-foot">',
    `<button type="button" class="btn sit-prev" data-action="prev"${view.current === 0 ? " disabled" : ""}>${icon("i-sit-prev")}Previous</button>`,
    saved,
    `<button type="button" class="btn btn-primary sit-next" data-action="next"${last ? " disabled" : ""}>Next${icon("i-sit-next")}</button>`,
    "</div>",
    "</section>",
  ].join("");
}

function summary(view) {
  const answered = view.items.filter((i) => answeredOf(view.answers, i)).length;
  return [
    '<section class="card sit-summary" aria-label="Your progress">',
    `<p class="sit-progress"><span>Answered <strong>${answered}</strong> of ${view.items.length}</span><span>Flagged <strong>${view.flags.length}</strong></span></p>`,
    `<button type="button" class="btn sit-calc-open" data-action="calculator" aria-expanded="${view.calcOpen ? "true" : "false"}">${icon("i-sit-calc")}Calculator</button>`,
    '<button type="button" class="btn btn-primary sit-submit" data-action="ask-submit">Submit test</button>',
    "</section>",
  ].join("");
}

function keyHints() {
  return [
    '<section class="sit-keys" aria-label="Keyboard shortcuts">',
    '<p><span class="kbd">A</span><span class="kbd">B</span><span class="kbd">C</span><span class="kbd">D</span> choose</p>',
    '<p><span class="kbd">N</span> next</p>',
    '<p><span class="kbd">P</span> previous</p>',
    '<p><span class="kbd">F</span> flag</p>',
    "</section>",
  ].join("");
}

/**
 * The exam screen. `view` is
 * `{ title, sections, items, answers, flags, current, leftMs, online, calcOpen, calc, asking, closed, timeUp, missing }`,
 * where `items` is `paper.itemsOf()` and `missing` the pictures that could not be fetched.
 */
export function exam(view) {
  return [
    '<div class="sit-exam practice-exam" data-state="exam">',
    topBar(view),
    `<div class="sit-banners">${banners(view)}</div>`,
    view.timeUp ? '<p class="sit-banner sit-banner-warn" role="alert">Time is up. Your test has been submitted.</p>' : "",
    tabs(view),
    `<nav class="sit-strip" aria-label="Questions">${tiles(view)}</nav>`,
    '<div class="sit-body">',
    `<div class="sit-main">${question(view)}</div>`,
    `<aside class="sit-side"><section class="card sit-grid-card" aria-label="Questions"><p class="sit-grid-title">${view.sections.length > 1 ? esc(view.sections[view.items[view.current].section].name) : "Questions"}</p><div class="sit-grid">${tiles(view)}</div>${legend()}</section>${summary(view)}${view.calcOpen ? calculator(view.calc) : ""}${keyHints()}</aside>`,
    "</div>",
    '<nav class="sit-bar" aria-label="Move between questions">',
    `<button type="button" class="btn" data-action="prev"${view.current === 0 ? " disabled" : ""}>${icon("i-sit-prev")}Prev</button>`,
    `<button type="button" class="btn" data-action="calculator" aria-expanded="${view.calcOpen ? "true" : "false"}">${icon("i-sit-calc")}Calculator</button>`,
    `<button type="button" class="btn btn-primary" data-action="${view.current === view.items.length - 1 ? "ask-submit" : "next"}">${view.current === view.items.length - 1 ? "Submit" : `Next${icon("i-sit-next")}`}</button>`,
    "</nav>",
    view.asking ? submitQuestion(view) : "",
    "</div>",
  ].join("");
}

// -- after ---------------------------------------------------------------------------

const WORDS = { right: "Correct", wrong: "Wrong", blank: "Not answered" };

function reviewItem(item, answers, missing = []) {
  const chosen = answers[String(item.id)];
  const result = outcome(item, answers);
  const options = item.options
    .map((o, i) => {
      const right = o.index === Number(item.answer);
      const mine = chosen !== undefined && chosen !== null && Number(chosen) === o.index;
      const notes = [right ? "correct answer" : "", mine ? "your answer" : ""].filter(Boolean);
      const cls = ["practice-option", right ? "right" : "", mine && !right ? "wrong" : ""].filter(Boolean).join(" ");
      return `<li class="${cls}"><span class="sit-letter" aria-hidden="true">${LETTERS[i]}</span><span class="practice-option-text"><span class="sr">Option ${LETTERS[i]}: </span>${mathsHtml(o.text)}${picture(o.picture, "sit-option-picture", missing)}${notes.length ? ` <strong class="practice-mark">(${notes.join(", ")})</strong>` : ""}</span></li>`;
    })
    .join("");
  const letter = LETTERS[item.options.findIndex((o) => o.index === Number(item.answer))];
  return [
    `<li class="card practice-review-item" data-outcome="${result}">`,
    `<p class="practice-review-head"><span class="sit-count">Question ${item.number}</span><span class="practice-verdict practice-verdict-${result}">${WORDS[result]}</span></p>`,
    item.topic ? `<p class="sit-small">${esc(item.topic)}</p>` : "",
    `<p class="practice-review-stem">${mathsHtml(item.stem, { lines: true })}</p>`,
    picture(item.picture, "sit-picture", missing),
    `<ol class="practice-options">${options}</ol>`,
    `<p><strong>Answer: ${letter}.</strong> ${mathsHtml(item.explanation, { lines: true })}</p>`,
    "</li>",
  ].join("");
}

/**
 * The result: the score per subject and the total, the time used, Copy result, the call
 * to action, and every question with its answer and explanation.
 */
export function results({ attempt, cta, ctaHref, onlyWrong = false, copied = "", missing = [] }) {
  const result = score(attempt.paper, attempt.answers);
  const items = itemsOf(attempt.paper);
  const mock = result.subjects.length > 1;
  const rows = result.subjects
    .map((s) => `<tr><th scope="row">${esc(s.name)}</th><td>${s.correct} of ${s.questions}</td><td><strong>${s.score}</strong>/100</td></tr>`)
    .join("");
  const wrong = items.filter((it) => outcome(it, attempt.answers) !== "right").length;
  const review = attempt.paper.sections
    .map((section, s) => {
      const shown = items.filter((it) => it.section === s && (!onlyWrong || outcome(it, attempt.answers) !== "right"));
      return [
        `<section class="practice-review-section" aria-labelledby="review-${s}">`,
        `<h4 id="review-${s}">${esc(section.name)}</h4>`,
        shown.length
          ? `<ol class="practice-review">${shown.map((it) => reviewItem(it, attempt.answers, missing)).join("")}</ol>`
          : "<p>Every question in this subject was right.</p>",
        "</section>",
      ].join("");
    })
    .join("");
  return [
    '<section class="practice-results" data-state="results" aria-labelledby="practice-results-title">',
    '<div class="card practice-score">',
    `<h2 id="practice-results-title" tabindex="-1">${attempt.byClock ? "Time is up. Here is your result." : "Your result"}</h2>`,
    mock
      ? `<p class="practice-total"><span class="practice-total-figure">${result.total}</span><span>/${result.outOf}</span></p>`
      : `<p class="practice-total"><span class="practice-total-figure">${result.subjects[0].score}</span><span>/100</span></p>`,
    '<table class="practice-scores">',
    "<caption>Score per subject</caption>",
    '<thead><tr><th scope="col">Subject</th><th scope="col">Correct</th><th scope="col">Score</th></tr></thead>',
    `<tbody>${rows}</tbody>`,
    mock ? `<tfoot><tr><th scope="row">Total</th><td>${result.correct} of ${result.questions}</td><td><strong>${result.total}</strong>/${result.outOf}</td></tr></tfoot>` : "",
    "</table>",
    `<p class="practice-time">Time used: <strong>${esc(timeUsed(attempt))}</strong></p>`,
    '<div class="sit-actions">',
    '<button type="button" class="btn btn-primary" data-action="copy">Copy result</button>',
    `<button type="button" class="btn" data-action="again">${mock ? "Take another mock" : "Take another test"}</button>`,
    "</div>",
    `<p class="practice-copied" role="status">${esc(copied)}</p>`,
    "</div>",
    '<aside class="card practice-cta" aria-label="Classnode CBT for schools">',
    `<p>${esc(cta)}</p>`,
    `<p><a class="btn btn-primary" href="${esc(ctaHref)}">${esc(TEXT.CTA_LINK)}</a></p>`,
    "</aside>",
    '<section class="practice-review-all" aria-labelledby="practice-review-title">',
    '<h3 id="practice-review-title">Review every question</h3>',
    `<div class="practice-filter" role="group" aria-label="Which questions to show"><button type="button" class="btn${onlyWrong ? "" : " on"}" data-action="show-all" aria-pressed="${onlyWrong ? "false" : "true"}">All ${items.length}</button><button type="button" class="btn${onlyWrong ? " on" : ""}" data-action="show-wrong" aria-pressed="${onlyWrong ? "true" : "false"}">Wrong or blank (${wrong})</button></div>`,
    review,
    "</section>",
    "</section>",
  ].join("");
}
