/** The Tests page: banks, questions, tests, approval and preview. (docs/module-notes.md) */

import * as api from "./api.js";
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
  if (view === "preview") {
    const answer = await api.fetchPreview({ testId: a, fetchImpl });
    if (!answer.ok) return answer.rejected ? { step: "test", ...(await load(["test", a], { fetchImpl })), detail: answer.detail } : refusal(answer);
    return { step: "preview", testId: a, paper: answer.body };
  }
  const answer = await api.fetchTests({ fetchImpl });
  return answer.ok ? { step: "tests", tests: answer.body } : refusal(answer);
}

/**
 * Each option's picture as the form holds it, `{ image_key, image_alt }` in the order of
 * the options; `[]` when no option has one, which is what the school reads as "none".
 */
export function optionPicturesFrom(form, n) {
  const value = (name) => (form[name] ? form[name].value : "");
  const pictures = Array.from({ length: n }, (_, i) => ({ image_key: value(`option${i}_image_key`), image_alt: value(`option${i}_image_alt`) }));
  return pictures.some((p) => p.image_key) ? pictures : [];
}

/** The question as the form holds it: four options, or five once asked for. */
export function questionFrom(form, count = null) {
  const n = count || (form.option4 ? 5 : 4);
  const options = [];
  for (let i = 0; i < n; i++) options.push(form[`option${i}`] ? form[`option${i}`].value : "");
  const correct = radio(form, "correct");
  const optionPictures = optionPicturesFrom(form, n);
  return {
    stem: form.stem.value,
    options,
    correct_index: correct === null || correct === "" ? -1 : Number(correct),
    marks: Number(form.marks.value || 0),
    topic: form.topic.value,
    explanation: form.explanation.value,
    image_key: form.image_key.value,
    image_alt: form.image_alt.value,
    ...(optionPictures.length ? { option_pictures: optionPictures } : {}),
    version: form.version ? Number(form.version.value) : 0,
  };
}

/**
 * The options' pictures the form shows now (each the upload's answer, or null): kept in
 * `values.option_shown` while the form is open, so a redraw keeps every preview.
 */
function shownOptionPictures(state) {
  if (state.values && state.values.option_shown) return state.values.option_shown.slice();
  return ((state.question && state.question.option_pictures) || []).map((p) => (p && p.picture) || null);
}

/** What the form holds, with every picture it shows: the question's and the options'. */
function formValues(state, form) {
  return {
    ...questionFrom(form),
    picture: (state.values || {}).picture ?? (state.question || {}).picture ?? null,
    option_shown: shownOptionPictures(state),
  };
}

/** `values` with option `i`'s picture set to `picture` (the upload's answer) or taken away. */
function withOptionPicture(values, i, picture) {
  const n = values.options.length;
  const shown = Array.from({ length: n }, (_, k) => (values.option_shown || [])[k] || null);
  const typed = Array.from({ length: n }, (_, k) => (values.option_pictures || [])[k] || { image_key: shown[k] ? shown[k].key : "", image_alt: "" });
  shown[i] = picture;
  typed[i] = { image_key: picture ? picture.key : "", image_alt: picture ? typed[i].image_alt || "" : "" };
  return { ...values, option_shown: shown, option_pictures: typed };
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
      state = { ...state, values: { ...formValues(state, form), picture: null, image_key: "", image_alt: "" } };
      return draw();
    }
    if (action === "no-option-picture") {
      const form = root.querySelector('form[data-form="question"]');
      state = { ...state, values: withOptionPicture(formValues(state, form), Number(hit.dataset.option), null) };
      return draw();
    }
    if (state.step === "question" && (action === "retire" || action === "delete-question")) {
      const call = action === "retire" ? api.retireQuestion : api.deleteQuestion;
      const result = await call({ questionId: state.question.id, fetchImpl });
      return answered(result, () => go(`#bank/${state.bank.subject_id}/${state.bank.level}`));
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
      const values = formValues(state, form);
      const count = Number(input.value);
      const options = values.options.slice(0, count);
      while (options.length < count) options.push("");
      if (values.correct_index >= options.length) values.correct_index = -1;
      // A fifth option taken away takes its picture with it.
      const shown = Array.from({ length: count }, (_, k) => values.option_shown[k] || null);
      const typed = Array.from({ length: count }, (_, k) => (values.option_pictures || [])[k] || { image_key: shown[k] ? shown[k].key : "", image_alt: "" });
      state = { ...state, values: { ...values, options, option_shown: shown, option_pictures: typed } };
      draw();
    } else if (state.step === "question" && action === "picture" && input.files && input.files[0]) {
      const form = input.form;
      const typed = formValues(state, form);
      const result = await api.uploadPicture({ subjectId: state.bank.subject_id, level: state.bank.level, file: input.files[0], fetchImpl });
      if (!result.ok) return answered(result, () => null);
      state = { ...state, detail: "", values: { ...typed, picture: result.body, image_key: result.body.key } };
      draw();
    } else if (state.step === "question" && action === "option-picture" && input.files && input.files[0]) {
      // The question's own upload route: an option's picture is a question picture.
      const form = input.form;
      const typed = formValues(state, form);
      const result = await api.uploadPicture({ subjectId: state.bank.subject_id, level: state.bank.level, file: input.files[0], fetchImpl });
      if (!result.ok) return answered(result, () => null);
      state = { ...state, detail: "", values: withOptionPicture(typed, Number(input.dataset.option), result.body) };
      draw();
    } else if (state.step === "test-form" && action === "bank") {
      const form = input.form;
      const kept = testFrom(form);
      state = { ...state, choice: input.value, test: state.test ? { ...state.test, ...kept, class_group_ids: [] } : null };
      draw();
      const again = root.querySelector('form[data-form="test"]');
      if (again) again.title.value = kept.title;
    }
  });

  root.addEventListener("submit", async (event) => {
    const form = event.target;
    if (!form || !form.dataset) return;
    if (event.preventDefault) event.preventDefault();
    const kind = form.dataset.form;
    if (kind === "question") {
      const question = questionFrom(form);
      const { bank } = state;
      const result = state.question
        ? await api.editQuestion({ questionId: state.question.id, question, fetchImpl })
        : await api.addQuestion({ subjectId: bank.subject_id, level: bank.level, question, fetchImpl });
      if (!result.ok && result.rejected) {
        const picture = (state.values || {}).picture ?? (state.question || {}).picture ?? null;
        state = { ...state, detail: result.detail, values: { ...question, picture: question.image_key ? picture : null, option_shown: shownOptionPictures(state) } };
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
