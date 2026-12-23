/**
 * The national CA upload page: choose, check, download, mark as uploaded.
 *
 * The check is asked for again after every write, so what the page shows is
 * always what the server holds: a class marked as uploaded, or reopened, is
 * redrawn from the answer rather than from what was clicked.
 */

import {
  REFUSAL,
  enrolmentExportUrl,
  exportFile,
  fetchCheck,
  fetchDoor,
  fetchEnrolment,
  markUploaded,
  reopen,
  saveNumbers,
} from "./api.js";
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

/** The term a visit starts on: this term, else the latest offered. */
export function firstTerm(terms = []) {
  const current = terms.find((t) => t.is_current);
  return current ? current.term_id : terms.length ? terms[0].term_id : null;
}

export async function mount(root, { fetchImpl = fetch, makeUrl = (blob) => URL.createObjectURL(blob) } = {}) {
  const portal = root.dataset.portal || "";
  let state = { step: "loading" };

  const draw = () => {
    root.innerHTML = htmlFor(state, { portal });
  };
  const refused = (answer) => ({ step: answer.refusal, ...answer.body });
  const page = (more) => {
    state = { ...state, step: "page", busy: false, ...more };
    draw();
  };

  const runCheck = async (more = {}) => {
    page({ busy: true, note: null });
    const answer = await fetchCheck({ ...state.picked, fetchImpl });
    if (answer.refusal) {
      state = refused(answer);
      draw();
      return;
    }
    if (!answer.ok) return page({ check: null, enrolment: null, note: answer.body.detail });
    const enrolment = await fetchEnrolment({ ...state.picked, fetchImpl });
    page({
      check: answer.body,
      enrolment: enrolment && { ...enrolment, exportUrl: enrolmentExportUrl(state.picked) },
      ...more,
    });
  };

  const first = await fetchDoor({ fetchImpl });
  if (!first.ok) {
    state = refused(first);
    draw();
    return state;
  }
  const door = first.body;
  state = { step: "page", door, picked: { termId: firstTerm(door.terms), classGroupId: "" }, check: null };
  if (state.picked.termId) await runCheck();
  else draw();

  root.addEventListener("click", async (event) => {
    const hit = event.target.closest("[data-action]");
    if (!hit || state.step !== "page") return;
    const action = hit.dataset.action;
    const classGroupId = hit.dataset.class;

    if (action === "export") {
      page({ busy: true, note: null, download: null, numbersSaved: false });
      const answer = await exportFile({ ...state.picked, format: hit.dataset.format, fetchImpl });
      if (answer.refusal) {
        state = refused(answer);
        draw();
        return;
      }
      if (!answer.ok) return page({ note: answer.body.detail });
      page({ download: { url: makeUrl(answer.blob), name: answer.name } });
      return;
    }
    if (action === "mark") {
      page({ busy: true, note: null });
      const answer = await markUploaded({ termId: state.picked.termId, classGroupId, fetchImpl });
      if (answer.refusal) {
        state = refused(answer);
        draw();
        return;
      }
      if (!answer.ok) return page({ note: answer.body.detail });
      // The answer covers the one class; read the whole choice again.
      await runCheck();
      return;
    }
    if (action === "open-reopen") return page({ reopening: classGroupId, reopenNote: null });
    if (action === "cancel-reopen") return page({ reopening: null, reopenNote: null });
  });

  root.addEventListener("submit", async (event) => {
    const form = event.target;
    const which = form && form.dataset ? form.dataset.form : undefined;
    if (!which) return;
    if (event.preventDefault) event.preventDefault();

    if (which === "choose") {
      state = {
        ...state,
        picked: { termId: form.term_id.value, classGroupId: form.class_group_id.value },
        download: null,
        reopening: null,
        numbersSaved: false,
      };
      await runCheck();
      return;
    }
    if (which === "national") {
      const values = {
        nsin: form.nsin.value,
        waec_centre_number: form.waec_centre_number.value,
        neco_centre_number: form.neco_centre_number.value,
        emis_officer: form.emis_officer.value ? Number(form.emis_officer.value) : null,
      };
      page({ busy: true, numbersNote: null, numbersSaved: false });
      const answer = await saveNumbers({ values, fetchImpl });
      if (answer.refusal) {
        state = refused(answer);
        draw();
        return;
      }
      if (!answer.ok) return page({ numbersNote: answer.body.detail });
      // The NSIN is part of the check: ask for it again with the new numbers.
      state = { ...state, door: { ...state.door, numbers: answer.body } };
      if (state.picked.termId) await runCheck({ numbersSaved: true });
      else page({ numbersSaved: true });
      return;
    }
    if (which === "reopen") {
      const reason = String(form.reason ? form.reason.value : "").trim();
      const answer = await reopen({ termId: state.picked.termId, classGroupId: form.dataset.class, reason, fetchImpl });
      if (answer.refusal) {
        state = refused(answer);
        draw();
        return;
      }
      if (!answer.ok) return page({ reopenNote: answer.body.detail });
      await runCheck({ reopening: null, reopenNote: null });
    }
  });

  return state;
}

if (typeof document !== "undefined") {
  const root = document.getElementById("national-ca");
  if (root) {
    // An enhancement: if it cannot load, each select opens the system menu.
    import("../web/picker.js").then((picker) => picker.enhanceSelects(root), () => {});
    mount(root);
  }
}
