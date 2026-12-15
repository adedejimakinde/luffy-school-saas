/** The fetches the live view makes: `cbt/live_api.py` (`docs/cbt.md`, "Live invigilation"). */

import { getJson } from "../web/http.js";

export const REFUSAL = {
  NOT_YOURS: "not-yours",
  EXPIRED: "expired",
  SIGNED_OUT: "signed-out",
  BROKEN: "broken",
};

const BASE = "/api/cbt/";
const id = encodeURIComponent;

/** The body; a wait (429, with seconds); a refusal with the school's sentence; or broken. */
export function classify(answer) {
  const body = answer.body || {};
  if (answer.status === 200 && answer.body) return { ok: true, body };
  if (answer.status === 429) return { ok: false, wait: Math.max(1, Number(body.retry_after) || 15) };
  if (answer.status === 404 || answer.status === 403) return { ok: false, refusal: REFUSAL.NOT_YOURS, detail: body.detail || "" };
  if (answer.status === 401) return { ok: false, refusal: body.code === "session_expired" ? REFUSAL.EXPIRED : REFUSAL.SIGNED_OUT };
  return { ok: false, refusal: REFUSAL.BROKEN, detail: body.detail || "" };
}

async function ask(url, fetchImpl) {
  try {
    return classify(await getJson(url, { fetchImpl }));
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, offline: true, detail: String(error) };
  }
}

/** One test's live view, of all its classes or one. */
export const fetchLive = ({ testId, classId = null, fetchImpl = fetch }) =>
  ask(`${BASE}tests/${id(testId)}/live/${classId == null ? "" : `?class_id=${id(classId)}`}`, fetchImpl);

/** The tests this login is named invigilator of. */
export const fetchMine = ({ fetchImpl = fetch } = {}) => ask(`${BASE}live/`, fetchImpl);
