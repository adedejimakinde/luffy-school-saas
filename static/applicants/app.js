/**
 * The applicants page (docs/admissions.md): the list, one applicant (`#12`) and the
 * settings (`#settings`). The address names which, so Back and a refresh both work.
 * Every act answers with the applicant as they are now, and the page draws that.
 */

import { REFUSAL, change, fetchAccept, fetchList, fetchOne, fetchSettings, saveNotice, saveSettings } from "./api.js";
import * as states from "./states.js";

const NONE = { status: "", className: "", q: "", page: 1 };

/** The markup for one state. Pure, so every branch is testable. */
export function htmlFor(state, { portal = "" } = {}) {
  switch (state.step) {
    case "list":
      return states.list(state.body, state.filters);
    case "one":
      return states.one(state.body, state);
    case "settings":
      return states.settings(state.body, state);
    case REFUSAL.NOT_YOURS:
      return states.notYours(state);
    case REFUSAL.MISSING:
      return states.missing();
    case REFUSAL.EXPIRED:
      return states.signedOut({ portal, expired: true });
    case REFUSAL.SIGNED_OUT:
      return states.signedOut({ portal });
    default:
      return states.broken();
  }
}

/** What an act's form sends, from its fields by name. */
export function payloadFor(act, typed, accept = null) {
  const v = (name) => typed[name] ?? "";
  if (act === "test") return { on: v("on") || null, at: v("at") || null, venue: v("venue"), note: v("note") };
  if (act === "score") return { score: v("score"), out_of: v("out_of"), note: v("note") };
  if (act === "offer") return { offered_level: Number(v("offered_level")), resumes_on: v("resumes_on") || null, note: v("note") };
  if (act === "fee") return { received: true, method: v("method"), reference: v("reference"), amount: v("amount") };
  if (act.startsWith("close-")) return { to: act.slice(6), note: v("note") };
  const existing = typed.who && typed.who !== "new" ? Number(typed.who) : null;
  return {
    class_group_id: Number(v("class_group_id")),
    term_id: Number(v("term_id")),
    admission_number: v("admission_number"),
    existing_student_id: existing,
    // Only the children on the screen: one the page never showed is never waved through.
    different_from: typed.who === "new" ? accept.duplicates.map((d) => d.student_membership_id) : [],
    note: v("note"),
  };
}

const typedIn = (form) => Object.fromEntries(new FormData(form));

