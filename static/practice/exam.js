/**
 * The free CBT practice once it has started: the exam screen, the submit, and the
 * result with its review (`docs/cbt-practice.md`). Fetched by `app.js` at Start, with the
 * paper, so everything a test needs is on the device before the first question shows.
 *
 * - **Every choice is kept in the browser** as it is made (`ctx.store`), with the flags,
 *   the question shown and the deadline, so a reload carries on where it was.
 * - **The timer counts down to the deadline set at Start**; at 00:00 the test submits
 *   itself, with no question asked.
 * - **Nothing is sent** but the count of a finished test (`ctx.count`).
 * - **A picture that could not be fetched** (`pictureFailed`, offline before its question
 *   was ever shown) is said by its description in its place; it is asked for again when
 *   the network is back. Answering, the clock and the submit never wait on a picture.
 *
 * `run()` takes everything it touches from `ctx`, so `tests/js/practice.test.js` drives it
 * with no browser.
 */

import { keyFor, press, START } from "../sit/calculator.js";
import { formatLeft, spokenLeft, WARN_MS } from "../sit/clock.js";
import { LETTERS } from "../sit/screen.js";
import { anyMaths, prepareMaths } from "../web/maths.js";
import { copyText, itemsOf, sectionStarts } from "./paper.js";
import * as states from "./states.js";

/**
 * Before the first question of `paper`: with maths in it, KaTeX and the fonts its formulas
 * use are fetched now, so the test needs no network once it has started (`docs/maths.md`).
 */
export async function prepare(paper) {
  if (anyMaths(paper)) await prepareMaths(paper, { wait: 4000 });
}

/**
 * Sit `attempt` in `root`. `ctx` is `{ store, now, setTicker, clearTicker, doc, onLine,
 * clipboard, count, again, title, cta, ctaHref }`. Answers the page's events
 * (`handle`, `onKey`, `setOnline`); `app.js` passes them on.
 */
