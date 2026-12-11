/** The Tests page: banks, questions, tests, approval and preview. (docs/module-notes.md) */

import * as api from "./api.js";
import * as choose from "./choose.js";
import * as states from "./states.js";

const { REFUSAL } = api;

/** The markup for one state. Pure, so every branch is testable. */
export function htmlFor(state, { portal = "" } = {}) {
  switch (state.step) {
    case "tests":
      return states.testsView(state.tests, state);
    case "banks":
      return states.banksView(state.banks);
    case "bank":
      return states.bankView(state.bank, state);
    case "question":
      return states.questionForm(state.bank, state.question, state);
    case "test-form":
      return states.testForm(state.choices, state.test, state);
    case "test":
      return states.testView(state.test, state);
    case "choose":
      return choose.chooseView(state);
    case "preview":
      return states.previewView(state.testId, state.paper);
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

/** `#bank/3/2` → `["bank", "3", "2"]`. */
export function routeOf(hash) {
  const parts = String(hash || "").replace(/^#\/?/, "").split("/").filter(Boolean);
  return parts.length ? parts : ["tests"];
}

const refusal = (answer) => ({ step: answer.refusal, ...answer.body });

/** What a route shows, read from the school. */
export async function load(route, { fetchImpl = fetch } = {}) {
  const [view, a, b, c] = route;
  if (view === "banks") {
    const answer = await api.fetchBanks({ fetchImpl });
    return answer.ok ? { step: "banks", banks: answer.body } : refusal(answer);
  }
  if (view === "bank" || view === "question") {
    const answer = await api.fetchBank({ subjectId: a, level: b, fetchImpl });
    if (!answer.ok) return answer.rejected ? { step: REFUSAL.WRONG_HOST } : refusal(answer);
    if (view === "bank") return { step: "bank", bank: answer.body };
    const question = c === "new" ? null : answer.body.questions.find((q) => String(q.id) === String(c)) || null;
    if (c !== "new" && !question) return { step: REFUSAL.WRONG_HOST };
    return { step: "question", bank: answer.body, question, values: null };
  }
  if (view === "new-test" || view === "edit-test") {
    const list = await api.fetchTests({ fetchImpl });
    if (!list.ok) return refusal(list);
    let test = null;
    if (view === "edit-test") {
      const answer = await api.fetchTest({ testId: a, fetchImpl });
      if (!answer.ok) return answer.rejected ? { step: REFUSAL.WRONG_HOST } : refusal(answer);
      test = answer.body;
    }
    return { step: "test-form", choices: list.body.choices, test };
  }
  if (view === "test") {
    const answer = await api.fetchTest({ testId: a, fetchImpl });
    if (!answer.ok) return answer.rejected ? { step: REFUSAL.WRONG_HOST } : refusal(answer);
    return { step: "test", test: answer.body };
  }
  if (view === "choose") {
    const answer = await api.fetchChoice({ testId: a, fetchImpl });
    if (!answer.ok) return answer.rejected ? { step: REFUSAL.WRONG_HOST } : refusal(answer);
    const draft = choose.draftOf(answer.body);
    const find = { text: "", topic: "*" };
    const loaded = { step: "choose", choice: answer.body, draft, page: null, find };
    return draft.selection === "hand" && answer.body.may_choose ? withPage(loaded, 1, { fetchImpl }) : loaded;
  }
  if (view === "preview") {
    const answer = await api.fetchPreview({ testId: a, fetchImpl });
    if (!answer.ok) return answer.rejected ? { step: "test", ...(await load(["test", a], { fetchImpl })), detail: answer.detail } : refusal(answer);
    return { step: "preview", testId: a, paper: answer.body };
  }
  const answer = await api.fetchTests({ fetchImpl });
  return answer.ok ? { step: "tests", tests: answer.body } : refusal(answer);
}

/** The choose screen with one page of the bank read in, or a sentence if it could not be. */
export async function withPage(state, page, { fetchImpl = fetch } = {}) {
  const answer = await api.fetchChoicePage({ testId: state.choice.test_id, ...state.find, page, fetchImpl });
  if (answer.ok) return { ...state, page: answer.body, detail: "" };
  if (answer.rejected) return { ...state, detail: answer.detail };
  return refusal(answer);
}

/** The question as the form holds it: four options, or five once asked for. */
export function questionFrom(form, count = null) {
  const n = count || (form.option4 ? 5 : 4);
  const options = [];
  for (let i = 0; i < n; i++) options.push(form[`option${i}`] ? form[`option${i}`].value : "");
  const correct = radio(form, "correct");
  return {
    stem: form.stem.value,
    options,
    correct_index: correct === null || correct === "" ? -1 : Number(correct),
    marks: Number(form.marks.value || 0),
    topic: form.topic.value,
    explanation: form.explanation.value,
    image_key: form.image_key.value,
    image_alt: form.image_alt.value,
    version: form.version ? Number(form.version.value) : 0,
  };
}

/** The ticked boxes called `name`. A form without `querySelectorAll` (a test's) gives "1,2". */
function checked(form, name) {
  if (!form.querySelectorAll) return String((form[name] || {}).value || "").split(",").filter(Boolean).map(Number);
  return Array.from(form.querySelectorAll(`input[name="${name}"]`)).filter((i) => i.checked).map((i) => Number(i.value));
}

/** The chosen radio's value, or null. */
function radio(form, name) {
  if (!form.querySelectorAll) return form[name] ? form[name].value : null;
  const hit = Array.from(form.querySelectorAll(`input[name="${name}"]`)).find((i) => i.checked);
  return hit ? hit.value : null;
}
const iso = (value) => (value ? new Date(value).toISOString() : "");

export function testFrom(form) {
  const [subjectId, level] = String(form.bank.value || "-").split("-");
  const on = (name) => Boolean(form[name] && form[name].checked);
  return {
    title: form.title.value,
    subject_id: Number(subjectId),
    level: Number(level),
    class_group_ids: checked(form, "class"),
    question_count: Number(form.question_count.value || 0),
    opens_at: iso(form.opens_at.value),
    closes_at: iso(form.closes_at.value),
    duration: Number(form.duration.value || 0),
    late_window: Number(form.late_window.value),
    shuffle_questions: on("shuffle_questions"),
    shuffle_options: on("shuffle_options"),
    can_go_back: on("can_go_back"),
    grid: on("grid"),
    calculator: on("calculator"),
    require_pin: on("require_pin"),
  };
}

export async function mount(root, { fetchImpl = fetch, location = window.location } = {}) {
  const portal = root.dataset.portal || "";
  // The sitting moved to its own page: an old `#sitting/<id>` link carries on there.
  const moved = (hash) => {
    const [view, id] = routeOf(hash);
    if (view !== "sitting" || !location.replace) return false;
    location.replace(`sitting/#${id || ""}`);
    return true;
  };
  if (moved(location.hash)) return { state: () => ({}), route: () => null };
  let state = await load(routeOf(location.hash), { fetchImpl });
  const draw = () => {
    root.innerHTML = htmlFor(state, { portal });
  };
  draw();
  const go = (hash) => {
    if (location.hash === hash) return route();
    location.hash = hash;
    return null;
  };
  const route = async () => {
    if (moved(location.hash)) return;
    state = await load(routeOf(location.hash), { fetchImpl });
    draw();
    if (root.scrollIntoView) root.scrollIntoView({ block: "start" });
  };
  if (typeof window !== "undefined" && window.addEventListener) window.addEventListener("hashchange", route);

  /** A refusal for the page, or a sentence on this view. */
  const answered = (result, next) => {
    if (result.ok) return next(result.body);
    if (result.refusal) state = refusal(result);
    else state = { ...state, detail: result.detail, confirming: null };
    draw();
    return null;
  };

  root.addEventListener("click", async (event) => {
    const hit = event.target.closest("[data-action]");
    if (!hit || hit.tagName === "INPUT" || hit.tagName === "SELECT") return;
    const { action } = hit.dataset;
    if (action.startsWith("ask-")) {
      state = { ...state, confirming: action.slice(4), detail: "", done: "" };
      return draw();
    }
    if (action === "keep") {
      state = { ...state, confirming: null };
      return draw();
    }
    if (action === "no-picture") {
      const form = root.querySelector('form[data-form="question"]');
      state = { ...state, values: { ...questionFrom(form), picture: null, image_key: "", image_alt: "" } };
      return draw();
    }
    if (state.step === "question" && (action === "retire" || action === "delete-question")) {
      const call = action === "retire" ? api.retireQuestion : api.deleteQuestion;
      const result = await call({ questionId: state.question.id, fetchImpl });
      return answered(result, () => go(`#bank/${state.bank.subject_id}/${state.bank.level}`));
    }
    if (state.step === "choose") {
      const draft = state.draft;
      if (action === "untick") {
        state = { ...state, draft: { ...draft, picked: draft.picked.filter((p) => String(p.id) !== String(hit.dataset.id)) }, done: "" };
        return draw();
      }
      if (action === "keep-new") {
        state = { ...state, draft: choose.keepNew(draft, Number(hit.dataset.id)), done: "" };
        return draw();
      }
      if (action === "page") {
        state = await withPage(state, Number(hit.dataset.page), { fetchImpl });
        draw();
        if (root.scrollIntoView) root.scrollIntoView({ block: "start" });
        return null;
      }
      if (action === "save-choice") {
        const result = await api.saveChoice({ testId: state.choice.test_id, choice: choose.choiceFrom(draft), fetchImpl });
        return answered(result, (saved) => {
          state = { ...state, choice: saved, draft: choose.draftOf(saved), detail: "", done: saved.problem ? "" : "Saved. Its questions are drawn this way when you send it for approval." };
          if (saved.problem) state.detail = saved.problem;
          draw();
        });
      }
    }
    if (state.step === "test") {
      const testId = state.test.id;
      if (action === "delete-test") return answered(await api.deleteTest({ testId, fetchImpl }), () => go("#"));
      const moves = { submit: "submit", withdraw: "withdraw", approve: "approve" };
      if (moves[action]) {
        const result = await api.moveTest({ testId, act: moves[action], fetchImpl });
        const said = { submit: "Sent for approval. Its questions are drawn and copied in.", withdraw: "Withdrawn. It is a draft again.", approve: "Approved. It opens as set." }[action];
        return answered(result, (test) => {
          state = { step: "test", test, done: said };
          draw();
        });
      }
    }
    return null;
  });

  root.addEventListener("change", async (event) => {
    const input = event.target;
    const action = input && input.dataset ? input.dataset.action : "";
    if (state.step === "question" && action === "count") {
      const form = input.form;
      const values = { ...questionFrom(form), picture: (state.values || {}).picture ?? (state.question || {}).picture ?? null };
      const options = values.options.slice(0, Number(input.value));
      while (options.length < Number(input.value)) options.push("");
      if (values.correct_index >= options.length) values.correct_index = -1;
      state = { ...state, values: { ...values, options } };
      draw();
    } else if (state.step === "question" && action === "picture" && input.files && input.files[0]) {
      const form = input.form;
      const typed = questionFrom(form);
      const result = await api.uploadPicture({ subjectId: state.bank.subject_id, level: state.bank.level, file: input.files[0], fetchImpl });
      if (!result.ok) return answered(result, () => null);
      state = { ...state, detail: "", values: { ...typed, picture: result.body, image_key: result.body.key } };
      draw();
    } else if (state.step === "choose" && (action === "selection" || action === "rest-from")) {
      const key = action === "selection" ? "selection" : "rest_from";
      state = { ...state, draft: { ...state.draft, [key]: input.value }, done: "" };
      if (state.draft.selection === "hand" && !state.page) state = await withPage(state, 1, { fetchImpl });
      draw();
    } else if (state.step === "choose" && action === "tick") {
      const question = ((state.page || {}).questions || []).find((q) => String(q.id) === String(input.value));
      if (!question) return;
      state = { ...state, draft: choose.ticked(state.draft, question, Boolean(input.checked)), done: "" };
      counted();
    } else if (state.step === "choose" && action === "topic-count") {
      countTopic(input);
    } else if (state.step === "test-form" && action === "bank") {
      const form = input.form;
      const kept = testFrom(form);
      state = { ...state, choice: input.value, test: state.test ? { ...state.test, ...kept, class_group_ids: [] } : null };
      draw();
      const again = root.querySelector('form[data-form="test"]');
      if (again) again.title.value = kept.title;
    }
  });

  /** The running count and the ticked list, redrawn in place, so the box in hand keeps its focus. */
  const counted = () => {
    const tally = root.querySelector ? root.querySelector("[data-tally]") : null;
    if (tally) tally.textContent = choose.tally(state.draft, state.choice.question_count);
    const block = root.querySelector ? root.querySelector("[data-ticked]") : null;
    if (block) block.innerHTML = choose.tickedBlock(state.draft);
  };
  const countTopic = (input) => {
    const n = Math.max(0, Math.floor(Number(input.value) || 0));
    state = { ...state, draft: { ...state.draft, counts: { ...state.draft.counts, [input.dataset.topic]: n } }, done: "" };
    counted();
  };
  root.addEventListener("input", (event) => {
    const input = event.target;
    if (state.step === "choose" && input && input.dataset && input.dataset.action === "topic-count") countTopic(input);
  });

  root.addEventListener("submit", async (event) => {
    const form = event.target;
    if (!form || !form.dataset) return;
    if (event.preventDefault) event.preventDefault();
    const kind = form.dataset.form;
    if (kind === "find" && state.step === "choose") {
      state = await withPage({ ...state, find: { text: form.text.value, topic: form.topic.value || "*" } }, 1, { fetchImpl });
      draw();
      return;
    }
    if (kind === "question") {
      const question = questionFrom(form);
      const { bank } = state;
      const result = state.question
        ? await api.editQuestion({ questionId: state.question.id, question, fetchImpl })
        : await api.addQuestion({ subjectId: bank.subject_id, level: bank.level, question, fetchImpl });
      if (!result.ok && result.rejected) {
        const picture = (state.values || {}).picture ?? (state.question || {}).picture ?? null;
        state = { ...state, detail: result.detail, values: { ...question, picture: question.image_key ? picture : null } };
        draw();
        return;
      }
      answered(result, () => go(`#bank/${bank.subject_id}/${bank.level}`));
    } else if (kind === "test") {
      const test = testFrom(form);
      const result = state.test ? await api.updateTest({ testId: state.test.id, test, fetchImpl }) : await api.createTest({ test, fetchImpl });
      if (!result.ok && result.rejected) {
        state = { ...state, detail: result.detail };
        draw();
        return;
      }
      answered(result, (saved) => go(`#test/${saved.id}`));
    } else if (kind === "send-back") {
      const result = await api.moveTest({ testId: state.test.id, act: "send-back", note: form.note.value, fetchImpl });
      answered(result, (test) => {
        state = { step: "test", test, done: "Sent back to its teacher, with your reason." };
        draw();
      });
    } else if (kind === "classes") {
      const result = await api.changeClasses({ testId: state.test.id, classGroupIds: checked(form, "class"), fetchImpl });
      answered(result, (test) => {
        state = { step: "test", test, done: "Classes changed. The change is logged." };
        draw();
      });
    }
  });

  return { state: () => state, route };
}

if (typeof document !== "undefined") {
  const root = document.getElementById("tests");
  if (root) {
    // An enhancement: if it cannot load, each select opens the system menu.
    import("../web/dates.js").then((dates) => dates.enhanceDates(root), () => {});
    import("../web/picker.js").then((picker) => picker.enhanceSelects(root), () => {});
    mount(root);
  }
}
