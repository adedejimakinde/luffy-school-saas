/** The attendant's fetches, and what each answer means to the page and to its outbox. */

import { getJson, postJson } from "../web/http.js";
import { HELD, STOPPED, bodyOf } from "./outbox.js";

export const REFUSAL = {
  NOT_YOURS: "not-yours", WRONG_HOST: "wrong-host", EXPIRED: "expired", SIGNED_OUT: "signed-out", BROKEN: "broken",
};

const BASE = "/api/transport/";
export const busesUrl = () => `${BASE}bus/`;
export const busUrl = (id) => `${BASE}bus/${encodeURIComponent(id)}/`;
export const boardingUrl = (id) => `${busUrl(id)}boarding/`;
export const printUrl = (id, direction, day) =>
  `${BASE}lists/${encodeURIComponent(id)}/${encodeURIComponent(direction)}/print/?day=${encodeURIComponent(day)}`;

function refusalFor(status, body) {
  if (status === 404) return REFUSAL.NOT_YOURS;
  if (status === 401) return body && body.code === "session_expired" ? REFUSAL.EXPIRED : REFUSAL.SIGNED_OUT;
  return REFUSAL.BROKEN;
}

/** `{ok, body}`, or a refusal as `web/snapshots.js` reads one: `offline` is no answer at all. */
export async function read(url, { fetchImpl = fetch } = {}) {
  let answer;
  try {
    answer = await getJson(url, { fetchImpl });
  } catch {
    return { ok: false, refusal: REFUSAL.BROKEN, offline: true };
  }
  if (answer.status === 200 && answer.body) return { ok: true, body: answer.body };
  const refusal = refusalFor(answer.status, answer.body);
  return { ok: false, refusal, offline: answer.status >= 500, signedOut: refusal === REFUSAL.SIGNED_OUT };
}

const NOT_NOW = new Set([408, 425, 429]);

/** Send one run's ticks, and say what the answer means to the outbox. */
export async function send(entry, { fetchImpl = fetch } = {}) {
  let answer;
  try {
    answer = await postJson(boardingUrl(entry.busId), bodyOf(entry), { fetchImpl });
  } catch {
    return { stop: STOPPED.OFFLINE };
  }
  const { status, body } = answer;
  const detail = typeof body.detail === "string" ? body.detail : "";
  if (status === 200) return { landed: true, missing: body.not_on_the_list || [] };
  if (status === 401) return { stop: STOPPED.SESSION };
  if (NOT_NOW.has(status)) return { stop: STOPPED.OFFLINE };
  if (status >= 500) return { stop: STOPPED.OFFLINE, toTheBack: true };
  if (status === 403) return { held: HELD.FORBIDDEN, detail };
  if (status === 404) return { held: HELD.REFUSED, detail: "This bus is not yours to tick any more." };
  return { held: status === 422 ? HELD.INVALID : HELD.REFUSED, detail };
}

/** Who is signed in on this host, asked before anything is sent (`docs/offline.md` D7). */
export async function whoIsSignedIn({ fetchImpl = fetch } = {}) {
  const answer = await read(busesUrl(), { fetchImpl });
  if (answer.ok) return { userId: answer.body.user_id };
  if (answer.refusal === REFUSAL.EXPIRED || answer.refusal === REFUSAL.SIGNED_OUT) return { stop: STOPPED.SESSION };
  return { stop: answer.refusal === REFUSAL.NOT_YOURS ? STOPPED.NOT_A_MARKER : STOPPED.OFFLINE };
}
