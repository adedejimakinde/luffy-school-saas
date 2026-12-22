/**
 * The free CBT practice on www.classnode.co (`docs/cbt-practice.md`): the page's entry, and
 * all it runs before Start.
 *
 * - **Start fetches the paper and the exam screen together** (`/tools/cbt-practice/paper/`
 *   and `exam.js`), so once the first question shows the test needs no network: the
 *   paper carries its answers and explanations, and the test is marked here.
 * - **A test in progress is kept in the browser** (`store.js`) and reopened by a reload;
 *   one whose time ran out while the page was closed submits as the clock would have.
 * - **The only thing ever sent** is a count, "started" or "finished", with the mode and
 *   the subjects: no answer, score, name or time. One that cannot be sent waits in the
 *   browser and goes with the next.
 *
 * `mount()` takes everything it touches (fetch, storage, the clock, timers, the window,
 * the clipboard and how `exam.js` is loaded), so `tests/js/practice.test.js` drives it
 * with no browser.
 */

import * as ready from "./ready.js";
import { browserStorage, makeStore } from "./store.js";

/** How many subjects a mock adds to English. */
export const MOCK_CHOICES = 3;

function settingsOf(root) {
  const d = root.dataset || {};
  let options = [];
  try {
    options = JSON.parse(d.options || "[]");
  } catch {
    options = [];
  }
  return {
    mode: d.mode === "mock" ? "mock" : "subject",
    subject: d.subject || "",
    name: d.name || "",
    questions: d.questions || "",
    duration: d.duration || "",
    paperUrl: d.paper || "",
    countUrl: d.count || "",
    english: d.english || "use-of-english",
    englishName: d.englishName || "Use of English",
    options,
    cta: d.cta || "",
    ctaHref: d.ctaHref || "/",
  };
}

