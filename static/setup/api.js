/**
 * The fetches the setup screen makes, and what each answer means.
 */

import { csrfToken, getJson, postJson, putJson } from "../web/http.js";

/** The states the whole page can be in, other than holding the school's shape. */
export const REFUSAL = {
  /** Signed in, and not somebody who shapes this school. */
  NOT_THE_OFFICE: "not-the-office",
  /** The portal, or a host that is not a school's. */
  WRONG_HOST: "wrong-host",
  EXPIRED: "expired",
  SIGNED_OUT: "signed-out",
  BROKEN: "broken",
};

/** What one write can come back as, beyond having worked. */
export const SAVE = {
  /** The calendar disagrees with itself, or the name is taken. Retypable. */
  REJECTED: "rejected",
  /** A standing they do not have. No retry helps. */
  NOT_ALLOWED: "not-allowed",
};

const SESSION_EXPIRED = "session_expired";

export function setupUrl() {
  return "/api/academics/setup/";
}

export function termsUrl() {
  return "/api/academics/terms/";
}

export function currentTermUrl(termId) {
  return `/api/academics/terms/${encodeURIComponent(termId)}/current/`;
}

export function currentReviewUrl(termId) {
  return `/api/academics/terms/${encodeURIComponent(termId)}/current/review/`;
}

export function classesUrl() {
  return "/api/academics/classes/";
}

export function colourUrl() {
  return "/api/academics/card/colour/";
}

export function crestUrl() {
  return "/api/academics/card/crest/";
}

export function positionUrl() {
  return "/api/academics/card/position/";
}

export function ministryUrl() {
  return "/api/academics/card/ministry/";
}

export function templateUrl() {
  return "/api/academics/card/template/";
}

export function publicPageUrl() {
  return "/api/academics/public-page/";
}

export function lgaUrl() {
  return "/api/academics/lga/";
}

export function contactEmailUrl() {
  return "/api/academics/contact-email/";
}

/**
 * Which page-level state an answer produces.
 *
 * **403 and 404 are different refusals.** A 403 is `can_set_up()`: signed in
 * at this school and not the office — a teacher, a bursar. A 404 is
 * `_school_of()`: this host is not a school's, so there is no calendar behind
 * the URL at all.
 */
export function refusalFor(status, body) {
  if (status === 403) return REFUSAL.NOT_THE_OFFICE;
  if (status === 404) return REFUSAL.WRONG_HOST;
  if (status === 401) {
    return body && body.code === SESSION_EXPIRED
      ? REFUSAL.EXPIRED
      : REFUSAL.SIGNED_OUT;
  }
  return REFUSAL.BROKEN;
}


