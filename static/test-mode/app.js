/**
 * The mode page: `/tests/mode/#<test id>`, beside the Tests page, linked from a draft's
 * own page. (docs/cbt.md, step 6)
 *
 * The teacher changes a working copy (`states.draftOf()`) and saves it with one tap. A
 * number typed is kept at once and only the running sentence is redrawn, so the box in
 * hand keeps its focus.
 */

import * as api from "./api.js";
import * as states from "./states.js";

const { REFUSAL } = api;

/** The markup for one state. Pure, so every branch is testable. */
export function htmlFor(state, { portal = "" } = {}) {
  switch (state.step) {
    case "mode":
      return states.modeView(state);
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

export async function load(testId, { fetchImpl = fetch } = {}) {
  const answer = await api.fetchMode({ testId, fetchImpl });
  if (!answer.ok) return answer.rejected ? { step: REFUSAL.NOT_YOURS, detail: answer.detail } : refusal(answer);
  return { step: "mode", view: answer.body, draft: states.draftOf(answer.body), detail: "", done: "" };
}

/** A typed value kept on the working copy. Pure. */
export function withField(draft, field, value, checked) {
  if (field === "calculator" || field === "keep") return { ...draft, [field]: Boolean(checked) };
  if (field === "question_count" || field === "duration") return { ...draft, [field]: value };
  const row = /^count-(\d+)$/.exec(field || "");
  if (row) {
    const i = Number(row[1]);
    return { ...draft, subjects: draft.subjects.map((s, j) => (j === i ? { ...s, question_count: value } : s)) };
  }
  return draft;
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

  const counted = () => {
    const tally = root.querySelector ? root.querySelector("[data-tally]") : null;
    if (tally) tally.textContent = states.tally(state.draft);
  };

  root.addEventListener("click", async (event) => {
    const hit = event.target.closest("[data-action]");
    if (!hit || hit.tagName === "INPUT" || state.step !== "mode") return null;
    const { action } = hit.dataset;
    if (action === "add-subject") {
      state = { ...state, draft: states.withSubject(state.view, state.draft), done: "" };
      return draw();
    }
    if (action === "remove-subject") {
      const i = Number(hit.dataset.row);
      state = { ...state, draft: { ...state.draft, subjects: state.draft.subjects.filter((_, j) => j !== i) }, done: "" };
      return draw();
    }
    if (action === "save-mode") {
      const result = await api.saveMode({ testId: state.view.test.id, mode: states.modeFrom(state.draft), fetchImpl });
      if (result.refusal) state = refusal(result);
      else if (!result.ok) state = { ...state, detail: result.detail, done: "" };
      else state = { ...state, view: result.body, draft: states.draftOf(result.body), detail: "", done: "Saved. The test sits in this mode once it is approved." };
      return draw();
    }
    return null;
  });

  root.addEventListener("change", (event) => {
    const input = event.target;
    if (state.step !== "mode" || !input || !input.dataset) return;
    if (input.dataset.action === "kind") {
      state = { ...state, draft: states.withKind(state.view, state.draft, input.value), done: "", detail: "" };
      draw();
    } else if (input.dataset.subject !== undefined) {
      const i = Number(input.dataset.subject);
      const subjectId = Number(input.value);
      const count = (((state.view.defaults || {}).utme_style || {})[String(subjectId)] || {}).question_count || 40;
      const subjects = state.draft.subjects.map((s, j) => (j === i ? { subject_id: subjectId, question_count: count } : s));
      state = { ...state, draft: { ...state.draft, subjects }, done: "" };
      draw();
    } else if (input.dataset.field) {
      state = { ...state, draft: withField(state.draft, input.dataset.field, input.value, input.checked), done: "" };
      counted();
    }
  });

  root.addEventListener("input", (event) => {
    const input = event.target;
    if (state.step !== "mode" || !input || !input.dataset || !input.dataset.field || input.type === "checkbox") return;
    state = { ...state, draft: withField(state.draft, input.dataset.field, input.value), done: "" };
    counted();
  });

  return { state: () => state, route };
}

if (typeof document !== "undefined") {
  const root = document.getElementById("test-mode");
  if (root) {
    // An enhancement: if it cannot load, the subject select opens the system menu.
    import("../web/picker.js").then((picker) => picker.enhanceSelects(root), () => {});
    mount(root);
  }
}
