/** The money pages' fetches: reads, writes, a receipt upload and the files (docs/money-reports.md). */

import { csrfToken, getJson, postJson } from "../web/http.js";

export const REFUSAL = {
  NOT_YOURS: "not-yours",
  WRONG_HOST: "wrong-host",
  EXPIRED: "expired",
  SIGNED_OUT: "signed-out",
  BROKEN: "broken",
};

const BASE = "/api/money/";
const q = encodeURIComponent;

/** `?a=1&b=2` for what is set; "" for nothing. */
export function query(asked = {}) {
  const parts = Object.entries(asked)
    .filter(([, value]) => value !== null && value !== undefined && value !== "" && value !== false)
    .map(([name, value]) => `${q(name)}=${q(value)}`);
  return parts.length ? `?${parts.join("&")}` : "";
}

export const overviewUrl = () => `${BASE}overview/`;
export const debtorsUrl = (asked) => `${BASE}debtors/${query(asked)}`;
export const debtorFileUrl = (format) => `${BASE}debtors/${q(format)}/`;
export const incomeUrl = (asked) => `${BASE}income/${query(asked)}`;
export const expensesUrl = (asked) => `${BASE}expenses/${query(asked)}`;
export const fileUrl = (kind) => `${BASE}files/${q(kind)}/`;
export const reverseUrl = (id) => `${BASE}expenses/${q(id)}/reverse/`;
export const approveUrl = (id) => `${BASE}expenses/${q(id)}/approve/`;
export const receiptUrl = (id) => `${BASE}expenses/${q(id)}/receipt/`;
export const categoryUrl = (id) => (id ? `${BASE}categories/${q(id)}/` : `${BASE}categories/`);
export const settingsUrl = () => `${BASE}settings/`;

export function refusalFor(status, body) {
  if (status === 404) return REFUSAL.NOT_YOURS;
  if (status === 401) return body && body.code === "session_expired" ? REFUSAL.EXPIRED : REFUSAL.SIGNED_OUT;
  return REFUSAL.BROKEN;
}

/** `{ok, body}`, or `{ok: false}` with a `sentence` to show in place or a whole-page `refusal`. */
function answerFrom(status, body) {
  if (status === 200 || status === 201) return { ok: true, status, body: body || {} };
  if ([403, 409, 413, 422].includes(status) && body && typeof body.detail === "string") {
    return { ok: false, sentence: body.detail };
  }
  return { ok: false, refusal: refusalFor(status, body) };
}

export async function read(url, fetchImpl = fetch) {
  try {
    const answer = await getJson(url, { fetchImpl });
    return answerFrom(answer.status, answer.body);
  } catch {
    return { ok: false, refusal: REFUSAL.BROKEN };
  }
}

export async function write(url, payload = {}, fetchImpl = fetch) {
  try {
    const answer = await postJson(url, payload, { fetchImpl });
    return answerFrom(answer.status, answer.body);
  } catch {
    return { ok: false, sentence: "That did not go through. Check your connection and try again." };
  }
}

async function json(response) {
  try {
    return await response.json();
  } catch {
    return null;
  }
}

/** One POST with the token, asked again once if the token was stale. */
async function post(url, init, fetchImpl) {
  const send = async (refresh) =>
    fetchImpl(url, {
      method: "POST",
      credentials: "same-origin",
      ...init,
      headers: { Accept: "application/json", ...init.headers, "X-CSRFToken": await csrfToken({ fetchImpl, refresh }) },
    });
  const response = await send(false);
  if (response.status !== 403) return { response, body: null };
  const body = await json(response);
  return body && body.code === "csrf_failed" ? { response: await send(true), body: null } : { response, body };
}

/** A form as it stands, its file and all. */
export async function sendForm(url, form, sentence, fetchImpl = fetch) {
  try {
    const { response, body } = await post(url, { body: form }, fetchImpl);
    return answerFrom(response.status, body || (await json(response)));
  } catch {
    return { ok: false, sentence };
  }
}

/** The expense form. The same form twice records once. */
export const sendExpense = (form, fetchImpl = fetch) =>
  sendForm(expensesUrl(), form, "That did not go through. Check your connection and press Save again: it will be recorded once.", fetchImpl);

/** A CSV or PDF, as a Blob and the name the server gave it. */
export async function fetchFile(url, asked, fetchImpl = fetch) {
  const set = Object.fromEntries(Object.entries(asked || {}).filter(([, value]) => value !== null && value !== undefined));
  try {
    const { response, body } = await post(
      url, { headers: { "Content-Type": "application/json" }, body: JSON.stringify(set) }, fetchImpl,
    );
    if (response.status !== 200) return answerFrom(response.status, body || (await json(response)));
    const named = /filename="([^"]+)"/.exec(response.headers.get("Content-Disposition") || "");
    return { ok: true, blob: await response.blob(), name: named ? named[1] : "money-report" };
  } catch {
    return { ok: false, sentence: "The file could not be made. Check your connection and try again." };
  }
}
