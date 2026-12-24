/** The fetches the file share makes (`fileshare/api.py`), and what each answer means. */

import { csrfToken, deleteJson, getJson, postJson } from "../web/http.js";

export const REFUSAL = {
  /** The portal, or somebody with no part in this school's files: one answer for both. */
  NOT_HERE: "not-here",
  EXPIRED: "expired",
  SIGNED_OUT: "signed-out",
  BROKEN: "broken",
};

const BASE = "/api/shared/";
/** What the server refuses past, too (`files/kinds.py`). Asked here first, so nothing is sent. */
export const MAX_BYTES = 20 * 1024 * 1024;

export function refusalFor(status, body) {
  if (status === 404) return REFUSAL.NOT_HERE;
  if (status === 401) return body && body.code === "session_expired" ? REFUSAL.EXPIRED : REFUSAL.SIGNED_OUT;
  return REFUSAL.BROKEN;
}

/** The body, or a sentence to show where the person was (`rejected`), or a refusal for the page. */
export function classify({ status, body }) {
  if (status >= 200 && status < 300) return { ok: true, body: body || {} };
  if ([403, 409, 413, 422].includes(status) && body && typeof body.detail === "string") {
    return { ok: false, rejected: body.detail };
  }
  return { ok: false, refusal: refusalFor(status, body) };
}

export async function ask(act) {
  try {
    return classify(await act());
  } catch {
    return { ok: false, refusal: REFUSAL.BROKEN };
  }
}

export const fetchOverview = ({ fetchImpl = fetch } = {}) => ask(() => getJson(BASE, { fetchImpl }));
export const fetchReceived = ({ offset = 0, fetchImpl = fetch } = {}) =>
  ask(() => getJson(`${BASE}received/?offset=${offset}`, { fetchImpl }));
export const fetchSent = ({ offset = 0, fetchImpl = fetch } = {}) =>
  ask(() => getJson(`${BASE}sent/?offset=${offset}`, { fetchImpl }));
export const fetchShare = ({ id, fetchImpl = fetch }) => ask(() => getJson(`${BASE}sent/${id}/`, { fetchImpl }));
export const sendShare = ({ payload, fetchImpl = fetch }) => ask(() => postJson(BASE, payload, { fetchImpl }));
export const remind = ({ id, fetchImpl = fetch }) => ask(() => postJson(`${BASE}sent/${id}/remind/`, {}, { fetchImpl }));
export const withdraw = ({ id, fetchImpl = fetch }) =>
  ask(() => postJson(`${BASE}sent/${id}/withdraw/`, {}, { fetchImpl }));
/** `base` is another feature's address with the same three routes under it (`assignments/files.js`). */
export const fetchUpload = ({ key, base = BASE, fetchImpl = fetch }) =>
  ask(() => getJson(`${base}uploads/${key}/`, { fetchImpl }));
export const dropUpload = ({ key, base = BASE, fetchImpl = fetch }) =>
  ask(() => deleteJson(`${base}uploads/${key}/`, { fetchImpl }));

/** One file, as the whole body of the request, so the server knows its size before it reads any. */
export function uploadFile({ blob, base = BASE, fetchImpl = fetch }) {
  const put = async (refresh) => {
    const response = await fetchImpl(`${base}uploads/`, {
      method: "PUT",
      headers: {
        "Content-Type": "application/octet-stream",
        Accept: "application/json",
        "X-CSRFToken": await csrfToken({ fetchImpl, refresh }),
      },
      credentials: "same-origin",
      body: blob,
    });
    return { status: response.status, body: await response.json().catch(() => null) };
  };
  return ask(async () => {
    const answer = await put(false);
    return answer.status === 403 && answer.body && answer.body.code === "csrf_failed" ? put(true) : answer;
  });
}
