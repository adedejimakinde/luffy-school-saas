/**
 * Every screen of `/sit/`, as a pure function of what the school sent and what the
 * student has done. `docs/cbt.md`, step 4, and the approved design of the exam screen.
 *
 * Strings rather than DOM, for `checker/states.js`' reason: `node --test` asserts each
 * one with no browser. Every value a teacher or a student typed goes through `esc()`: a
 * question is plain text, drawn as text, never as markup.
 *
 * **There is no answer key to draw.** The paper the school sends carries none
 * (`cbt.paper.for_device()`), and nothing here says which option is right.
 *
 * One exam screen for every width: two columns on a computer or a tablet (the question
 * card on the left; the number grid, the summary and the keyboard hints on the right), and
 * on a phone a compact top bar, a strip of question numbers, the question, and a bar
 * fixed at the foot with Previous, Calculator and Next. `sit.css` makes the change.
 *
 * The parts the free CBT practice draws too (the timer, the legend, the calculator and the
 * submit question) are `screen.js`, re-exported here.
 */

import { esc, keepTogether } from "../web/html.js";
import { mathsHtml } from "../web/maths.js";
import { WARN_MS } from "./clock.js";
import { calculator, LETTERS, legend, submitQuestion, timer } from "./screen.js";
import * as modes from "./modes.js";

export { calculator, LETTERS, legend, submitQuestion, timer };


const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
const icon = (name) => `<svg class="icon" aria-hidden="true"><use href="#${name}"/></svg>`;

/** The school's crest, or its initials in a tile of its colour. */
function crest(school) {
  if (!school || !school.name) return "";
  return `<span class="crest" aria-hidden="true">${
    school.crest ? `<img src="${esc(school.crest)}" alt="" width="40" height="40">` : esc(school.initials || "")
  }</span>`;
}

function noteOf(detail, kind = "stop") {
  return detail ? `<p class="sit-note sit-note-${kind}" role="alert">${esc(detail)}</p>` : "";
}

// -- the door -------------------------------------------------------------------------

/**
 * The door: the code on the board, the admission number and the PIN on the slip.
 *
 * The PIN box is always drawn empty and the other two are kept, as the checker does:
 * a PIN left in a box on a lab computer is a PIN the next student can read.
 */
export function door({ school = {}, code = "", number = "", detail = "", fragile = false } = {}) {
  return [
    '<section class="sit-door state" data-state="door">',
    `<div class="sit-door-head">${crest(school)}<p class="sit-school">${esc(school.name || "")}</p></div>`,
    "<h1>Sit a test</h1>",
    "<p>Type the test code your teacher gives you, and your admission number and exam PIN from your exam slip.</p>",
    noteOf(detail),
    fragile
      ? '<p class="sit-note sit-note-warn" role="note">This browser may not keep your answers if the power goes off. Use Chrome if this computer has it.</p>'
      : "",
    '<form class="sit-form" data-form="door" novalidate>',
    '<label for="code">Test code</label>',
    `<input id="code" name="code" autocomplete="off" autocapitalize="characters" spellcheck="false" maxlength="12" value="${esc(code)}" required>`,
    '<label for="number">Admission number</label>',
    `<input id="number" name="number" autocomplete="off" autocapitalize="characters" spellcheck="false" value="${esc(number)}" required>`,
    '<label for="pin">Exam PIN</label>',
    '<input id="pin" name="pin" inputmode="numeric" autocomplete="off" spellcheck="false" placeholder="1234 5678" required>',
    '<button type="submit" class="submit">Continue</button>',
    "</form>",
    '<p class="sit-small">Your teacher is watching the room. This page does not lock your computer.</p>',
    "</section>",
  ].join("");
}

/** "Is this you?", before the clock starts. */
export function confirm({ school = {}, who, test, resuming = false, minutesLeft = null, busy = false, detail = "" }) {
  const facts = [
    ["Name", who.name],
    ["Class", who.class_name],
    ["Admission number", who.admission_number],
  ];
  const about = resuming
    ? `You have started this test already. Your answers are kept and about ${plural(minutesLeft || 0, "minute is", "minutes are")} left.`
    : `${plural(test.questions, "question", "questions")}, ${plural(test.duration, "minute", "minutes")}. The clock starts when you press Start.`;
  return [
    '<section class="sit-door state" data-state="confirm">',
    `<div class="sit-door-head">${crest(school)}<p class="sit-school">${esc(school.name || "")}</p></div>`,
    "<h1>Is this you?</h1>",
    `<dl class="sit-who">${facts.map(([k, v]) => `<div><dt>${k}</dt><dd>${esc(v)}</dd></div>`).join("")}</dl>`,
    `<p><strong>${esc(test.title)}</strong></p>`,
    test.mode === modes.UTME && (test.subjects || []).length
      ? `<p>Subjects: ${esc(test.subjects.join(", "))}. One timer for the whole sitting, and one submit at the end.</p>`
      : "",
    `<p>${esc(about)}</p>`,
    test.mode === modes.UTME ? '<p class="sit-small">On a keyboard: A to D choose, N next, P previous, S submit.</p>' : "",
    noteOf(detail),
    '<div class="sit-actions">',
    `<button type="button" class="submit" data-action="start"${busy ? " disabled" : ""}>${resuming ? "Carry on" : "Start the test"}</button>`,
    '<button type="button" class="btn" data-action="not-me">This is not me</button>',
    "</div>",
    "</section>",
  ].join("");
}

