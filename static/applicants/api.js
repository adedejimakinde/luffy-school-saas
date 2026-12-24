/** The fetches the applicants page makes (docs/admissions.md). Papers, the letter and the CSV file are plain links. */

import { getJson, postJson } from "../web/http.js";

/** The states the whole page can be in, other than holding applicants. */
export const REFUSAL = {
  NOT_YOURS: "not-yours",
  /** No such applicant here, or not a school's host. */
  MISSING: "missing",
  EXPIRED: "expired",
  SIGNED_OUT: "signed-out",
  BROKEN: "broken",
};

const BASE = "/api/applicants/";

export function refusalFor(status, body) {
  if (status === 403) return REFUSAL.NOT_YOURS;
  if (status === 404) return REFUSAL.MISSING;
  if (status === 401) return body && body.code === "session_expired" ? REFUSAL.EXPIRED : REFUSAL.SIGNED_OUT;
  return REFUSAL.BROKEN;
}

/** The body; or a sentence the panel can say (409, 422, a 400 of a box left wrong); or a refusal for the page. */
async function send(act) {
  let answer;
  try {
    answer = await act();
  } catch {
    // Nothing came back: a phone with no signal. What was typed stays on the screen.
    return { ok: false, rejected: true, body: { detail: "That did not reach the school. Check your connection and try again." } };
  }
  const { status, body } = answer;
  if (status === 200 && body) return { ok: true, body };
  if (status === 409 || (status === 422 && body && typeof body.detail === "string")) return { ok: false, rejected: true, body: body || {} };
  if (status === 422) return { ok: false, rejected: true, body: { detail: "One of the boxes is not filled in properly. Check them and try again." } };
  return { ok: false, refusal: refusalFor(status, body), body: body || {} };
}

/** The list's address for a set of filters; `csv` gives the file of the same list. */
export function listUrl({ status = "", className = "", q = "", page = 1 } = {}, csv = false) {
  const query = new URLSearchParams();
  if (status) query.set("status", status);
  if (className) query.set("class_name", className);
  if (q) query.set("q", q);
  if (page > 1 && !csv) query.set("page", page);
  const text = query.toString();
  return `${BASE}${csv ? "csv/" : ""}${text ? `?${text}` : ""}`;
}

const one = (id, act = "") => `${BASE}${encodeURIComponent(id)}/${act}`;

export const fetchList = (filters, { fetchImpl = fetch } = {}) => send(() => getJson(listUrl(filters), { fetchImpl }));
export const fetchOne = (id, { fetchImpl = fetch } = {}) => send(() => getJson(one(id), { fetchImpl }));
export const fetchAccept = (id, { fetchImpl = fetch } = {}) => send(() => getJson(one(id, "accept/"), { fetchImpl }));
export const fetchSettings = ({ fetchImpl = fetch } = {}) => send(() => getJson(`${BASE}settings/`, { fetchImpl }));
export const saveSettings = (payload, { fetchImpl = fetch } = {}) => send(() => postJson(`${BASE}settings/`, payload, { fetchImpl }));
export const saveNotice = (text, { fetchImpl = fetch } = {}) => send(() => postJson(`${BASE}notice/`, { text }, { fetchImpl }));
/** `act` is one of test, score, offer, close, fee, accept. */
export const change = (id, act, payload, { fetchImpl = fetch } = {}) => send(() => postJson(one(id, `${act}/`), payload, { fetchImpl }));