export function mount(
  root,
  {
    fetchImpl = (...a) => fetch(...a),
    storage = browserStorage(),
    now = () => Date.now(),
    setTicker = (fn, ms) => setInterval(fn, ms),
    clearTicker = (id) => clearInterval(id),
    win = typeof window !== "undefined" ? window : null,
    doc = typeof document !== "undefined" ? document : null,
    onLine = () => (typeof navigator === "undefined" ? true : navigator.onLine !== false),
    clipboard = typeof navigator !== "undefined" ? navigator.clipboard : null,
    loadExam = () => import("./exam.js"),
  } = {},
) {
  const page = settingsOf(root);
  const store = makeStore(storage, page.mode === "mock" ? "cbt-practice:mock" : `cbt-practice:subject:${page.subject}`);
  let state = { picked: [], detail: "", busy: false, broken: false };
  let exam = null;
  let sendingCounts = null;

  // -- the counts: the only thing ever sent ---------------------------------------------

  async function flushCounts() {
    let waiting = store.counts();
    while (waiting.length) {
      let answer;
      try {
        answer = await fetchImpl(page.countUrl, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(waiting[0]),
          credentials: "omit",
          keepalive: true,
        });
      } catch {
        return; // No network: they wait, and go with the next.
      }
      if (answer.status >= 500) return;
      waiting = waiting.slice(1);
      store.keepCounts(waiting);
    }
  }

  function sendCounts() {
    if (!page.countUrl) return Promise.resolve();
    if (!sendingCounts) sendingCounts = flushCounts().finally(() => (sendingCounts = null));
    return sendingCounts;
  }

  function count(event, attempt) {
    store.keepCounts([...store.counts(), { event, mode: attempt.mode, subjects: attempt.subjects }]);
    return sendCounts();
  }

  // -- before the test ------------------------------------------------------------------

  function draw() {
    if (state.broken) root.innerHTML = ready.broken(state.detail);
    else if (page.mode === "mock") {
      root.innerHTML = ready.readyMock({
        options: page.options, picked: state.picked, need: MOCK_CHOICES, english: page.englishName, detail: state.detail, busy: state.busy,
      });
    } else {
      root.innerHTML = ready.ready({ name: page.name, questions: page.questions, duration: page.duration, detail: state.detail, busy: state.busy });
    }
    if (doc && doc.body && doc.body.classList) doc.body.classList.remove("practice-sitting");
  }

  function again(attempt) {
    exam = null;
    store.clear();
    const picked = attempt ? attempt.subjects.filter((s) => s !== page.english) : [];
    state = { picked: page.mode === "mock" ? picked : [], detail: "", busy: false, broken: false };
    draw();
  }

  function sit(module, attempt) {
    exam = module.run(root, attempt, {
      store, now, setTicker, clearTicker, doc, onLine, clipboard, count, again,
      title: page.mode === "mock" ? "Full UTME mock" : `${page.name} practice`,
      cta: page.cta,
      ctaHref: page.ctaHref,
    });
    return exam;
  }

  async function start() {
    if (exam || state.busy) return null;
    if (page.mode === "mock" && state.picked.length !== MOCK_CHOICES) return null;
    const subjects = page.mode === "mock" ? [page.english, ...state.picked] : [page.subject];
    state.busy = true;
    state.detail = "";
    draw();
    const query = `?mode=${encodeURIComponent(page.mode)}&subjects=${encodeURIComponent(subjects.join(","))}`;
    const failed = (detail) => {
      state.busy = false;
      state.detail = detail;
      draw();
      return null;
    };
    let answer;
    let module;
    try {
      [answer, module] = await Promise.all([fetchImpl(page.paperUrl + query, { credentials: "omit", cache: "no-store" }), loadExam()]);
    } catch {
      return failed(ready.TEXT.NO_NETWORK);
    }
    let body = {};
    try {
      body = await answer.json();
    } catch {
      body = {};
    }
    if (answer.status !== 200 || !Array.isArray(body.sections)) {
      return failed(body.detail || "The questions could not load. Try again in a moment.");
    }
    await module.prepare?.(body);
    const startedAt = now();
    const attempt = {
      mode: page.mode,
      subjects,
      paper: body,
      answers: {},
      flags: [],
      current: 0,
      startedAt,
      deadline: startedAt + body.seconds * 1000,
      finishedAt: null,
    };
    store.save(attempt);
    count("started", attempt);
    state.busy = false;
    return sit(module, attempt);
  }

  // -- events -----------------------------------------------------------------------

  root.addEventListener("change", (event) => {
    const box = event.target;
    if (exam || !box || !box.dataset || box.dataset.action !== "pick") return;
    const picked = state.picked.filter((s) => s !== box.value);
    if (box.checked && picked.length < MOCK_CHOICES) picked.push(box.value);
    state.picked = picked;
    state.detail = "";
    draw();
    const again = root.querySelector && root.querySelector(`[data-action="pick"][value="${box.value}"]`);
    if (again && again.focus) again.focus();
  });

  root.addEventListener("click", (event) => {
    const hit = event.target && event.target.closest ? event.target.closest("[data-action]") : null;
    if (!hit) return null;
    const { action } = hit.dataset;
    if (exam) return exam.handle(action, hit);
    if (action === "start") return start();
    if (action === "reopen") {
      state.broken = false;
      return open();
    }
    return null;
  });

  // A picture that could not be fetched: an image's error does not bubble, so it is caught on the way down.
  root.addEventListener("error", (event) => {
    const img = event.target;
    if (exam && img && img.tagName === "IMG") exam.pictureFailed(img.getAttribute("src"));
  }, true);

  if (doc && doc.addEventListener) doc.addEventListener("keydown", (event) => exam && exam.onKey(event));
  if (win && win.addEventListener) {
    win.addEventListener("online", () => {
      if (exam) exam.setOnline(true);
      sendCounts();
    });
    win.addEventListener("offline", () => exam && exam.setOnline(false));
  }

  // -- opening --------------------------------------------------------------------------

  async function open() {
    const kept = store.load();
    sendCounts();
    if (!(kept && kept.paper && Array.isArray(kept.paper.sections) && kept.deadline)) {
      if (kept) store.clear();
      return draw();
    }
    try {
      const module = await loadExam();
      await module.prepare?.(kept.paper);
      return sit(module, kept);
    } catch {
      state = { ...state, broken: true, detail: ready.TEXT.NO_EXAM };
      return draw();
    }
  }

  const opened = open();
  return {
    ready: opened,
    exam: () => exam,
    state: () => state,
    start,
    sendCounts,
    store,
  };
}

if (typeof document !== "undefined") {
  const root = document.getElementById("practice");
  if (root) mount(root);
}
