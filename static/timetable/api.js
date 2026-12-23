/**
 * The timetable pages' fetches, and what each answer means. A 404 is one answer: refused,
 * or no such thing. A 403, 409 or 422 on a write is a sentence for a person, and the 409
 * of a bell schedule carries the lessons it would drop.
 */

import { deleteJson, getJson, postJson, putJson } from "../web/http.js";

export const REFUSAL = {
  NOT_YOURS: "not-yours", WRONG_HOST: "wrong-host", EXPIRED: "expired", SIGNED_OUT: "signed-out", BROKEN: "broken",
};

export function url(path, query = {}) {
  const asked = Object.entries(query).filter(([, v]) => v !== null && v !== undefined && v !== "" && v !== false);
  const search = asked.map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&");
  return `/api/timetable/${path}${search ? `?${search}` : ""}`;
}

export function refusalFor(status, body) {
  if (status === 404) return REFUSAL.NOT_YOURS;
  if (status === 401) return body && body.code === "session_expired" ? REFUSAL.EXPIRED : REFUSAL.SIGNED_OUT;
  return REFUSAL.BROKEN;
}

/** `{ok, status, body, refusal}`. `refusal` is null when the body is a sentence to show. */
async function ask(request) {
  let answer;
  try {
    answer = await request();
  } catch (error) {
    return { ok: false, status: 0, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
  const { status } = answer;
  const body = answer.body || {};
  if (status >= 200 && status < 300) return { ok: true, status, body };
  const said = [403, 409, 422].includes(status) && typeof body.detail === "string";
  return { ok: false, status, refusal: said ? null : refusalFor(status, body), body };
}

const WRITES = { POST: postJson, PUT: putJson };

export const read = (path, query, { fetchImpl = fetch } = {}) => ask(() => getJson(url(path, query), { fetchImpl }));
export const send = (method, path, body, { fetchImpl = fetch } = {}) =>
  ask(() => WRITES[method](url(path), body, { fetchImpl }));
export const remove = (path, query, { fetchImpl = fetch } = {}) =>
  ask(() => deleteJson(url(path, query), { fetchImpl }));