export function run(root, attempt, ctx) {
  const { store, now, setTicker, clearTicker, doc, onLine, clipboard } = ctx;
  const items = itemsOf(attempt.paper);
  let state = {};
  let ticker = null;
  let spoken = "";
  let shownQuestion = null;
  let missing = [];

  const leftMs = () => attempt.deadline - now();
  const keep = () => store.save(attempt);
  const item = () => items[attempt.current];

  function view() {
    return {
      title: ctx.title,
      sections: attempt.paper.sections,
      items,
      answers: attempt.answers,
      flags: attempt.flags,
      current: attempt.current,
      leftMs: leftMs(),
      online: state.online,
      calcOpen: state.calcOpen,
      calc: state.calc,
      asking: state.asking,
      closed: state.closed,
      timeUp: state.timeUp,
      missing,
    };
  }

  function draw() {
    const active = doc && doc.activeElement;
    const kept = active && active.dataset && root.contains && root.contains(active)
      ? { action: active.dataset.action, index: active.dataset.index, option: active.dataset.option }
      : null;
    root.innerHTML = state.step === "results"
      ? states.results({ attempt, cta: ctx.cta, ctaHref: ctx.ctaHref, onlyWrong: state.onlyWrong, copied: state.copied, missing })
      : states.exam(view());
    if (doc && doc.body && doc.body.classList) doc.body.classList.toggle("practice-sitting", state.step === "exam");
    if (!root.querySelector) return;
    if (state.step === "exam" && state.asking) {
      const yes = root.querySelector('.sit-dialog [data-action="submit"]');
      if (yes && yes.focus) yes.focus();
      return;
    }
    if (state.step === "exam" && shownQuestion !== attempt.current) {
      // The phone's strip keeps the question shown in view.
      shownQuestion = attempt.current;
      const tile = root.querySelector(".sit-strip .current");
      const strip = tile && tile.parentElement;
      if (strip && strip.scrollTo) strip.scrollTo({ left: Math.max(0, tile.offsetLeft - strip.clientWidth / 2 + tile.clientWidth / 2) });
    }
    if (!kept || !kept.action) return;
    let selector = `[data-action="${kept.action}"]`;
    if (kept.index !== undefined) selector += `[data-index="${kept.index}"]`;
    if (kept.option !== undefined) selector += `[data-option="${kept.option}"]`;
    const again = root.querySelector(selector);
    if (again && again.focus) again.focus({ preventScroll: true });
  }

  /** The countdown, without drawing the page again; at 00:00, the submit. */
  function tick() {
    if (state.step !== "exam") return;
    const left = leftMs();
    const warn = left <= WARN_MS;
    if (warn !== state.warned) {
      state.warned = warn;
      draw();
    } else if (root.querySelectorAll) {
      for (const shown of root.querySelectorAll("[data-timer-value]")) shown.textContent = formatLeft(left);
    }
    const said = spokenLeft(left);
    if (said !== spoken && root.querySelector) {
      spoken = said;
      const timer = root.querySelector("[data-timer]");
      if (timer) timer.setAttribute("aria-label", said);
    }
    if (left <= 0) finish({ byClock: true });
  }

  function stop() {
    if (ticker !== null) clearTicker(ticker);
    ticker = null;
  }

  function showResults() {
    stop();
    state = { step: "results", onlyWrong: false, copied: "" };
    draw();
    const heading = root.querySelector && root.querySelector("#practice-results-title");
    if (heading && heading.focus) heading.focus();
    if (root.scrollIntoView) root.scrollIntoView({ block: "start" });
  }

  /** Submit: by the candidate, after the question, or by the clock at 00:00. */
  function finish({ byClock = false } = {}) {
    if (attempt.finishedAt) return;
    attempt.finishedAt = Math.min(now(), attempt.deadline);
    attempt.byClock = byClock;
    keep();
    ctx.count("finished", attempt);
    showResults();
  }

  function choose(optionIndex) {
    if (state.step !== "exam" || state.closed || leftMs() <= 0) return;
    attempt.answers = { ...attempt.answers, [String(item().id)]: Number(optionIndex) };
    keep();
    draw();
  }

  function go(index) {
    if (state.step !== "exam") return;
    attempt.current = Math.max(0, Math.min(items.length - 1, index));
    keep();
    draw();
  }

  function flag() {
    if (state.step !== "exam") return;
    const id = item().id;
    attempt.flags = attempt.flags.includes(id) ? attempt.flags.filter((f) => f !== id) : [...attempt.flags, id];
    keep();
    draw();
  }

  function calcPress(key) {
    state.calc = press(state.calc, key);
    const shown = root.querySelector && root.querySelector(".sit-calc-shown");
    if (shown) shown.textContent = state.calc.shown;
    else draw();
  }

  async function copy() {
    const text = copyText(attempt);
    let done = false;
    try {
      if (clipboard && clipboard.writeText) {
        await clipboard.writeText(text);
        done = true;
      }
    } catch {
      done = false;
    }
    if (!done && doc && doc.createElement && doc.body) {
      const area = doc.createElement("textarea");
      area.value = text;
      area.setAttribute("readonly", "");
      area.className = "sr";
      doc.body.appendChild(area);
      area.select();
      try {
        done = doc.execCommand("copy");
      } catch {
        done = false;
      }
      area.remove();
    }
    state.copied = done ? "Result copied. Paste it anywhere." : "Copying did not work here. Select the result and copy it yourself.";
    draw();
    return text;
  }

  /** A button pressed: `action` is its `data-action`, `hit` the button. */
  function handle(action, hit) {
    if (action === "again") {
      stop();
      return ctx.again(attempt);
    }
    if (state.step === "results") {
      if (action === "copy") return copy();
      if (action === "show-all" || action === "show-wrong") {
        state.onlyWrong = action === "show-wrong";
        return draw();
      }
      return null;
    }
    if (action === "choose") return choose(hit.dataset.option);
    if (action === "next") return go(attempt.current + 1);
    if (action === "prev") return go(attempt.current - 1);
    if (action === "go") return go(Number(hit.dataset.index));
    if (action === "section") return go(sectionStarts(attempt.paper)[Number(hit.dataset.index)] || 0);
    if (action === "flag") return flag();
    if (action === "calculator") {
      state.calcOpen = !state.calcOpen;
      return draw();
    }
    if (action === "calc") return calcPress(hit.dataset.calc);
    if (action === "ask-submit") {
      state.asking = true;
      return draw();
    }
    if (action === "keep") {
      state.asking = false;
      return draw();
    }
    if (action === "submit") return finish({ byClock: false });
    return null;
  }

  function onKey(event) {
    if (state.step !== "exam" || event.ctrlKey || event.metaKey || event.altKey) return;
    const target = event.target || {};
    if (target.tagName === "INPUT" || target.tagName === "TEXTAREA") return;
    if (state.asking) {
      if (event.key === "Escape") {
        state.asking = false;
        draw();
      }
      return;
    }
    if (state.calcOpen) {
      const key = keyFor(event.key);
      if (key && !/^[a-wyz]$/i.test(event.key)) {
        if (event.preventDefault) event.preventDefault();
        if (event.key === "Escape") {
          state.calcOpen = false;
          draw();
          return;
        }
        calcPress(key);
        return;
      }
    }
    const k = String(event.key || "").toUpperCase();
    const at = LETTERS.indexOf(k);
    if (k.length === 1 && at >= 0 && at < item().options.length) {
      if (event.preventDefault) event.preventDefault();
      choose(item().options[at].index);
    } else if (k === "N") go(attempt.current + 1);
    else if (k === "P") go(attempt.current - 1);
    else if (k === "F") flag();
  }

  function setOnline(online) {
    // Back online, the pictures that could not be fetched are asked for again.
    const retry = online && missing.length > 0;
    if (retry) missing = [];
    const changed = state.step === "exam" && online !== state.online;
    if (changed) state.online = online;
    if (retry || changed) draw();
  }

  /** A picture could not be fetched: say it by its description, and never ask again while offline. */
  function pictureFailed(src) {
    if (!src || missing.includes(src)) return;
    missing = [...missing, src];
    draw();
  }

  // Opening: the result if it was submitted, the submit if the time ran out while the
  // page was closed, and otherwise the question it was on.
  if (attempt.finishedAt) showResults();
  else if (leftMs() <= 0) {
    state = { step: "exam" };
    finish({ byClock: true });
  } else {
    attempt.current = Math.min(attempt.current || 0, items.length - 1);
    state = { step: "exam", online: onLine(), calcOpen: false, calc: START, asking: false, closed: false, timeUp: false, warned: false };
    draw();
    if (doc && doc.defaultView && doc.defaultView.scrollTo) doc.defaultView.scrollTo(0, 0);
    ticker = setTicker(tick, 1000);
    tick();
  }

  return { handle, onKey, setOnline, pictureFailed, tick, finish, choose, go, flag, copy, stop, state: () => state, missing: () => missing };
}