export async function mount(root, { fetchImpl = fetch, location = window.location } = {}) {
  const portal = root.dataset.portal || "";
  const options = { fetchImpl };
  let filters = { ...NONE };
  let state = {};
  let busy = false;

  const draw = (next, { focus = "" } = {}) => {
    state = next;
    root.innerHTML = htmlFor(state, { portal });
    const target = focus && root.querySelector(focus);
    if (target) {
      if (!target.matches("input, select, textarea, button, a")) target.tabIndex = -1;
      target.focus();
    }
  };
  const refuse = (answer) => draw({ step: answer.refusal || REFUSAL.BROKEN, ...answer.body });

  const showList = async (focus) => {
    const answer = await fetchList(filters, options);
    return answer.ok ? draw({ step: "list", body: answer.body, filters }, { focus }) : refuse(answer);
  };
  const showOne = async (id, more = {}, focus = "h1") => {
    const answer = await fetchOne(id, options);
    return answer.ok ? draw({ step: "one", body: answer.body, ...more }, { focus }) : refuse(answer);
  };
  const showSettings = async () => {
    const answer = await fetchSettings(options);
    return answer.ok ? draw({ step: "settings", body: answer.body }, { focus: "h1" }) : refuse(answer);
  };
  const route = (first) => {
    const at = (location.hash || "").slice(1);
    if (at === "settings") return showSettings();
    if (/^\d+$/.test(at)) return showOne(at);
    return showList(first ? "" : "h1");
  };

  /** Run `work` with every button held, so a second press does nothing. */
  const once = async (work) => {
    if (busy) return;
    busy = true;
    root.querySelectorAll("button").forEach((b) => { b.disabled = true; });
    try {
      await work();
    } finally {
      // Every act ends in a redraw, whose buttons are its own.
      busy = false;
    }
  };

  const open = async (act) => {
    draw({ step: "one", body: state.body, act }, { focus: ".act h2, .act" });
    if (act !== "accept") return;
    const { id } = state.body;
    const answer = await fetchAccept(id, options);
    if (state.act !== "accept" || state.body.id !== id) return;
    if (!answer.ok && !answer.rejected) return void refuse(answer);
    if (!answer.ok) return void draw({ step: "one", body: state.body, problem: answer.body.detail });
    draw({ ...state, accept: answer.body }, { focus: ".act h2" });
  };

  const send = async (act, typed) => {
    const { body, accept } = state;
    const again = (problem, seen = accept) =>
      draw({ step: "one", body, act, accept: seen, typed, problem }, { focus: ".problem" });
    if (act === "accept" && accept.duplicates.length && !typed.who) {
      return again("Say whether this child is already on your roll.");
    }
    const answer = await change(body.id, act.startsWith("close-") ? "close" : act, payloadFor(act, typed, accept), options);
    if (answer.refusal) return refuse(answer);
    if (!answer.ok) {
      // Somebody new to choose about: the choice made before was not about them.
      const found = act === "accept" && answer.body.duplicates && answer.body.duplicates.length;
      if (found) typed = { ...typed, who: "" };
      return draw(
        { step: "one", body, act, typed, problem: answer.body.detail, accept: found ? { ...accept, duplicates: answer.body.duplicates } : accept },
        { focus: ".problem" },
      );
    }
    if (act === "accept") return showOne(body.id, { result: answer.body }, ".done");
    return draw({ step: "one", body: answer.body }, { focus: ".pill" });
  };

  root.addEventListener("click", (event) => {
    const hit = event.target.closest("[data-action]");
    if (!hit) return;
    const { action } = hit.dataset;
    if (action === "status") {
      filters = { ...filters, status: hit.dataset.status, page: 1 };
      once(() => showList(`.chip[data-status="${hit.dataset.status}"]`));
    } else if (action === "page") {
      filters = { ...filters, page: Number(hit.dataset.page) };
      once(() => showList("h1"));
    } else if (action === "settings") {
      location.hash = "settings";
    } else if (action === "open") {
      once(() => open(hit.dataset.act));
    } else if (action === "cancel") {
      draw({ step: "one", body: state.body }, { focus: "h1" });
    } else if (action === "fee-off") {
      once(async () => {
        const answer = await change(state.body.id, "fee", { received: false }, options);
        if (answer.refusal) return refuse(answer);
        return draw({ step: "one", body: answer.ok ? answer.body : state.body, problem: answer.ok ? "" : answer.body.detail }, { focus: "h1" });
      });
    }
  });

  root.addEventListener("change", (event) => {
    if (event.target.id !== "class_name") return;
    filters = { ...filters, className: event.target.value, page: 1 };
    once(() => showList("#class_name"));
  });

  root.addEventListener("submit", (event) => {
    const form = event.target;
    event.preventDefault();
    const typed = typedIn(form);
    if (form.matches("[data-filters]")) {
      filters = { ...filters, q: typed.q.trim(), className: typed.class_name, page: 1 };
      once(() => showList("#q"));
    } else if (form.matches("[data-notice]")) {
      once(async () => {
        const answer = await saveNotice(typed.notice_text, options);
        if (answer.refusal) return refuse(answer);
        if (!answer.ok) return draw({ ...state, saved: "", noticeProblem: answer.body.detail, typed: { ...state.body, notice_text: typed.notice_text } }, { focus: ".problem" });
        return draw({ step: "settings", body: answer.body, saved: "Privacy notice saved." }, { focus: ".saved-line" });
      });
    } else if (form.matches("[data-settings]")) {
      const payload = {
        is_on: form.elements.is_on.checked,
        open_levels: [...form.querySelectorAll('[name="open_levels"]:checked')].map((box) => Number(box.value)),
        closes_on: typed.closes_on || null,
        form_fee: typed.form_fee,
        reference_letters: typed.reference_letters,
        offer_text: typed.offer_text,
      };
      const kept = root.querySelector("#notice_text").value;
      once(async () => {
        const answer = await saveSettings(payload, options);
        if (answer.refusal) return refuse(answer);
        if (!answer.ok) return draw({ ...state, saved: "", problem: answer.body.detail, typed: { ...payload, notice_text: kept } }, { focus: ".problem" });
        return draw({ step: "settings", body: answer.body, saved: "Settings saved." }, { focus: ".saved-line" });
      });
    } else if (form.dataset.act === "cancel") {
      draw({ step: "one", body: state.body }, { focus: "h1" });
    } else if (form.dataset.act) {
      once(() => send(form.dataset.act, typed));
    }
  });

  if (typeof window !== "undefined") window.addEventListener("hashchange", () => route(false));
  await route(true);
  return state;
}

if (typeof document !== "undefined") {
  const root = document.getElementById("applicants");
  if (root) {
    // An enhancement: if it cannot load, each select opens the system menu.
    import("../web/picker.js").then((picker) => picker.enhanceSelects(root), () => {});
    mount(root);
  }
}