// -- the exam screen ----------------------------------------------------------------

/** One numbered tile: answered, not answered, flagged, current. `n` is its number as the
 * student reads it (within its subject, in a UTME-style sitting); `index` its place in the paper. */
function tile(n, { answered, flagged, current, disabled, index = n - 1 }) {
  const said = [`Question ${n}`, answered ? "answered" : "not answered", flagged ? "flagged for review" : "", current ? "the one shown" : ""]
    .filter(Boolean)
    .join(", ");
  const cls = ["tile", answered ? "answered" : "", flagged ? "flagged" : "", current ? "current" : ""].filter(Boolean).join(" ");
  return `<button type="button" class="${cls}" data-action="go" data-index="${index}" aria-label="${esc(said)}"${current ? ' aria-current="true"' : ""}${disabled ? " disabled" : ""}>${n}</button>`;
}

function tiles(view) {
  const tabbed = modes.hasTabs(view);
  return modes
    .shownIndexes(view)
    .map((i) => [view.items[i], i])
    .map(([item, i]) =>
      tile(tabbed ? item.number : i + 1, {
        index: i,
        answered: view.answers[String(item.id)] !== undefined && view.answers[String(item.id)] !== null,
        flagged: view.flags.includes(item.id),
        current: i === view.current,
        disabled: !view.canGoBack && i < view.current,
      }),
    )
    .join("");
}

function topBar(view) {
  const { student, title, school } = view;
  if (view.mode === modes.WASSCE) return modes.hallBar(view, { crest: crest(school), timer: timer(view.leftMs) });
  return [
    '<header class="sit-top">',
    '<div class="sit-top-in">',
    `<div class="sit-brand">${crest(school)}<div class="sit-brand-words"><p class="sit-test">${esc(title)}</p><p class="sit-school">${esc(school.name || "")}</p></div></div>`,
    timer(view.leftMs),
    `<div class="sit-student"><p class="sit-student-name">${esc(student.name)}</p><p class="sit-student-meta"><span>${esc(student.admission_number)}</span><span class="sit-class">${esc(student.class_name)}</span></p></div>`,
    "</div>",
    "</header>",
  ].join("");
}

function banners(view) {
  const out = [];
  if (!view.online) {
    out.push(
      `<p class="sit-banner sit-banner-offline" role="status">${icon("i-sit-offline")}<span>You're offline. Your answers are saved on this device and will send when you reconnect.</span></p>`,
    );
  }
  if (view.leftMs <= WARN_MS && view.leftMs > 0) {
    out.push('<p class="sit-banner sit-banner-warn" role="status">Less than 5 minutes left. Your answers submit by themselves at 00:00.</p>');
  }
  if (view.leftWarning) {
    out.push(
      '<p class="sit-banner sit-banner-left" role="alert"><span>You left the test&#39;s page. This has been recorded.</span><button type="button" class="btn" data-action="dismiss-left">OK</button></p>',
    );
  }
  return out.join("");
}

/**
 * A picture in the paper, or its description in its place once it could not be fetched
 * (`view.missing`): a picture that is not there never stands between a student and an
 * answer, and the words of the option still say what it showed.
 */
function picture(src, alt, className, missing = []) {
  if (!src) return "";
  if (missing.includes(src)) return `<span class="${className} sit-picture-missing">Picture: ${esc(alt || "")}</span>`;
  return `<img class="${className}" src="${esc(src)}" alt="${esc(alt || "")}">`;
}

