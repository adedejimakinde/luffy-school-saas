/**
 * The roll: who is enrolled, and which class each child is in.
 *
 * **Every write re-reads the roll**, like the setup screen and unlike the
 * marking sheet. Admitting a child adds a row; moving one changes a row and
 * can change what the class chooser should say next to it. Patching only what
 * was POSTed would leave the page telling a half-truth on a screen an office
 * works down a list on.
 *
 * The handle is typed, never generated — see `states.js`.
 */

import {
  REFUSAL,
  SAVE,
  admit,
  addPriorCa,
  fetchDetails,
  fetchNational,
  fetchPriorCa,
  fetchGuardians,
  fetchRoll,
  removePhoto,
  saveAdmissionNumber,
  saveDetails,
  saveNational,
  takeOffTheRoll,
  uploadPhoto,
  addContact,
  linkGuardian,
  removeGuardian,
  sendCode,
  setClass,
} from "./api.js";
import * as states from "./states.js";

/** The upload limit for a photo (`files.kinds`). */
const MAX_PHOTO_BYTES = 15 * 1024 * 1024;

/** The markup for one state. Pure, so every branch is testable. */
export function htmlFor(state, { portal = "" } = {}) {
  switch (state.step) {
    case "roll":
      return states.roll(state);
    case REFUSAL.NOT_THE_OFFICE:
      return states.notTheOffice(state);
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

/**
 * What a guardians-panel answer does to the screen.
 *
 * A success replaces the panel with the server's — **the whole panel**, since
 * a link or a removal can change what the rest of it says. A refusal that is a
 * page state (signed out, broken) takes the page; anything else is a note in
 * the panel, and a link form keeps what was typed.
 */
export function applyPanel(state, childId, result, typed = null) {
  if (result.ok) {
    return { ...state, panel: { childId, body: result.body, note: null, confirming: null } };
  }
  if (result.refusal) return { step: result.refusal, ...result.body };
  const kind = result.outcome === SAVE.NOT_ALLOWED ? "not-allowed" : "rejected";
  const panel = state.panel || { childId, body: {} };
  return {
    ...state,
    panel: { ...panel, note: { kind, detail: result.body.detail, typed } },
  };
}

/**
 * What a details-panel answer does to the screen. As `applyPanel()`: a success
 * is the server's whole panel; a refusal is a note on it that keeps what was
 * typed, saying which form (`details` or `photo`) it belongs to.
 */
export function applyDetails(state, childId, result, { form = null, typed = null } = {}) {
  if (result.ok) {
    // The national numbers and any previous school's CA are the panel's own
    // sections, read beside it: kept while the same child's panel is open.
    const same = state.details && state.details.childId === childId ? state.details : {};
    return {
      ...state,
      details: { childId, body: result.body, note: null, national: same.national || null, prior: same.prior || null },
    };
  }
  if (result.refusal) return { step: result.refusal, ...result.body };
  const kind = result.outcome === SAVE.NOT_ALLOWED ? "not-allowed" : "rejected";
  const details = state.details || { childId, body: {} };
  return { ...state, details: { ...details, note: { kind, form, detail: result.body.detail, typed } } };
}

/**
 * The panel's national sections, read after the details. A 403 is "not for
 * you" and the section is simply not drawn: a teacher or a vice principal
 * never sees that a NIN exists.
 */
export function withSection(state, childId, key, result) {
  if (!state.details || state.details.childId !== childId) return state;
  return { ...state, details: { ...state.details, [key]: result.ok ? result.body : null } };
}

/** Which child the address asks to open (`/roll/?child=12`), from the readiness check's links. */
export function childAsked(search) {
  const value = new URLSearchParams(search || "").get("child");
  return value && /^\d+$/.test(value) ? Number(value) : null;
}

/** Is the photo just uploaded for this child still with the media worker? */
export function photoPreparing(state, childId) {
  const details = state && state.details;
  return Boolean(details && details.childId === childId && details.body && details.body.photo_processing);
}

export function fromRoll(answer) {
  if (!answer.ok) return { step: answer.refusal, ...answer.body };
  return { step: "roll", ...answer.body, notes: {} };
}

/**
 * What one write did to the screen.
 *
 * A **handle already taken** and a **rejected request** are different notes,
 * because they are different sentences to an administrator: one is a name to
 * change and the other is the school's state disagreeing with what was asked.
 * The form stays open with what was typed either way — retyping a name and
 * address to fix one field is the failure the refusal exists to prevent.
 */
export function applyWrite(state, key, result) {
  const notes = { ...state.notes };
  if (result.ok) {
    delete notes[key];
    return { state: { ...state, notes }, reload: true };
  }
  if (result.refusal) return { state: { step: result.refusal, ...result.body }, reload: false };
  const kind =
    result.outcome === SAVE.HANDLE_TAKEN
      ? "handle-taken"
      : result.outcome === SAVE.REJECTED
        ? "rejected"
        : "not-allowed";
  notes[key] = { kind, detail: result.body.detail };
  return { state: { ...state, notes }, reload: false };
}

export async function mount(root, { fetchImpl = fetch, search = typeof location !== "undefined" ? location.search : "" } = {}) {
  const portal = root.dataset.portal || "";
  let state = { step: "loading" };

  const draw = () => {
    root.innerHTML = htmlFor(state, { portal });
  };
  const load = async (notes = {}) => {
    const panel = state.panel || null;
    const details = state.details || null;
    state = fromRoll(await fetchRoll({ fetchImpl }));
    if (state.step === "roll") state = { ...state, notes, panel, details };
    draw();
  };

  const openDetails = async (childId) => {
    state = applyDetails({ ...state, panel: null }, childId, await fetchDetails({ studentMembershipId: childId, fetchImpl }));
    if (state.step === "roll" && state.details && !state.details.note) {
      state = withSection(state, childId, "national", await fetchNational({ studentMembershipId: childId, fetchImpl }));
      state = withSection(state, childId, "prior", await fetchPriorCa({ studentMembershipId: childId, fetchImpl }));
    }
    draw();
  };

  await load();
  const asked = childAsked(search);
  if (asked !== null && state.step === "roll") await openDetails(asked);

  const after = async (key, result) => {
    const applied = applyWrite(state, key, result);
    state = applied.state;
    if (applied.reload) await load(state.notes);
    else draw();
  };

  root.addEventListener("click", async (event) => {
    const hit = event.target.closest("[data-action]");
    if (!hit) return;
    const action = hit.dataset.action;
    const panel = state.panel;

    if (action === "guardians") {
      const childId = Number(hit.dataset.child);
      state = applyPanel(
        { ...state, details: null },
        childId,
        await fetchGuardians({ studentMembershipId: childId, fetchImpl }),
      );
      draw();
      return;
    }
    if (action === "details") {
      await openDetails(Number(hit.dataset.child));
      return;
    }
    if (action === "close-details") {
      state = { ...state, details: null };
      draw();
      return;
    }
    if (action === "remove-photo" && state.details) {
      const childId = state.details.childId;
      state = applyDetails(state, childId, await removePhoto({ studentMembershipId: childId, fetchImpl }), {
        form: "photo",
      });
      draw();
      return;
    }
    if (action === "close-guardians") {
      state = { ...state, panel: null };
      draw();
      return;
    }
    if (action === "ask-remove" && panel) {
      state = { ...state, panel: { ...panel, confirming: Number(hit.dataset.link) } };
      draw();
      return;
    }
    if (action === "cancel-remove" && panel) {
      state = { ...state, panel: { ...panel, confirming: null } };
      draw();
      return;
    }
    if (action === "send-code" && panel) {
      state = applyPanel(
        state,
        panel.childId,
        await sendCode({
          studentMembershipId: panel.childId,
          linkId: Number(hit.dataset.link),
          channelType: hit.dataset.channel,
          fetchImpl,
        }),
      );
      draw();
      return;
    }
    if (action === "remove-guardian" && panel) {
      // Only the link the page asked about. A stray "remove" with no question
      // in front of it is not the second click of anything.
      if (String(panel.confirming) !== String(hit.dataset.link)) return;
      state = applyPanel(
        state,
        panel.childId,
        await removeGuardian({
          studentMembershipId: panel.childId,
          linkId: Number(hit.dataset.link),
          fetchImpl,
        }),
      );
      draw();
      return;
    }
  });

  root.addEventListener("submit", async (event) => {
    const form = event.target;
    const which = form && form.dataset ? form.dataset.form : undefined;
    if (which === "details" && state.details) {
      if (event.preventDefault) event.preventDefault();
      const values = {
        learner_id: form.learner_id.value,
        sex: form.sex.value,
        date_of_birth: form.date_of_birth.value || null,
        state_of_origin: form.state_of_origin ? form.state_of_origin.value : "",
        lga_of_origin: form.lga_of_origin ? form.lga_of_origin.value : "",
        name_as_on_birth_certificate: form.name_as_on_birth_certificate?.value,
      };
      const childId = state.details.childId;
      // The row's learner ID changes with this, so the roll is read again.
      state = applyDetails(state, childId, await saveDetails({ studentMembershipId: childId, values, fetchImpl }), {
        form: "details",
        typed: values,
      });
      if (state.step === "roll" && !state.details.note) await load(state.notes);
      else draw();
      return;
    }
    if (which === "national" && state.details) {
      if (event.preventDefault) event.preventDefault();
      const childId = state.details.childId;
      const values = { nlin: form.nlin.value };
      // A field that is not on the form is left as it is (`null` on the wire).
      if (form.nin) values.nin = form.nin.value;
      const result = await saveNational({ studentMembershipId: childId, values, fetchImpl });
      if (result.ok) {
        state = withSection(state, childId, "national", result);
        state = { ...state, details: { ...state.details, note: { kind: "saved", form: "national", detail: "Saved." } } };
      } else {
        // What was typed goes back into the form, never into the note: the note names no NIN.
        state = applyDetails(state, childId, result, { form: "national", typed: values });
      }
      draw();
      return;
    }
    if (which === "prior-ca" && state.details) {
      if (event.preventDefault) event.preventDefault();
      const childId = state.details.childId;
      const typed = {
        session: form.session.value.trim(),
        term_name: form.term_name.value,
        class_year: form.class_year ? form.class_year.value : "",
        subject_id: form.subject_id.value ? Number(form.subject_id.value) : null,
        ca_total: form.ca_total.value.trim(),
        ca_maximum: form.ca_maximum.value.trim(),
        previous_school_name: form.previous_school_name.value,
        previous_school_nsin: form.previous_school_nsin.value,
        teacher_name: form.teacher_name.value,
      };
      const result = await addPriorCa({ studentMembershipId: childId, values: typed, fetchImpl });
      if (result.ok) {
        state = withSection(state, childId, "prior", result);
        state = { ...state, details: { ...state.details, note: { kind: "saved", form: "prior-ca", detail: "Added." } } };
      } else {
        state = applyDetails(state, childId, result, { form: "prior-ca", typed });
      }
      draw();
      return;
    }
    if (which === "admission-number" && state.details) {
      if (event.preventDefault) event.preventDefault();
      const typed = { reference: form.reference.value };
      const childId = state.details.childId;
      const result = await saveAdmissionNumber({ studentMembershipId: childId, reference: typed.reference, fetchImpl });
      if (result.ok) {
        // The row's number changes with this, so the roll is read again.
        await load(state.notes);
        return;
      }
      state = applyDetails(state, childId, result, { form: "admission-number", typed });
      draw();
      return;
    }
    if (which === "leave" && state.details) {
      if (event.preventDefault) event.preventDefault();
      const typed = { reason: form.reason.value, left_on: form.left_on.value };
      const childId = state.details.childId;
      const result = await takeOffTheRoll({
        studentMembershipId: childId, reason: typed.reason, leftOn: typed.left_on || null, fetchImpl,
      });
      if (result.ok) {
        state = { ...state, details: null };
        await load({ ...state.notes, left: { detail: `${result.body.student} was taken off the roll.` } });
        return;
      }
      state = applyDetails(state, childId, result, { form: "leave", typed });
      draw();
      return;
    }
    if (which === "photo" && state.details) {
      if (event.preventDefault) event.preventDefault();
      const file = form.photo && form.photo.files ? form.photo.files[0] : null;
      if (!file) return;
      const childId = state.details.childId;
      // Over the limit: said here, so the bytes are not sent to be refused.
      if (file.size > MAX_PHOTO_BYTES) {
        const detail = "This photo is over 15 MB. Save it smaller and try again.";
        state = applyDetails(state, childId, { ok: false, body: { detail } }, { form: "photo" });
        draw();
        return;
      }
      state = applyDetails(state, childId, await uploadPhoto({ studentMembershipId: childId, file, fetchImpl }), {
        form: "photo",
      });
      draw();
      // The media worker draws the photo after the upload answers: ask again
      // every couple of seconds while the panel is open and it is still being
      // prepared, for at most a minute (`files.service`).
      for (let polls = 0; polls < 30 && photoPreparing(state, childId); polls += 1) {
        await new Promise((resolve) => setTimeout(resolve, 2000));
        if (!photoPreparing(state, childId)) break;
        state = applyDetails(state, childId, await fetchDetails({ studentMembershipId: childId, fetchImpl }));
        draw();
      }
      return;
    }
    if (form && form.new_contact && state.panel) {
      if (event.preventDefault) event.preventDefault();
      state = applyPanel(
        state,
        state.panel.childId,
        await addContact({
          studentMembershipId: state.panel.childId,
          linkId: Number(form.link_id.value),
          contact: form.new_contact.value,
          fetchImpl,
        }),
      );
      draw();
      return;
    }
    if (form && form.guardian_contact && state.panel) {
      if (event.preventDefault) event.preventDefault();
      const guardian = {
        full_name: form.guardian_name.value,
        contact: form.guardian_contact.value,
        relationship: form.relationship ? form.relationship.value : "guardian",
      };
      state = applyPanel(
        state,
        state.panel.childId,
        await linkGuardian({ studentMembershipId: state.panel.childId, guardian, fetchImpl }),
        guardian,
      );
      draw();
      return;
    }
    if (!form || !form.username) return;
    if (event.preventDefault) event.preventDefault();

    const child = {
      full_name: form.full_name.value,
      username: form.username.value,
      reference: form.reference ? form.reference.value : "",
    };
    // Absent rather than null when no class was chosen: the field is optional
    // and "not yet" is a real answer, not an empty one.
    const chosen = form.class_group_id ? form.class_group_id.value : "";
    if (chosen !== "") child.class_group_id = Number(chosen);

    await after("admit", await admit({ child, fetchImpl }));
  });

  root.addEventListener("change", async (event) => {
    const field = event.target;
    if (!field || !field.dataset || field.dataset.child === undefined) return;
    if (state.step !== "roll") return;
    const chosen = String(field.value).trim();
    // Choosing "Not in a class yet" is not a move. Taking a child *out* of a
    // class is `remove_placement()`, a different act with a different service,
    // and doing it silently from a dropdown would be a removal nobody asked
    // for.
    if (chosen === "") return;

    await after(
      "place",
      await setClass({
        studentMembershipId: Number(field.dataset.child),
        classGroupId: Number(chosen),
        fetchImpl,
      }),
    );
  });

  return state;
}

if (typeof document !== "undefined") {
  const root = document.getElementById("roll");
  if (root) {
    // An enhancement: if it cannot load, each select opens the system menu.
    import("../web/dates.js").then((dates) => dates.enhanceDates(root), () => {});
    import("../web/picker.js").then((picker) => picker.enhanceSelects(root), () => {});
    mount(root);
  }
}
