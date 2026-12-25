/** The fetches `/assignments/mine/` makes (`homework/home_api.py`). */

import { freshly } from "../assignments/files.js";
import { ask, REFUSAL } from "../shared/api.js";
import { getJson, postJson } from "../web/http.js";

export { REFUSAL };
export const BASE = "/api/assignments/home/";

const get = (path, fetchImpl) => ask(() => getJson(`${BASE}${path}`, { fetchImpl }));
const post = (path, payload, fetchImpl) => freshly(() => ask(() => postJson(`${BASE}${path}`, payload, { fetchImpl })));

export const fetchHome = ({ fetchImpl = fetch } = {}) => get("", fetchImpl);
export const fetchItems = ({ child, fetchImpl = fetch }) => get(`children/${child}/`, fetchImpl);
export const fetchPost = ({ child, post: id, fetchImpl = fetch }) => get(`children/${child}/posts/${id}/`, fetchImpl);
export const sendWork = ({ child, post: id, payload, fetchImpl = fetch }) =>
  post(`children/${child}/posts/${id}/`, payload, fetchImpl);
export const signOut = ({ fetchImpl = fetch } = {}) => post("sign-out/", {}, fetchImpl);

/** The door. A 401 is its one sentence and a 429 asks for a wait: neither is a page that is not theirs. */
export async function signIn({ admission_number, pin, fetchImpl = fetch }) {
  try {
    const { status, body } = await postJson(`${BASE}sign-in/`, { admission_number, pin }, { fetchImpl });
    if (status === 200) return { ok: true, body };
    if (body && typeof body.detail === "string" && status < 500) return { ok: false, rejected: body.detail };
  } catch {
    // Said below.
  }
  return { ok: false, rejected: "You are not signed in yet: the connection dropped. Try again." };
}