function question(view) {
  const item = view.items[view.current];
  const missing = view.missing || [];
  const chosen = view.answers[String(item.id)];
  const flagged = view.flags.includes(item.id);
  const total = view.items.length;
  const saved = chosen === undefined || chosen === null
    ? '<p class="sit-saved sit-saved-none" data-saved>Not answered yet</p>'
    : `<p class="sit-saved" data-saved role="status">${icon("i-sit-check")}Answer saved</p>`;
  return [
    `<section class="card sit-question" aria-labelledby="stem-${esc(item.id)}">`,
    '<div class="sit-question-head">',
    `<p class="sit-count">${esc(modes.countLine(view))}</p>`,
    `<button type="button" class="sit-flag${flagged ? " on" : ""}" data-action="flag" aria-pressed="${flagged ? "true" : "false"}">${flagged ? "Flagged for review" : "Flag for review"}</button>`,
    "</div>",
    `<p class="sit-stem" id="stem-${esc(item.id)}">${mathsHtml(item.stem, { lines: true })}</p>`,
    picture(item.image, item.image_alt, "sit-picture", missing),
    `<div class="sit-options" role="radiogroup" aria-labelledby="stem-${esc(item.id)}">`,
    item.options
      .map((o, i) => {
        const on = chosen === o.index;
        return `<button type="button" class="sit-option${on ? " chosen" : ""}" role="radio" aria-checked="${on ? "true" : "false"}" data-action="choose" data-option="${esc(o.index)}" data-key="${LETTERS[i]}"${view.closed ? " disabled" : ""}><span class="sit-letter" aria-hidden="true">${LETTERS[i]}</span><span class="sit-option-text"><span class="sr">Option ${LETTERS[i]}: </span>${mathsHtml(o.text)}${picture(o.image, o.image_alt, "sit-option-picture", missing)}</span></button>`;
      })
      .join(""),
    "</div>",
    '<div class="sit-question-foot">',
    `<button type="button" class="btn sit-prev" data-action="prev"${view.current === 0 || !view.canGoBack ? " disabled" : ""}>${icon("i-sit-prev")}Previous</button>`,
    saved,
    `<button type="button" class="btn btn-primary sit-next" data-action="next"${view.current === total - 1 ? " disabled" : ""}>Next${icon("i-sit-next")}</button>`,
    "</div>",
    "</section>",
  ].join("");
}

function summary(view) {
  const answered = view.items.filter((i) => view.answers[String(i.id)] !== undefined && view.answers[String(i.id)] !== null).length;
  return [
    '<section class="card sit-summary" aria-label="Your progress">',
    `<p class="sit-progress"><span>Answered <strong>${answered}</strong> of ${view.items.length}</span><span>Flagged <strong>${view.flags.length}</strong></span></p>`,
    view.calculator ? `<button type="button" class="btn sit-calc-open" data-action="calculator" aria-expanded="${view.calcOpen ? "true" : "false"}">${icon("i-sit-calc")}Calculator</button>` : "",
    '<button type="button" class="btn btn-primary sit-submit" data-action="ask-submit">Submit test</button>',
    "</section>",
  ].join("");
}


/**
 * The exam screen. `view` is:
 * `{ school, title, student, items, answers, flags, current, leftMs, online, calculator,
 *    calcOpen, calc, canGoBack, grid, asking, leftWarning, closed, timeUp, missing }`;
 * `missing` is the pictures that could not be fetched, each said by its description.
 */
export function exam(view) {
  const grid = view.grid
    ? `<section class="card sit-grid-card" aria-label="Questions"><p class="sit-grid-title">${esc(modes.gridTitle(view))}</p><div class="sit-grid">${tiles(view)}</div>${legend()}</section>`
    : "";
  return [
    `<div class="sit-exam${view.mode && view.mode !== "class" ? ` sit-mode-${esc(view.mode)}` : ""}" data-state="exam">`,
    topBar(view),
    modes.hasTabs(view) ? modes.tabs(view) : "",
    `<div class="sit-banners">${banners(view)}</div>`,
    view.timeUp
      ? '<p class="sit-banner sit-banner-warn" role="alert">Time is up. Your answers are being sent to the school.</p>'
      : "",
    view.grid ? `<nav class="sit-strip" aria-label="Questions">${tiles(view)}</nav>` : "",
    '<div class="sit-body">',
    `<main class="sit-main">${question(view)}</main>`,
    `<aside class="sit-side">${grid}${summary(view)}${view.calcOpen ? calculator(view.calc) : ""}${modes.keyHints(view)}</aside>`,
    "</div>",
    '<nav class="sit-bar" aria-label="Move between questions">',
    `<button type="button" class="btn" data-action="prev"${view.current === 0 || !view.canGoBack ? " disabled" : ""}>${icon("i-sit-prev")}Prev</button>`,
    view.calculator ? `<button type="button" class="btn" data-action="calculator" aria-expanded="${view.calcOpen ? "true" : "false"}">${icon("i-sit-calc")}Calculator</button>` : "",
    `<button type="button" class="btn btn-primary" data-action="next"${view.current === view.items.length - 1 ? " disabled" : ""}>Next${icon("i-sit-next")}</button>`,
    "</nav>",
    view.asking ? (modes.hasTabs(view) && view.sections.length > 1 ? modes.submitAsk(view) : submitQuestion(view)) : "",
    "</div>",
  ].join("");
}

