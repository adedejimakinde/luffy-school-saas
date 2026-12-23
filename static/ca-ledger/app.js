/**
 * The CA ledger page: choose, check, view, download, mark as submitted.
 *
 * Every write answers with the check read again, so what the page shows is what
 * the server holds and never what was clicked.
 */

import { REFUSAL, exportFile, fetchCheck, fetchDoor, fetchSheet, send } from "./api.js";
import * as states from "./states.js";

export function htmlFor(state, { portal = "" } = {}) {
  switch (state.step) {
    case "page":
      return states.page(state);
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

/** The first class on this sheet, or "" when the school has none. */
export function firstClass(door, exam) {
  const found = (door.classes || []).find((c) => c.exam === exam);
  return found ? String(found.class_group_id) : "";
}

/** The class to keep when the sheet changes: the one chosen if it is on it, else the first. */
export function classFor(door, exam, classGroupId) {
  const there = (door.classes || []).some((c) => c.exam === exam && String(c.class_group_id) === String(classGroupId));
  return there ? String(classGroupId) : firstClass(door, exam);
}

export async function mount(root, { fetchImpl = fetch, makeUrl = (blob) => URL.createObjectURL(blob) } = {}) {
  const portal = root.dataset.portal || "";
  let state = { step: "loading" };

  const draw = () => {
    root.innerHTML = htmlFor(state, { portal });
  };
  const page = (more) => {
    state = { ...state, step: "page", busy: false, ...more };
    draw();
  };
  /** Shows `answer`: a lost page, a sentence under `noteKey`, or `then(body)`'s changes. */
  const show = (answer, then, noteKey = "note") => {
    if (answer.refusal) {
      state = { step: answer.refusal, ...answer.body };
      draw();
    } else if (answer.ok) page(then(answer));
    else page({ [noteKey]: answer.note });
  };
  const closed = { note: null, asking: null, askNote: null, download: null };

  const runCheck = async () => {
    page({ busy: true, ...closed, sheet: null });
    show(await fetchCheck({ picked: state.picked, fetchImpl }), (a) => ({ check: a.body }));
  };

  const first = await fetchDoor({ fetchImpl });
  if (!first.ok) {
    state = { step: first.refusal || REFUSAL.BROKEN, ...first.body };
    draw();
    return state;
  }
  const door = first.body;
  const exam = firstClass(door, "waec") || !firstClass(door, "neco") ? "waec" : "neco";
  page({
    door,
    check: null,
    picked: { exam, session: door.current_session, classGroupId: firstClass(door, exam), jss3Terms: 0 },
  });

  const chosen = (form) => ({
    exam: form.exam.value,
    session: form.session.value,
    classGroupId: classFor(door, form.exam.value, form.class_group_id.value),
    jss3Terms: form.jss3_terms ? Number(form.jss3_terms.value) : 0,
  });

  // A different sheet has different classes: draw the choices again before Check.
  root.addEventListener("change", (event) => {
    if (event.target.name === "exam") page({ picked: chosen(event.target.form), check: null, sheet: null, ...closed });
  });

  root.addEventListener("click", async (event) => {
    const hit = event.target.closest("[data-action]");
    if (!hit || state.step !== "page" || state.busy) return;
    const { action, subject, format, ask } = hit.dataset;
    const { picked } = state;
    if (action === "ask") return page({ asking: ask, askNote: null });
    if (action === "cancel") return page({ asking: null, askNote: null });
    if (action === "close-sheet") return page({ sheet: null });
    if (action === "export") {
      page({ busy: true, ...closed });
      show(await exportFile({ picked, format, fetchImpl }), (a) => ({ download: { url: makeUrl(a.blob), name: a.name } }));
    } else if (action === "view") {
      page({ busy: true, ...closed });
      show(await fetchSheet({ picked, subjectId: subject, fetchImpl }), (a) => ({ sheet: a.body }));
      const box = root.querySelector && root.querySelector(".sheet-view");
      if (box && box.scrollIntoView) box.scrollIntoView();
    } else if (action === "submit") {
      page({ busy: true, ...closed });
      const answer = await send({ path: "submitted/", picked, values: { subject_id: Number(subject) }, fetchImpl });
      show(answer, (a) => ({ check: a.body }));
    }
  });

  root.addEventListener("submit", async (event) => {
    const form = event.target;
    const which = form && form.dataset ? form.dataset.form : undefined;
    if (!which || state.busy) return;
    if (event.preventDefault) event.preventDefault();
    const { picked } = state;
    if (which === "choose") {
      state = { ...state, picked: chosen(form) };
      await runCheck();
      return;
    }
    const reason = form.reason.value.trim();
    const done = (a) => ({ ...closed, check: a.body, sheet: null });
    if (which === "reopen") {
      const values = { subject_id: Number(form.dataset.id), reason };
      show(await send({ path: "reopen/", picked, values, fetchImpl }), done, "askNote");
    } else if (which === "session") {
      const [student, year] = form.dataset.id.split("-");
      const values = { student_membership_id: Number(student), year, use_session: form.use_session.value, reason };
      show(await send({ path: "session/", picked, values, fetchImpl }), done, "askNote");
    }
  });

  return state;
}

if (typeof document !== "undefined") {
  const root = document.getElementById("ca-ledger");
  if (root) {
    // An enhancement: if it cannot load, each select opens the system menu.
    import("../web/picker.js").then((picker) => picker.enhanceSelects(root), () => {});
    mount(root);
  }
}
