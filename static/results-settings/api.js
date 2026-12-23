/** The results settings' three calls: `results/settings_api.py`, `/api/results/settings/`. */

import { getJson, postJson, putJson } from "../web/http.js";

export const REFUSAL = {
  NOT_ALLOWED: "not-allowed",
  WRONG_HOST: "wrong-host",
  EXPIRED: "expired",
  SIGNED_OUT: "signed-out",
  BROKEN: "broken",
};

export const settingsUrl = () => "/api/results/settings/";
export const previewUrl = () => "/api/results/settings/preview/";

function refusalFor(status, body) {
  if (status === 403) return REFUSAL.NOT_ALLOWED;
  if (status === 404) return REFUSAL.WRONG_HOST;
  if (status === 401) return body && body.code === "session_expired" ? REFUSAL.EXPIRED : REFUSAL.SIGNED_OUT;
  return REFUSAL.BROKEN;
}

/** `{ ok, body }`, or a refusal the page draws; a 409 or 422 is a `note` shown on the form. */
async function ask(send) {
  let answer;
  try {
    answer = await send();
  } catch (error) {
    return { ok: false, note: "This did not reach the server. Check your connection and try again. Nothing was saved." };
  }
  const body = answer.body || {};
  if (answer.status === 200 && answer.body) return { ok: true, body };
  if (answer.status === 409 || answer.status === 422) {
    return { ok: false, note: typeof body.detail === "string" ? body.detail : "Something typed here could not be read. Check each grade." };
  }
  return { ok: false, refusal: refusalFor(answer.status, body), body };
}

export async function fetchSettings({ fetchImpl = fetch } = {}) {
  const answer = await ask(() => getJson(settingsUrl(), { fetchImpl }));
  return answer.ok || answer.refusal ? answer : { ok: false, refusal: REFUSAL.BROKEN, body: {} };
}

export const previewSettings = (payload, { fetchImpl = fetch } = {}) => ask(() => postJson(previewUrl(), payload, { fetchImpl }));
export const saveSettings = (payload, { fetchImpl = fetch } = {}) => ask(() => putJson(settingsUrl(), payload, { fetchImpl }));