// -- after ---------------------------------------------------------------------------

function when(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : keepTogether(d.toLocaleString("en-GB", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }));
}

/**
 * Submitted. **No score**: `docs/cbt.md` keeps scores until the teacher releases them
 * (step 5), so the screen says when the student will see it.
 */
export function finished({ school = {}, name = "", title = "", submittedAt = null, answered = 0, questions = 0, received = null, byClock = false, minutes = null, unsent = 0 }) {
  const first = String(name || "").split(" ")[0];
  const facts = [
    ["Submitted", when(submittedAt)],
    ["Answered", `${answered} of ${questions}`],
    ["Received by the school", received === null ? "Waiting to send" : received === answered ? `All ${received}` : `${received} of ${answered}`],
  ];
  if (minutes !== null) facts.push(["Time used", plural(minutes, "minute", "minutes")]);
  return [
    '<section class="sit-door sit-done state" data-state="finished">',
    `<div class="sit-door-head">${crest(school)}<p class="sit-school">${esc(school.name || "")}</p></div>`,
    `<span class="sit-done-mark">${icon("i-sit-check")}</span>`,
    `<h1>${byClock ? "Time is up. Your test is in." : "Submitted."} Well done${first ? `, ${esc(first)}` : ""}.</h1>`,
    `<p class="sit-small">${esc(title)}</p>`,
    `<dl class="sit-who">${facts.map(([k, v]) => `<div><dt>${k}</dt><dd>${esc(v)}</dd></div>`).join("")}</dl>`,
    "<p>Your score will show when your teacher releases it. Your parents see it then too.</p>",
    // Audit H-03: the computer keeps what the school did not answer, and says so.
    unsent
      ? `<p class="sit-unsent" role="alert">${plural(unsent, "choice", "choices")} on this computer did not reach the school. ` +
        "They are kept here. Tell your teacher before anyone else uses this computer.</p>"
      : '<p class="sit-small">Nothing about this test is left on this computer.</p>',
    '<button type="button" class="submit" data-action="done">Done</button>',
    "</section>",
  ].join("");
}

/** The time ran out while the device could not reach the school. */
export function waitingToSend({ school = {} } = {}) {
  return [
    '<section class="sit-door state" data-state="waiting">',
    `<div class="sit-door-head">${crest(school)}<p class="sit-school">${esc(school.name || "")}</p></div>`,
    "<h1>Time is up</h1>",
    "<p>Your answers are saved on this computer and will send when it reconnects. Do not close this page, and tell your teacher.</p>",
    "</section>",
  ].join("");
}

export function replaced({ school = {} } = {}) {
  return [
    '<section class="sit-door state" data-state="replaced">',
    `<div class="sit-door-head">${crest(school)}<p class="sit-school">${esc(school.name || "")}</p></div>`,
    "<h1>This test is open on another computer</h1>",
    "<p>Somebody signed in to this test with your slip on another computer, so it has stopped here. If that was you, carry on there: nothing you chose here is lost.</p>",
    "<p>If it was not you, tell your teacher now.</p>",
    "</section>",
  ].join("");
}

export function notMe({ school = {} } = {}) {
  return [
    '<section class="sit-door state" data-state="not-me">',
    `<div class="sit-door-head">${crest(school)}<p class="sit-school">${esc(school.name || "")}</p></div>`,
    "<h1>Nothing has started</h1>",
    "<p>Tell your teacher that the slip you used is not yours. This has been recorded.</p>",
    '<button type="button" class="submit" data-action="done">Back to the start</button>',
    "</section>",
  ].join("");
}

export function guardian() {
  return [
    '<section class="sit-door state" data-state="guardian" role="alert">',
    "<h1>Tests are sat with the student&#39;s exam slip</h1>",
    "<p>This device is signed in to a parent&#39;s account. Sign out of it first, then open this page again.</p>",
    "</section>",
  ].join("");
}

export function broken(detail = "") {
  return [
    '<section class="sit-door state" data-state="broken" role="alert">',
    "<h1>Something went wrong</h1>",
    `<p>${esc(detail) || "The test could not load. Check the connection and try again."}</p>`,
    '<button type="button" class="submit" data-action="done">Try again</button>',
    "</section>",
  ].join("");
}

export const TEXT = {
  OFFLINE: "You're offline. Your answers are saved on this device and will send when you reconnect.",
  WARN: "Less than 5 minutes left. Your answers submit by themselves at 00:00.",
  LEFT: "You left the test's page. This has been recorded.",
};
