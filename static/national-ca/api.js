/**
 * The fetches the national CA upload page makes (`results/national_ca_api.py`).
 *
 * The file is made by a POST, because making it writes a line to the setup
 * log; it comes back as a Blob for the page to offer as a download.
 */

import { csrfToken, getJson, postJson, putJson } from "../web/http.js";

export const REFUSAL = {
  NOT_YOURS: "not-yours",
  WRONG_HOST: "wrong-host",
  EXPIRED: "expired",
  SIGNED_OUT: "signed-out",
  BROKEN: "broken",
};

const BASE = "/api/results/national-ca/";
export const DOOR_URL = BASE;
export const CHECK_URL = `${BASE}check/`;
export const EXPORT_URL = `${BASE}export/`;
export const UPLOADED_URL = `${BASE}uploaded/`;
export const REOPEN_URL = `${BASE}reopen/`;
/** The enrolment details check (`academics.enrolment_check`), for the office alone. */
const ENROLMENT_URL = "/api/academics/enrolment-details/";

const chosen = ({ termId, classGroupId }) => {
  const query = new URLSearchParams({ term_id: String(termId) });
  if (classGroupId) query.set("class_group_id", String(classGroupId));
  return query;
};

export const enrolmentExportUrl = (picked) => `${ENROLMENT_URL}export/?${chosen(picked)}`;

/**
 * Who still lacks an enrolment detail, or null: anybody the check is not for
 * (an EMIS officer who is not the office) is simply not shown it.
 */
export async function fetchEnrolment({ termId, classGroupId, fetchImpl = fetch }) {
  try {
    const { status, body } = await getJson(`${ENROLMENT_URL}?${chosen({ termId, classGroupId })}`, { fetchImpl });
    return status === 200 && body ? body : null;
  } catch {
    return null;
  }
}

/** The school's national numbers are the school's settings (`academics/api.py`). */
export const NUMBERS_URL = "/api/academics/national/";

export function refusalFor(status, body) {
  if (status === 403) return REFUSAL.NOT_YOURS;
  if (status === 404) return REFUSAL.WRONG_HOST;
  if (status === 401) return body && body.code === "session_expired" ? REFUSAL.EXPIRED : REFUSAL.SIGNED_OUT;
  return REFUSAL.BROKEN;
}

/** A 403 or 404 from a write is a sentence for the person, not a lost page. */
function answerFrom({ status, body }, { softRefusals = false } = {}) {
  if (status === 200 && body) return { ok: true, body };
  if (status === 422) return { ok: false, rejected: true, body: body || {} };
  if (softRefusals && (status === 403 || status === 404) && body && body.detail) {
    return { ok: false, rejected: true, body };
  }
  return { ok: false, refusal: refusalFor(status, body), body: body || {} };
}

function broken(error) {
  return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
}

export function checkUrl({ termId, classGroupId }) {
  const query = new URLSearchParams({ term_id: String(termId) });
  if (classGroupId) query.set("class_group_id", String(classGroupId));
  return `${CHECK_URL}?${query}`;
}

function which({ termId, classGroupId }) {
  return { term_id: Number(termId), class_group_id: classGroupId ? Number(classGroupId) : null };
}

export async function fetchDoor({ fetchImpl = fetch } = {}) {
  try {
    return answerFrom(await getJson(DOOR_URL, { fetchImpl }));
  } catch (error) {
    return broken(error);
  }
}

/** The readiness check and where each class is. Writes nothing. */
export async function fetchCheck({ termId, classGroupId, fetchImpl = fetch }) {
  try {
    return answerFrom(await getJson(checkUrl({ termId, classGroupId }), { fetchImpl }));
  } catch (error) {
    return broken(error);
  }
}

export async function markUploaded({ termId, classGroupId, fetchImpl = fetch }) {
  try {
    return answerFrom(await postJson(UPLOADED_URL, which({ termId, classGroupId }), { fetchImpl }), { softRefusals: true });
  } catch (error) {
    return broken(error);
  }
}

/** The NSIN, the centre numbers and the EMIS officer. Blank clears each. */
export async function saveNumbers({ values, fetchImpl = fetch }) {
  try {
    return answerFrom(await putJson(NUMBERS_URL, values, { fetchImpl }), { softRefusals: true });
  } catch (error) {
    return broken(error);
  }
}

export async function reopen({ termId, classGroupId, reason, fetchImpl = fetch }) {
  try {
    return answerFrom(
      await postJson(REOPEN_URL, { ...which({ termId, classGroupId }), reason }, { fetchImpl }),
      { softRefusals: true },
    );
  } catch (error) {
    return broken(error);
  }
}

async function json(response) {
  try {
    return await response.json();
  } catch {
    return null;
  }
}

function filenameOf(response, fallback) {
  const header = response.headers && response.headers.get ? response.headers.get("Content-Disposition") || "" : "";
  const found = /filename="([^"]+)"/.exec(header);
  return found ? found[1] : fallback;
}

/** The file, as a Blob and the name the server gave it. */
export async function exportFile({ termId, classGroupId, format, fetchImpl = fetch }) {
  const send = async (refresh) =>
    fetchImpl(EXPORT_URL, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": await csrfToken({ fetchImpl, refresh }),
      },
      credentials: "same-origin",
      body: JSON.stringify({ ...which({ termId, classGroupId }), format }),
    });
  try {
    let response = await send(false);
    if (response.status === 403) {
      const body = await json(response.clone());
      if (body && body.code === "csrf_failed") response = await send(true);
    }
    if (response.status === 200) {
      return { ok: true, blob: await response.blob(), name: filenameOf(response, `national-ca.${format}`) };
    }
    return answerFrom({ status: response.status, body: await json(response) }, { softRefusals: true });
  } catch (error) {
    return broken(error);
  }
}
