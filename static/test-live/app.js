/**
 * The live view of a sitting: `/tests/live/#<test id>` or `#<test id>/<class id>`, and with
 * no test, the tests this login is named invigilator of. `docs/cbt.md`, "Live invigilation".
 *
 * It asks again every `refresh_seconds` (15) while the sitting runs, **paused while the tab
 * is hidden** (asked again as soon as it is shown), and **stopped** once the school says
 * nobody is writing and nobody else can start (`live: false`). Between answers each time
 * left counts down on this computer's clock, set against the school's on every answer, so
 * a computer whose clock is wrong still counts the school's time. A 429 says how long to
 * wait, and the page waits exactly that long.
 */

import * as api from "./api.js";
import * as states from "./states.js";

const { REFUSAL } = api;

/** `#9/3` → `["9", "3"]`. */
export function routeOf(hash) {
  return String(hash || "").replace(/^#\/?/, "").split("/").filter(Boolean);
}

function secondsClock(ms) {
  return new Date(ms).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

export function htmlFor(state, { portal = "", now = 0 } = {}) {
  switch (state.step) {
    case "live":
      return states.liveView(state.view, { now, status: state.status });
    case "mine":
      return states.mineView(state.tests);
    case "none":
      return states.noTests();
    case REFUSAL.NOT_YOURS:
      return states.notYours(state);
    case REFUSAL.EXPIRED:
      return states.signedOut({ portal, expired: true });
    case REFUSAL.SIGNED_OUT:
      return states.signedOut({ portal });
    default:
      return states.broken();
  }
}

const hiddenOf = (doc) => Boolean(doc && doc.visibilityState === "hidden");

export async function mount(
  root,
  {
    fetchImpl = fetch,
    location = window.location,
    doc = typeof document === "undefined" ? null : document,
    // Wrapped: a browser's timer called as a method of another object throws "Illegal invocation".
    timers = {
      setTimeout: (fn, ms) => setTimeout(fn, ms),
      clearTimeout: (id) => clearTimeout(id),
      setInterval: (fn, ms) => setInterval(fn, ms),
      clearInterval: (id) => clearInterval(id),
    },
    clock = () => Date.now(),
  } = {},
) {
  const portal = root.dataset.portal || "";
  let state = { step: "loading" };
  //: The school's clock minus this computer's, from the last answer.
  let offset = 0;
  let next = null;

  const schoolNow = () => clock() + offset;
  const draw = () => {
    root.innerHTML = htmlFor(state, { portal, now: schoolNow() });
  };
  const cancel = () => {
    if (next !== null) timers.clearTimeout(next);
    next = null;
  };
  const statusOf = (more) => ({ ...(state.status || {}), ...more });

  /** Ask again in `ms`, unless the view has stopped or the tab is hidden. */
  const schedule = (ms) => {
    cancel();
    if (state.step !== "live" || !state.view.live) return;
    if (hiddenOf(doc)) {
      state = { ...state, status: statusOf({ paused: true }) };
      return;
    }
    next = timers.setTimeout(refresh, ms);
  };

  async function refresh() {
    cancel();
    const [testId, classId] = routeOf(location.hash);
    if (!testId) {
      const answer = await api.fetchMine({ fetchImpl });
      if (answer.ok) state = { step: "mine", tests: answer.body.tests };
      else state = answer.refusal === REFUSAL.NOT_YOURS ? { step: "none" } : { step: answer.refusal, detail: answer.detail };
      return draw();
    }
    const answer = await api.fetchLive({ testId, classId: classId == null ? null : classId, fetchImpl });
    if (answer.ok) {
      const view = answer.body;
      offset = Date.parse(view.now) - clock();
      state = { step: "live", view, status: { updatedAt: secondsClock(Date.parse(view.now)), paused: false } };
      schedule(view.refresh_seconds * 1000);
      return draw();
    }
    if (answer.wait && state.step === "live") {
      state = { ...state, status: statusOf({ wait: answer.wait }) };
      draw();
      cancel();
      next = timers.setTimeout(() => {
        state = { ...state, status: statusOf({ wait: 0 }) };
        return refresh();
      }, answer.wait * 1000);
      return null;
    }
    if (answer.wait) {
      // Waiting before the first answer: say so, and ask once the wait is over.
      state = { step: "waiting" };
      root.innerHTML = `<p class="state state-loading" role="status">${states.refreshWords({ view: {}, wait: answer.wait })}</p>`;
      next = timers.setTimeout(refresh, answer.wait * 1000);
      return null;
    }
    if (answer.offline && state.step === "live") {
      // The school could not be reached: keep what it last said, and try again.
      state = { ...state, status: statusOf({ failedAt: secondsClock(clock()) }) };
      schedule(state.view.refresh_seconds * 1000);
      return draw();
    }
    state = { step: answer.refusal, detail: answer.detail };
    return draw();
  }

  /** Each time left, a second at a time, without redrawing the page. */
  const tick = () => {
    if (state.step !== "live" || !root.querySelectorAll) return;
    const now = schoolNow();
    for (const el of root.querySelectorAll("[data-deadline]")) {
      el.textContent = states.timeLeft(Number(el.dataset.deadline) - now);
    }
  };
  const ticking = timers.setInterval(tick, 1000);

  const shown = () => {
    if (state.step !== "live") return;
    if (hiddenOf(doc)) {
      cancel();
      state = { ...state, status: statusOf({ paused: true }) };
      return draw();
    }
    if (state.status && state.status.paused && state.view.live) return refresh();
    return null;
  };
  if (doc && doc.addEventListener) doc.addEventListener("visibilitychange", shown);
  if (typeof window !== "undefined" && window.addEventListener) window.addEventListener("hashchange", refresh);

  await refresh();
  return {
    state: () => state,
    refresh,
    shown,
    stop: () => {
      cancel();
      timers.clearInterval(ticking);
    },
  };
}

if (typeof document !== "undefined") {
  const root = document.getElementById("test-live");
  if (root) mount(root);
}
