/** The fetches the Choose the questions page makes: `cbt/bank_api.py`, `tests/{id}/choice/`. (docs/module-notes.md) */

import { getJson, postJson } from "../web/http.js";

export const REFUSAL = {
  NOT_YOURS: "not-yours",
  WRONG_HOST: "wrong-host",
  EXPIRED: "expired",
  SIGNED_OUT: "signed-out",
  BROKEN: "broken",
};

const BASE = "/api/cbt/tests/";

export function refusalFor(status, body) {
  if (status === 403) return REFUSAL.NOT_YOURS;
  // `cbt.gate`: signed in here with no CBT role. Any other 404 is the portal's host.
  if (status === 404) return body && body.code === "not_cbt_staff" ? REFUSAL.NOT_YOURS : REFUSAL.WRONG_HOST;
  if (status === 401) return body && body.code === "session_expired" ? REFUSAL.EXPIRED : REFUSAL.SIGNED_OUT;
  return REFUSAL.BROKEN;
}

/** The body, a sentence to say (403 or 404 on a write, 409, 422), or a refusal. */
export function classify(answer, { write = false } = {}) {
  if (answer.status === 200 && answer.body) return { ok: true, body: answer.body };
  const sayable = answer.status === 409 || answer.status === 422 || (write && (answer.status === 403 || answer.status === 404));
  if (sayable) return { ok: false, rejected: true, detail: (answer.body || {}).detail || "" };
  return { ok: false, refusal: refusalFor(answer.status, answer.body), body: answer.body || {} };
}

async function send(act, options) {
  try {
    return classify(await act(), options);
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
}

const id = encodeURIComponent;

export const fetchChoice = ({ testId, fetchImpl = fetch }) => send(() => getJson(`${BASE}${id(testId)}/choice/`, { fetchImpl }), { write: true });
export const saveChoice = ({ testId, choice, fetchImpl = fetch }) =>
  send(() => postJson(`${BASE}${id(testId)}/choice/`, choice, { fetchImpl }), { write: true });

/** One page of the test's bank to tick from. `topic` is "*" for every topic, "=Algebra" for one, "=" for none. */
export function fetchChoicePage({ testId, text = "", topic = "*", page = 1, fetchImpl = fetch }) {
  const query = new URLSearchParams();
  if (text) query.set("text", text);
  if (topic && topic !== "*") query.set("topic", topic.slice(1));
  query.set("page", String(page));
  return send(() => getJson(`${BASE}${id(testId)}/choice/questions/?${query}`, { fetchImpl }), { write: true });
}
