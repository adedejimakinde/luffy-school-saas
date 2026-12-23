/**
 * Results settings: the grade bands, and what position follows a tie (`docs/grades.md`).
 *
 * Two steps, always: **Preview changes** asks the server what the settings typed would do,
 * and only the preview has a button that saves. What was typed is kept while the preview is
 * up, and after a refusal, so a mistake costs one correction and not the whole form.
 */

import { REFUSAL, fetchSettings, previewSettings, saveSettings } from "./api.js";
import * as states from "./states.js";

export function htmlFor(state, { portal = "" } = {}) {
  switch (state.step) {
    case "settings":
      return states.settings(state);
    case "preview":
      return states.preview(state);
    case REFUSAL.NOT_ALLOWED:
      return states.notAllowed(state.body);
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

const draftOf = (body) => ({
  bands: body.bands.map(({ minimum, letter, remark }) => ({ minimum, letter, remark })),
  tie_rule: body.tie_rule,
});

/** What the form says now, for as many bands as were drawn. */
export function draftFrom(form, draft) {
  const typed = (name, was) => (form[name] ? form[name].value : was);
  return {
    bands: draft.bands.map((band, i) => ({
      minimum: typed(`minimum_${i}`, band.minimum),
      letter: typed(`letter_${i}`, band.letter),
      remark: typed(`remark_${i}`, band.remark),
    })),
    tie_rule: typed("tie_rule", draft.tie_rule),
  };
}

export async function mount(root, { fetchImpl = fetch } = {}) {
  const portal = root.dataset.portal || "";
  let state = {};
  let busy = false;

  /** `focus` is a selector: the new screen's heading, so a keyboard or a screen reader follows. */
  const draw = (focus) => {
    root.innerHTML = htmlFor(state, { portal });
    const at = focus && root.querySelector(focus);
    if (at && at.focus) at.focus();
  };
  const opened = (body, more = {}) => ({ step: "settings", ...body, draft: draftOf(body), note: null, ...more });
  const keep = () => {
    const form = root.querySelector('[data-form="settings"]');
    if (form) state.draft = draftFrom(form, state.draft);
  };
  const payload = () => ({ ...state.draft, version: state.version });
  /** One request at a time: a second press while the first is on its way does nothing. */
  const once = async (work) => {
    if (busy) return;
    busy = true;
    try {
      await work();
    } finally {
      busy = false;
    }
  };

  const first = await fetchSettings({ fetchImpl });
  state = first.ok ? opened(first.body) : { step: first.refusal, body: first.body };
  draw();

  root.addEventListener("submit", async (event) => {
    if (state.step !== "settings") return;
    event.preventDefault();
    await once(async () => {
      state.draft = draftFrom(event.target, state.draft);
      const answer = await previewSettings(payload(), { fetchImpl });
      if (answer.ok) state = { ...state, step: "preview", preview: answer.body, note: null, saved: false };
      else if (answer.refusal) state = { step: answer.refusal, body: answer.body };
      else state = { ...state, note: answer.note, saved: false };
      draw(answer.ok ? "[data-focus]" : null);
    });
  });

  root.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-action]");
    if (!button) return;
    const { action } = button.dataset;
    if (action === "add") {
      keep();
      state.draft.bands.push({ minimum: "", letter: "", remark: "" });
      draw(`#letter-${state.draft.bands.length - 1}`);
    } else if (action === "remove") {
      keep();
      state.draft.bands.splice(Number(button.dataset.band), 1);
      draw('[data-action="add"]');
    } else if (action === "edit") {
      state = { ...state, step: "settings", note: null };
      draw("[data-focus]");
    } else if (action === "save") {
      await once(async () => {
        const answer = await saveSettings(payload(), { fetchImpl });
        if (answer.ok) state = opened(answer.body, { saved: true });
        else if (answer.refusal) state = { step: answer.refusal, body: answer.body };
        else state = { ...state, note: answer.note };
        draw(answer.ok ? "[data-focus]" : null);
      });
    }
  });

  return state;
}

if (typeof document !== "undefined") {
  const root = document.getElementById("results-settings");
  if (root) mount(root);
}
