/**
 * The fetches the roll screen makes, and what each answer means.
 */

import { csrfToken, getJson, postJson, putJson } from "../web/http.js";

/** The states the whole page can be in, other than holding the roll. */
export const REFUSAL = {
  /** Signed in, and with no part in admitting or placing here. */
  NOT_THE_OFFICE: "not-the-office",
  /** The portal, or a host that is not a school's. */
  WRONG_HOST: "wrong-host",
  EXPIRED: "expired",
  SIGNED_OUT: "signed-out",
  BROKEN: "broken",
};

/** What one write can come back as, beyond having worked. */
export const SAVE = {
  /** That handle belongs to somebody already. Retypable. */
  HANDLE_TAKEN: "handle-taken",
  /** The request disagrees with the school's state. Retypable. */
  REJECTED: "rejected",
  /** A standing they do not have. No retry helps. */
  NOT_ALLOWED: "not-allowed",
};

const SESSION_EXPIRED = "session_expired";

export function rollUrl() {
  return "/api/enrolment/roll/";
}

export function classUrl(studentMembershipId) {
  return `${rollUrl()}${encodeURIComponent(studentMembershipId)}/class/`;
}

export function guardiansUrl(studentMembershipId) {
  return `${rollUrl()}${encodeURIComponent(studentMembershipId)}/guardians/`;
}

export function detailsUrl(studentMembershipId) {
  return `${rollUrl()}${encodeURIComponent(studentMembershipId)}/details/`;
}

export function photoUrl(studentMembershipId) {
  return `${rollUrl()}${encodeURIComponent(studentMembershipId)}/photo/`;
}

export function admissionNumberUrl(studentMembershipId) {
  return `${rollUrl()}${encodeURIComponent(studentMembershipId)}/admission-number/`;
}

export function leaveUrl(studentMembershipId) {
  return `${rollUrl()}${encodeURIComponent(studentMembershipId)}/leave/`;
}

export function removeUrl(studentMembershipId, linkId) {
  return `${guardiansUrl(studentMembershipId)}${encodeURIComponent(linkId)}/remove/`;
}

/**
 * Which page-level state an answer produces.
 *
 * **403 and 404 are different refusals.** A 403 is the authority check: signed
 * in at this school with no part in the roll — a teacher, a bursar. A 404 is
 * `_school_of()`: this host is not a school's, so there is no roll behind the
 * URL at all.
 */
export function refusalFor(status, body) {
  if (status === 403) return REFUSAL.NOT_THE_OFFICE;
  if (status === 404) return REFUSAL.WRONG_HOST;
  if (status === 401) {
    return body && body.code === SESSION_EXPIRED
      ? REFUSAL.EXPIRED
      : REFUSAL.SIGNED_OUT;
  }
  return REFUSAL.BROKEN;
}


