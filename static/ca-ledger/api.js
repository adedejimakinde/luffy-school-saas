/**
 * The fetches the CA ledger page makes (`results/ca_ledger_api.py`).
 *
 * The file is made by a POST, because making it writes a line to the setup log;
 * it comes back as a Blob for the page to offer as a download.
 */

import { csrfToken, getJson, postJson } from "../web/http.js";

export const REFUSAL = {
  NOT_YOURS: "not-yours",
  WRONG_HOST: "wrong-host",
  EXPIRED: "expired",
  SIGNED_OUT: "signed-out",
  BROKEN: "broken",
};

export const BASE = "/api/results/ca-ledger/";

function refusalFor(status, body) {
  if (status === 403) return REFUSAL.NOT_YOURS;
  if (status === 404) return REFUSAL.WRONG_HOST;
  if (status === 401) return body && body.code === "session_expired" ? REFUSAL.EXPIRED : REFUSAL.SIGNED_OUT;
  return REFUSAL.BROKEN;
}

/** A 422, or a 403 from a write, is a sentence for the person and not a lost page. */
export function answerFrom({ status, body }, { write = false } = {}) {
  if (status === 200 && body) return { ok: true, body };
  if ((status === 422 || (write && status === 403)) && body && body.detail) return { ok: false, note: body.detail };
  return { ok: false, refusal: refusalFor(status, body), body: body || {} };
}

async function safely(work) {
  try {
    return await work();
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
}

function payload({ exam, session, classGroupId, jss3Terms }) {
  return {
    exam,
    session,
    class_group_id: Number(classGroupId),
    jss3_terms: exam === "neco" ? Number(jss3Terms || 0) : 0,
  };
}

export function urlFor(path, picked, more = {}) {
  return `${BASE}${path}?${new URLSearchParams({ ...payload(picked), ...more })}`;
}

export function fetchDoor({ fetchImpl = fetch } = {}) {
  return safely(async () => answerFrom(await getJson(BASE, { fetchImpl })));
}

export function fetchCheck({ picked, fetchImpl = fetch }) {
  return safely(async () => answerFrom(await getJson(urlFor("check/", picked), { fetchImpl })));
}

export function fetchSheet({ picked, subjectId, fetchImpl = fetch }) {
  return safely(async () => answerFrom(await getJson(urlFor("sheet/", picked, { subject_id: subjectId }), { fetchImpl })));
}

/** `path` is "submitted/", "reopen/" or "session/"; each answers with the check, read again. */
export function send({ path, picked, values, fetchImpl = fetch }) {
  return safely(async () =>
    answerFrom(await postJson(`${BASE}${path}`, { ...payload(picked), ...values }, { fetchImpl }), { write: true }),
  );
}

async function json(response) {
  try {
    return await response.json();
  } catch {
    return null;
  }
}

/** The file, as a Blob and the name the server gave it. */
export function exportFile({ picked, format, subjectId = null, fetchImpl = fetch }) {
  const post = async (refresh) =>
    fetchImpl(`${BASE}export/`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": await csrfToken({ fetchImpl, refresh }) },
      credentials: "same-origin",
      body: JSON.stringify({ ...payload(picked), format, subject_id: subjectId }),
    });
  return safely(async () => {
    let response = await post(false);
    if (response.status === 403) {
      const body = await json(response.clone());
      if (body && body.code === "csrf_failed") response = await post(true);
    }
    if (response.status !== 200) return answerFrom({ status: response.status, body: await json(response) }, { write: true });
    const found = /filename="([^"]+)"/.exec(response.headers.get("Content-Disposition") || "");
    return { ok: true, blob: await response.blob(), name: found ? found[1] : `ca-ledger.${format}` };
  });
}