/** The school's shape: every term and every class group. */
export async function fetchSetup({ fetchImpl = fetch } = {}) {
  let answer;
  try {
    answer = await getJson(setupUrl(), { fetchImpl });
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
  if (answer.status === 200 && answer.body) return { ok: true, body: answer.body };
  return {
    ok: false,
    refusal: refusalFor(answer.status, answer.body),
    body: answer.body || {},
  };
}

/**
 * Classify a write.
 *
 * **422 and 403 stay apart** because their remedies do: a calendar that
 * disagrees with itself is something the person can retype, and a standing
 * they do not have is not. Both arrive with a sentence the server wrote —
 * `full_clean()` turning a model constraint into words — and the page prints
 * it rather than inventing its own.
 */
function classify(answer, created = 201) {
  if (answer.status === created || answer.status === 200) {
    return { ok: true, row: answer.body || {} };
  }
  if (answer.status === 422) return { ok: false, outcome: SAVE.REJECTED, body: answer.body || {} };
  if (answer.status === 403) return { ok: false, outcome: SAVE.NOT_ALLOWED, body: answer.body || {} };
  return {
    ok: false,
    refusal: refusalFor(answer.status, answer.body),
    body: answer.body || {},
  };
}

/** Open a term's record. Does **not** make it current — that is a second act. */
export async function createTerm({ term, fetchImpl = fetch }) {
  try {
    return classify(await postJson(termsUrl(), term, { fetchImpl }));
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
}

/**
 * What making this term current would do to the class lists, before it is done:
 * each class, how many children go into the new term with it, and who does not
 * (audit G-01). Reads only.
 */
export async function fetchTermChange({ termId, fetchImpl = fetch }) {
  let answer;
  try {
    answer = await getJson(currentReviewUrl(termId), { fetchImpl });
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
  if (answer.status === 200 && answer.body) return { ok: true, body: answer.body };
  if (answer.status === 403) return { ok: false, outcome: SAVE.NOT_ALLOWED, body: answer.body || {} };
  return { ok: false, refusal: refusalFor(answer.status, answer.body), body: answer.body || {} };
}

/**
 * Say which term the school is teaching now. The old one is cleared server-side,
 * and within a session every class list is carried into the new term in the same
 * act; the answer's `carried` says how many children. `{changed: true}` when
 * the school's lists moved since the review was drawn: nothing was switched.
 */
export async function makeCurrent({ termId, seen = "", fetchImpl = fetch }) {
  try {
    // `seen` is the token of the review the person was shown. The server works
    // the review out again and refuses (409) if it is missing or no longer
    // holds: the switch that happens is the one that was shown.
    const answer = await putJson(currentTermUrl(termId), { seen }, { fetchImpl });
    if (answer.status === 409) return { ok: false, changed: true, body: answer.body || {} };
    return classify(answer, 200);
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
}

/** Open a class group. */
export async function createClass({ group, fetchImpl = fetch }) {
  try {
    return classify(await postJson(classesUrl(), group, { fetchImpl }));
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
}

/** The card's one colour. A 422 is a colour too light to read, and says so. */
export async function saveColour({ colour, fetchImpl = fetch }) {
  let answer;
  try {
    answer = await putJson(colourUrl(), { colour }, { fetchImpl });
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
  return classify(answer, 200);
}

/**
 * This school's own contact email — where a reply to its outgoing mail
 * lands (`docs/messaging.md` D17). A 422 is an address that does not look
 * like one, and says so; blank clears it.
 */
export async function saveContactEmail({ contact_email, fetchImpl = fetch }) {
  let answer;
  try {
    answer = await putJson(contactEmailUrl(), { contact_email }, { fetchImpl });
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
  return classify(answer, 200);
}

export function cutoffUrl(termId) {
  return `/api/academics/terms/${encodeURIComponent(termId)}/attendance-cutoff/`;
}

/**
 * The last day whose registers count on a term's report cards (audit G-10).
 * Blank clears it: the term's last day is then the cut-off. A 409 (a class of
 * the term is past draft) is a sentence for the term's row, like a 422.
 */
export async function saveCutoff({ termId, cutoff, fetchImpl = fetch }) {
  let answer;
  try {
    answer = await putJson(cutoffUrl(termId), { attendance_cutoff: cutoff || null }, { fetchImpl });
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
  if (answer.status === 409) return { ok: false, outcome: SAVE.REJECTED, body: answer.body || {} };
  return classify(answer, 200);
}

/** The local government area the school sits in. Blank clears it. */
export async function saveLga({ lga, school_code = "", fetchImpl = fetch }) {
  let answer;
  try {
    answer = await putJson(lgaUrl(), { lga, school_code }, { fetchImpl });
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
  return classify(answer, 200);
}

export function openDayUrl(termId) {
  return `/api/academics/terms/${encodeURIComponent(termId)}/open-day/`;
}

/** The day of a term's Open Day (the Oyo State sheet). Blank clears it. */
export async function saveOpenDay({ termId, openDay, fetchImpl = fetch }) {
  let answer;
  try {
    answer = await putJson(openDayUrl(termId), { open_day: openDay || null }, { fetchImpl });
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
  return classify(answer, 200);
}

export function oyoUrl() {
  return "/api/academics/card/oyo/";
}

/** The Oyo State sheet's register fill and Ministry approval number. */
export async function saveOyoSettings({ fill_attendance_from_register, ministry_approval_no, fetchImpl = fetch }) {
  let answer;
  try {
    answer = await putJson(oyoUrl(), { fill_attendance_from_register, ministry_approval_no }, { fetchImpl });
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
  return classify(answer, 200);
}

/** Whether the Ogun State card opens with the ministry's heading. */
export async function saveShowMinistry({ show_ministry, fetchImpl = fetch }) {
  let answer;
  try {
    answer = await putJson(ministryUrl(), { show_ministry }, { fetchImpl });
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
  return classify(answer, 200);
}

/** Whether the card prints the child's position in class. */
export async function saveShowPosition({ show_position, fetchImpl = fetch }) {
  let answer;
  try {
    answer = await putJson(positionUrl(), { show_position }, { fetchImpl });
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
  return classify(answer, 200);
}

/**
 * Choose the Standard card or the Ogun State card. Choosing Ogun sets up its
 * assessments, traits and scale on the server, and the answer says what it did.
 */
export async function saveTemplate({ template, fetchImpl = fetch }) {
  let answer;
  try {
    answer = await putJson(templateUrl(), { template }, { fetchImpl });
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
  return classify(answer, 200);
}

/**
 * What the school's public page says. A 422 is text that is too long or a
 * phone number that is not one, and says so; blank clears a field.
 */
export async function savePublicPage({ about, address, phone, short_name, fetchImpl = fetch }) {
  let answer;
  try {
    const body = short_name === undefined ? { about, address, phone } : { about, address, phone, short_name };
    answer = await putJson(publicPageUrl(), body, { fetchImpl });
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
  return classify(answer, 200);
}

/**
 * A new crest, as the file itself. Multipart, so the browser writes the body
 * and its boundary; the CSRF token goes in the header as it does for JSON.
 * Retried once on a stale token, as `postJson` does.
 */
export async function uploadCrest({ file, fetchImpl = fetch }) {
  const send = async (refresh) => {
    const body = new FormData();
    body.append("crest", file);
    const response = await fetchImpl(crestUrl(), {
      method: "POST",
      headers: { Accept: "application/json", "X-CSRFToken": await csrfToken({ fetchImpl, refresh }) },
      credentials: "same-origin",
      body,
    });
    let parsed = null;
    try {
      parsed = await response.json();
    } catch {
      parsed = null;
    }
    return { status: response.status, body: parsed };
  };
  let answer;
  try {
    answer = await send(false);
    if (answer.status === 403 && answer.body && answer.body.code === "csrf_failed") {
      answer = await send(true);
    }
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
  return classify(answer, 200);
}

/** No crest: the card goes back to the school's initials. */
export async function removeCrest({ fetchImpl = fetch }) {
  let answer;
  try {
    const response = await fetchImpl(crestUrl(), {
      method: "DELETE",
      headers: { Accept: "application/json", "X-CSRFToken": await csrfToken({ fetchImpl }) },
      credentials: "same-origin",
    });
    let parsed = null;
    try {
      parsed = await response.json();
    } catch {
      parsed = null;
    }
    answer = { status: response.status, body: parsed };
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
  return classify(answer, 200);
}

/** Which department a subject sits under on a senior Ogun card. */
export async function saveDepartment({ subjectId, department, fetchImpl = fetch }) {
  let answer;
  try {
    answer = await putJson(
      `/api/academics/subjects/${encodeURIComponent(subjectId)}/department/`,
      { department },
      { fetchImpl },
    );
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
  return classify(answer, 200);
}

export function conductUrl(path = "") {
  return `/api/results/report-card/conduct/${path}`;
}

/** Switch the affective or the psychomotor section on or off. */
export async function saveSection({ group, enabled, fetchImpl = fetch }) {
  return conductWrite(putJson, conductUrl(`${encodeURIComponent(group)}/enabled/`), { enabled }, fetchImpl);
}

/** A new line at the end of a section. */
export async function addTrait({ group, name, fetchImpl = fetch }) {
  return conductWrite(postJson, conductUrl(`${encodeURIComponent(group)}/traits/`), { name }, fetchImpl);
}

/** Rename a trait, or hide or show it: either or both. Never deletes. */
export async function changeTrait({ traitId, name, hidden, fetchImpl = fetch }) {
  const body = {};
  if (name !== undefined) body.name = name;
  if (hidden !== undefined) body.hidden = hidden;
  return conductWrite(putJson, conductUrl(`traits/${encodeURIComponent(traitId)}/`), body, fetchImpl);
}

/** Put a section's traits in this order. */
export async function saveOrder({ group, traitIds, fetchImpl = fetch }) {
  return conductWrite(putJson, conductUrl(`${encodeURIComponent(group)}/order/`), { trait_ids: traitIds }, fetchImpl);
}

/** Rename one point of the 1 to 5 scale. The number does not move. */
export async function saveScaleLabel({ value, label, fetchImpl = fetch }) {
  return conductWrite(putJson, conductUrl(`scale/${encodeURIComponent(value)}/`), { label }, fetchImpl);
}

async function conductWrite(send, url, body, fetchImpl) {
  let answer;
  try {
    answer = await send(url, body, { fetchImpl });
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
  return classify(answer, 200);
}

async function calendar(send) {
  try {
    const answer = await send();
    // 409: the school is no longer on the Oyo State template.
    if (answer.status === 409) return { ok: false, outcome: SAVE.REJECTED, body: answer.body || {} };
    return classify(answer, 200);
  } catch (error) {
    return { ok: false, refusal: REFUSAL.BROKEN, body: { detail: String(error) } };
  }
}

const CALENDAR_URL = "/api/academics/calendar-preset/";

/** What the Oyo State calendar would fill in. Writes nothing. */
export const fetchCalendar = ({ fetchImpl = fetch } = {}) => calendar(() => getJson(CALENDAR_URL, { fetchImpl }));

/** Fill it in, with the days opened the school ticked. */
export const confirmCalendar = ({ days, fetchImpl = fetch }) => calendar(() => postJson(CALENDAR_URL, { days }, { fetchImpl }));