/** Every child enrolled here, and where they sit this term. */
export async function fetchRoll({ fetchImpl = fetch } = {}) {
  let answer;
  try {
    answer = await getJson(rollUrl(), { fetchImpl });
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
  if (answer.status === 200 && answer.body) return { ok: true, body: answer.body };
  return {
    ok: false,
    refusal: refusalFor(answer.status, answer.body),
    body: answer.body || {},
  };
}

/**
 * Classify a write.
 *
 * **409 is kept apart from 422** because they are different sentences to a
 * person: a handle somebody else holds is a name to change, and a request that
 * disagrees with the school's state is something else entirely. Collapsing
 * them into "that did not work" would leave an administrator guessing which.
 */
function classify(answer, created) {
  if (answer.status === created || answer.status === 200) {
    return { ok: true, row: answer.body || {} };
  }
  if (answer.status === 409) return { ok: false, outcome: SAVE.HANDLE_TAKEN, body: answer.body || {} };
  if (answer.status === 422) return { ok: false, outcome: SAVE.REJECTED, body: answer.body || {} };
  if (answer.status === 403) return { ok: false, outcome: SAVE.NOT_ALLOWED, body: answer.body || {} };
  return {
    ok: false,
    refusal: refusalFor(answer.status, answer.body),
    body: answer.body || {},
  };
}

/** Create a child's login and enrol them. Optionally place them too. */
export async function admit({ child, fetchImpl = fetch }) {
  try {
    return classify(await postJson(rollUrl(), child, { fetchImpl }), 201);
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
}

/** Put a child in a class, or move them to another. The server decides which. */
export async function setClass({ studentMembershipId, classGroupId, fetchImpl = fetch }) {
  try {
    return classify(
      await putJson(classUrl(studentMembershipId), { class_group_id: classGroupId }, { fetchImpl }),
      200,
    );
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
}

/**
 * One child's guardians. **A 404 here is the child, not the host**: the roll
 * itself loaded on this host, so a missing child is a panel note rather than
 * the whole page turning into "wrong address".
 */
export async function fetchGuardians({ studentMembershipId, fetchImpl = fetch }) {
  try {
    return panelAnswer(await getJson(guardiansUrl(studentMembershipId), { fetchImpl }), 200);
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
}

/** Link a guardian by name and contact. Answers with the whole panel. */
export async function linkGuardian({ studentMembershipId, guardian, fetchImpl = fetch }) {
  try {
    return panelAnswer(
      await postJson(guardiansUrl(studentMembershipId), guardian, { fetchImpl }),
      201,
    );
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
}

/**
 * Send a guardian this school's code (`enrolment_api.send_code`). Which code is
 * the server's decision, from the channel's state; the page only says which of
 * a live guardian's channels. Answers with the whole panel.
 */
export async function sendCode({ studentMembershipId, linkId, channelType, fetchImpl = fetch }) {
  try {
    return panelAnswer(
      await postJson(
        `${guardiansUrl(studentMembershipId)}${encodeURIComponent(linkId)}/send-code/`,
        channelType ? { channel_type: channelType } : {},
        { fetchImpl },
      ),
      200,
    );
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
}

/** Give a live guardian their other channel, an email or a phone (#111). */
export async function addContact({ studentMembershipId, linkId, contact, fetchImpl = fetch }) {
  try {
    return panelAnswer(
      await postJson(
        `${guardiansUrl(studentMembershipId)}${encodeURIComponent(linkId)}/contacts/`,
        { contact },
        { fetchImpl },
      ),
      201,
    );
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
}

/** Remove one guardian from one child. Answers with the whole panel. */
export async function removeGuardian({ studentMembershipId, linkId, fetchImpl = fetch }) {
  try {
    return panelAnswer(
      await postJson(removeUrl(studentMembershipId, linkId), {}, { fetchImpl }),
      200,
    );
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
}

function panelAnswer(answer, expected) {
  if (answer.status === expected && answer.body) return { ok: true, body: answer.body };
  // A 429 is "too many codes just now": a sentence on the panel with a time in
  // it, not a page that has stopped working.
  // A 409 is another child's admission number (G-14): retypable, as a 422 is.
  if (answer.status === 422 || answer.status === 429 || answer.status === 409) {
    return { ok: false, outcome: SAVE.REJECTED, body: answer.body || {} };
  }
  if (answer.status === 403) return { ok: false, outcome: SAVE.NOT_ALLOWED, body: answer.body || {} };
  if (answer.status === 404) return { ok: false, outcome: SAVE.REJECTED, body: answer.body || {} };
  return {
    ok: false,
    refusal: refusalFor(answer.status, answer.body),
    body: answer.body || {},
  };
}

/**
 * One child's details: learner's ID, sex, date of birth, and whether a photo
 * is on file. A 404 is the child, as it is for the guardians panel.
 */
export async function fetchDetails({ studentMembershipId, fetchImpl = fetch }) {
  try {
    return panelAnswer(await getJson(detailsUrl(studentMembershipId), { fetchImpl }), 200);
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
}

/** Save the three typed details. Blank clears each. Answers with the whole panel. */
export async function saveDetails({ studentMembershipId, values, fetchImpl = fetch }) {
  try {
    return panelAnswer(await putJson(detailsUrl(studentMembershipId), values, { fetchImpl }), 200);
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
}

/** A child's admission number, changed or taken away (G-14). 409: another child's. */
export async function saveAdmissionNumber({ studentMembershipId, reference, fetchImpl = fetch }) {
  try {
    return panelAnswer(await putJson(admissionNumberUrl(studentMembershipId), { reference }, { fetchImpl }), 200);
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
}

/** The principal takes a child off the roll, with a reason and a day (G-16). */
export async function takeOffTheRoll({ studentMembershipId, reason, leftOn = null, fetchImpl = fetch }) {
  const body = { reason };
  if (leftOn) body.left_on = leftOn;
  try {
    return panelAnswer(await postJson(leaveUrl(studentMembershipId), body, { fetchImpl }), 200);
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
}

async function sendPhoto(fetchImpl, url, method, file, refresh) {
  const init = {
    method,
    headers: { Accept: "application/json", "X-CSRFToken": await csrfToken({ fetchImpl, refresh }) },
    credentials: "same-origin",
  };
  if (file) {
    init.body = new FormData();
    init.body.append("photo", file);
  }
  const response = await fetchImpl(url, init);
  let parsed = null;
  try {
    parsed = await response.json();
  } catch {
    parsed = null;
  }
  return { status: response.status, body: parsed };
}

/**
 * A passport photo, as the file itself, multipart like the crest. Retried once
 * on a stale CSRF token, as `postJson` does. Answers with the whole panel.
 */
export async function uploadPhoto({ studentMembershipId, file, fetchImpl = fetch }) {
  try {
    const url = photoUrl(studentMembershipId);
    let answer = await sendPhoto(fetchImpl, url, "POST", file, false);
    if (answer.status === 403 && answer.body && answer.body.code === "csrf_failed") {
      answer = await sendPhoto(fetchImpl, url, "POST", file, true);
    }
    return panelAnswer(answer, 200);
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
}

/** Take the photo off. Answers with the whole panel. */
export async function removePhoto({ studentMembershipId, fetchImpl = fetch }) {
  try {
    return panelAnswer(await sendPhoto(fetchImpl, photoUrl(studentMembershipId), "DELETE", null, false), 200);
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
}

export function nationalUrl(studentMembershipId) {
  return `${rollUrl()}${encodeURIComponent(studentMembershipId)}/national/`;
}

export function priorCaUrl(studentMembershipId) {
  return `/api/results/national-ca/students/${encodeURIComponent(studentMembershipId)}/prior-ca/`;
}

/**
 * A child's NLIN and NIN (`docs/national-ca.md`). Asked only by a reader the
 * server lets see them: anybody else gets a 403, and the panel shows nothing.
 */
export async function fetchNational({ studentMembershipId, fetchImpl = fetch }) {
  try {
    return panelAnswer(await getJson(nationalUrl(studentMembershipId), { fetchImpl }), 200);
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
}

/** Save the NIN and the NLIN. Blank clears each. The NIN goes in the body, never the URL. */
export async function saveNational({ studentMembershipId, values, fetchImpl = fetch }) {
  try {
    return panelAnswer(await putJson(nationalUrl(studentMembershipId), values, { fetchImpl }), 200);
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
}

/** CA a child brought from a previous school: read-only history, added to and never changed. */
export async function fetchPriorCa({ studentMembershipId, fetchImpl = fetch }) {
  try {
    return panelAnswer(await getJson(priorCaUrl(studentMembershipId), { fetchImpl }), 200);
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
}

export async function addPriorCa({ studentMembershipId, values, fetchImpl = fetch }) {
  try {
    return panelAnswer(await postJson(priorCaUrl(studentMembershipId), values, { fetchImpl }), 200);
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
}
