/** The office's fetches (`transport.api`), and what each answer means to the page. */

import { getJson, postJson } from "../web/http.js";

export const REFUSAL = {
  NOT_YOURS: "not-yours", WRONG_HOST: "wrong-host", EXPIRED: "expired", SIGNED_OUT: "signed-out", BROKEN: "broken",
};

const BASE = "/api/transport/";
const q = encodeURIComponent;

export const overviewUrl = () => BASE;
export const ridersUrl = (routeId) => `${BASE}riders/?route_id=${q(routeId)}`;
export const pupilsUrl = (classId) => `${BASE}pupils/?class_id=${q(classId)}`;
export const previewUrl = () => `${BASE}preview/`;
export const assignUrl = () => `${BASE}riders/`;
export const endUrl = (riderId) => `${BASE}riders/${q(riderId)}/end/`;
export const saveUrl = (what, id) => `${BASE}${what}/${id ? `${q(id)}/` : ""}`;
export const settingsUrl = () => `${BASE}settings/`;
export const listUrl = (busId, way, day) => `${BASE}lists/${q(busId)}/${q(way)}/?day=${q(day)}`;
export const printUrl = (busId, way, day) => `${BASE}lists/${q(busId)}/${q(way)}/print/?day=${q(day)}`;

/** `{ok, body}`, or `{ok: false}` with a `sentence` to show in place or a whole-page `refusal`. */
function answerFrom({ status, body }) {
  if (status === 200) return { ok: true, body };
  if ([403, 409, 422].includes(status) && body && typeof body.detail === "string") return { ok: false, status, sentence: body.detail };
  if (status === 422) return { ok: false, status, sentence: "Something on this form is missing or not in the right form. Check it and save again." };
  if (status === 404) return { ok: false, refusal: REFUSAL.NOT_YOURS };
  if (status === 401) return { ok: false, refusal: body && body.code === "session_expired" ? REFUSAL.EXPIRED : REFUSAL.SIGNED_OUT };
  return { ok: false, refusal: REFUSAL.BROKEN };
}

export async function read(url, { fetchImpl = fetch } = {}) {
  try {
    return answerFrom(await getJson(url, { fetchImpl }));
  } catch {
    return { ok: false, refusal: REFUSAL.BROKEN };
  }
}

export async function write(url, payload, { fetchImpl = fetch } = {}) {
  try {
    return answerFrom(await postJson(url, payload, { fetchImpl }));
  } catch {
    return { ok: false, sentence: "That did not go through. Check your connection and save again: it is recorded once." };
  }
}

/** One form's key, a version 4 UUID. `randomUUID()` needs HTTPS; `getRandomValues()` does not. */
export function newKey(source = globalThis.crypto) {
  if (typeof source.randomUUID === "function") return source.randomUUID();
  const b = source.getRandomValues(new Uint8Array(16));
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  return [...b].map((x, i) => ([4, 6, 8, 10].includes(i) ? "-" : "") + x.toString(16).padStart(2, "0")).join("");
}
