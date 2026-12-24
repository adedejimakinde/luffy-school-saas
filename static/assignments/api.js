/** The fetches `/assignments/` makes (`homework/api.py`). */

import { ask, REFUSAL } from "../shared/api.js";
import { getJson, postJson } from "../web/http.js";
import { freshly } from "./files.js";

export { REFUSAL };
export const BASE = "/api/assignments/";

const get = (path, fetchImpl) => ask(() => getJson(`${BASE}${path}`, { fetchImpl }));
const post = (path, payload, fetchImpl) => freshly(() => ask(() => postJson(`${BASE}${path}`, payload, { fetchImpl })));

export const fetchOverview = ({ fetchImpl = fetch } = {}) => get("", fetchImpl);
export const fetchPosts = ({ classId, offset = 0, fetchImpl = fetch }) =>
  get(`posts/?class_id=${classId}&offset=${offset}`, fetchImpl);
export const fetchPost = ({ id, fetchImpl = fetch }) => get(`posts/${id}/`, fetchImpl);
export const fetchPupil = ({ id, pupil, fetchImpl = fetch }) => get(`posts/${id}/pupils/${pupil}/`, fetchImpl);
export const fetchParts = ({ id, fetchImpl = fetch }) => get(`posts/${id}/ca/`, fetchImpl);
export const sendPost = ({ payload, fetchImpl = fetch }) => post("posts/", payload, fetchImpl);
export const moveDue = ({ id, due, fetchImpl = fetch }) => post(`posts/${id}/due/`, { due }, fetchImpl);
export const takeDown = ({ id, fetchImpl = fetch }) => post(`posts/${id}/take-down/`, {}, fetchImpl);
export const saveMark = ({ id, pupil, payload, fetchImpl = fetch }) => post(`posts/${id}/pupils/${pupil}/`, payload, fetchImpl);
export const giveBack = ({ id, pupils = null, fetchImpl = fetch }) => post(`posts/${id}/return/`, { pupils }, fetchImpl);
export const previewCa = ({ id, payload, fetchImpl = fetch }) => post(`posts/${id}/ca/preview/`, payload, fetchImpl);
export const sendCa = ({ id, payload, fetchImpl = fetch }) => post(`posts/${id}/ca/send/`, payload, fetchImpl);
