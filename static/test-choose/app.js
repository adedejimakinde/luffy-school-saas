/**
 * Choose the questions: `/tests/choose/#<test id>`, beside the Tests page, linked from a
 * draft's own page. At random from the whole bank, by topic, or by hand, kept on the draft
 * and drawn only when it is sent for approval. (docs/cbt.md, "Tests")
 *
 * The teacher changes a working copy (`states.draftOf()`) and saves it with one tap. A tick
 * or a number counts at once, redrawn in place, so the box in hand keeps its focus.
 */

import * as api from "./api.js";
import * as states from "./states.js";

const { REFUSAL } = api;

/** The markup for one state. Pure, so every branch is testable. */
export function htmlFor(state, { portal = "" } = {}) {
  switch (state.step) {
    case "choose":
      return states.chooseView(state);
    case REFUSAL.NOT_YOURS:
      return states.notYours(state);
    case REFUSAL.WRONG_HOST:
      return states.wrongHost();
    case REFUSAL.EXPIRED:
      return states.signedOut({ portal, expired: true });
    case REFUSAL.SIGNED_OUT:
      return states.signedOut({ portal });
    default:
      return states.broken();
  }
}

/** `#9` → `"9"`. */
export function testIdOf(hash) {
  return String(hash || "").replace(/^#\/?/, "").split("/").filter(Boolean)[0] || "";
}

const refusal = (answer) => ({ step: answer.refusal, ...answer.body });

/** The screen with one page of the bank read in, or a sentence if it could not be. */
export async function withPage(state, page, { fetchImpl = fetch } = {}) {
  const answer = await api.fetchChoicePage({ testId: state.choice.test_id, ...state.find, page, fetchImpl });
  if (answer.ok) return { ...state, page: answer.body, detail: "" };
  if (answer.rejected) return { ...state, detail: answer.detail };
  return refusal(answer);
}

/** The test's choice, read from the school, and its bank's first page when it is by hand. */
export async function load(testId, { fetchImpl = fetch } = {}) {
  const answer = await api.fetchChoice({ testId, fetchImpl });
  if (!answer.ok) return answer.rejected ? { step: REFUSAL.NOT_YOURS, detail: answer.detail } : refusal(answer);
  const draft = states.draftOf(answer.body);
  const loaded = { step: "choose", choice: answer.body, draft, page: null, find: { text: "", topic: "*" } };
  return draft.selection === "hand" && answer.body.may_choose ? withPage(loaded, 1, { fetchImpl }) : loaded;
}

export async function mount(root, { fetchImpl = fetch, location = window.location } = {}) {
  const portal = root.dataset.portal || "";
  let state = await load(testIdOf(location.hash), { fetchImpl });
  const draw = () => {
    root.innerHTML = htmlFor(state, { portal });
  };
  draw();
  const route = async () => {
    state = await load(testIdOf(location.hash), { fetchImpl });
    draw();
  };
  if (typeof window !== "undefined" && window.addEventListener) window.addEventListener("hashchange", route);

  /** The running count and the ticked list, redrawn in place. */
  const counted = () => {
    const tally = root.querySelector ? root.querySelector("[data-tally]") : null;
    if (tally) tally.textContent = states.tally(state.draft, state.choice.question_count);
    const block = root.querySelector ? root.querySelector("[data-ticked]") : null;
    if (block) block.innerHTML = states.tickedBlock(state.draft);
  };
  const countTopic = (input) => {
    const n = Math.max(0, Math.floor(Number(input.value) || 0));
    state = { ...state, draft: { ...state.draft, counts: { ...state.draft.counts, [input.dataset.topic]: n } }, done: "" };
    counted();
  };

  root.addEventListener("click", async (event) => {
    const hit = event.target.closest("[data-action]");
    if (!hit || hit.tagName === "INPUT" || state.step !== "choose") return null;
    const { action } = hit.dataset;
    const draft = state.draft;
    if (action === "untick") {
      state = { ...state, draft: { ...draft, picked: draft.picked.filter((p) => String(p.id) !== String(hit.dataset.id)) }, done: "" };
      return draw();
    }
    if (action === "keep-new") {
      state = { ...state, draft: states.keepNew(draft, Number(hit.dataset.id)), done: "" };
      return draw();
    }
    if (action === "page") {
      state = await withPage(state, Number(hit.dataset.page), { fetchImpl });
      draw();
      if (root.scrollIntoView) root.scrollIntoView({ block: "start" });
      return null;
    }
    if (action === "save-choice") {
      const result = await api.saveChoice({ testId: state.choice.test_id, choice: states.choiceFrom(draft), fetchImpl });
      if (result.refusal) state = refusal(result);
      else if (!result.ok) state = { ...state, detail: result.detail, done: "" };
      else {
        const saved = result.body;
        state = { ...state, choice: saved, draft: states.draftOf(saved), detail: saved.problem, done: saved.problem ? "" : "Saved. Its questions are drawn this way when you send it for approval." };
      }
      return draw();
    }
    return null;
  });

  root.addEventListener("change", async (event) => {
    const input = event.target;
    const action = input && input.dataset ? input.dataset.action : "";
    if (state.step !== "choose") return;
    if (action === "selection" || action === "rest-from") {
      state = { ...state, draft: { ...state.draft, [action === "selection" ? "selection" : "rest_from"]: input.value }, done: "" };
      if (state.draft.selection === "hand" && !state.page) state = await withPage(state, 1, { fetchImpl });
      draw();
    } else if (action === "tick") {
      const question = ((state.page || {}).questions || []).find((q) => String(q.id) === String(input.value));
      if (!question) return;
      state = { ...state, draft: states.ticked(state.draft, question, Boolean(input.checked)), done: "" };
      counted();
    } else if (action === "topic-count") {
      countTopic(input);
    }
  });

  root.addEventListener("input", (event) => {
    const input = event.target;
    if (state.step === "choose" && input && input.dataset && input.dataset.action === "topic-count") countTopic(input);
  });

  root.addEventListener("submit", async (event) => {
    const form = event.target;
    if (!form || !form.dataset || form.dataset.form !== "find" || state.step !== "choose") return;
    if (event.preventDefault) event.preventDefault();
    state = await withPage({ ...state, find: { text: form.text.value, topic: form.topic.value || "*" } }, 1, { fetchImpl });
    draw();
  });

  return { state: () => state, route };
}

if (typeof document !== "undefined") {
  const root = document.getElementById("test-choose");
  if (root) {
    // An enhancement: if it cannot load, the topic select opens the system menu.
    import("../web/picker.js").then((picker) => picker.enhanceSelects(root), () => {});
    mount(root);
  }
}
