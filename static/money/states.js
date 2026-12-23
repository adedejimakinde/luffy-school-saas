/** What the four money pages share: the refusals, the period chooser, the file buttons. */

import { naira } from "../fees/money.js";
import { dayFirst, esc } from "../web/html.js";
import { REFUSAL, fetchFile } from "./api.js";

export const CHOOSE_DATES = "dates";

const page = (name, title, text) =>
  `<section class="state state-${name}" data-state="${name}"><h1>${title}</h1><p>${text}</p></section>`;

/** The whole page for a refusal. */
export function refusal(step, { portal = "" } = {}) {
  const signIn = portal
    ? `<a href="//${esc(portal)}/staff-sign-in/">Sign in again</a>`
    : "Go back to the sign-in page you came from.";
  if (step === REFUSAL.NOT_YOURS) {
    return page("not-yours", "This is not something you can open",
      "The money reports are for the proprietor, the principal and the bursar. If that should include you, ask an administrator of your school.");
  }
  if (step === REFUSAL.WRONG_HOST) {
    return page("wrong-host", "Money reports are on your school's own web address",
      "This page is open on the sign-in site. Open it again from your school's own address.");
  }
  if (step === REFUSAL.EXPIRED) return page("signed-out", "Your session has ended", signIn);
  if (step === REFUSAL.SIGNED_OUT) return page("signed-out", "Please sign in", signIn);
  return page("broken", "This page is not working",
    "Something went wrong on our side. Please try again in a few minutes, and tell whoever runs this system for your school.");
}

/** An amount that may be below zero, with its sign. */
export const money = (kobo) => `${Number(kobo) < 0 ? "-" : ""}${naira(kobo)}`;

export const count = (n, one, many = `${one}s`) => `${esc(n)} ${Number(n) === 1 ? one : many}`;

export const back = (href = "/money/", label = "Money") =>
  `<p class="back"><a class="btn" href="${href}">${label}</a></p>`;

export function note({ note: said = "", problem = "" } = {}) {
  if (problem) return `<p class="msg" role="alert"><span class="label label-stop">Not done</span>${esc(problem)}</p>`;
  if (said) return `<p class="msg" role="status"><span class="label label-ok">Done</span>${esc(said)}</p>`;
  return "";
}

const option = (value, label, chosen) =>
  `<option value="${esc(value)}"${chosen ? " selected" : ""}>${esc(label)}</option>`;

export const options = (rows, chosen) => rows.map(([value, label]) => option(value, label, String(value) === String(chosen))).join("");

export const termOptions = (terms, chosen) =>
  options(terms.map((t) => [t.term_id, t.is_current ? `${t.term} (now)` : t.term]), chosen);

/** A term, or any two dates. `asked` is what the page last asked for. */
export function periodChooser({ terms = [], termId = null, asked = {}, dates = false }) {
  const byDates = dates || Boolean(asked.start);
  return (
    '<form class="chooser" data-form="period"><label class="field">Term or dates' +
    `<select data-period>${termOptions(terms, byDates ? null : termId)}${option(CHOOSE_DATES, "Choose dates", byDates)}</select></label>` +
    (byDates
      ? `<label class="field">From <input type="date" name="start" data-dates="recent" value="${esc(asked.start)}" required></label>` +
        `<label class="field">To <input type="date" name="end" data-dates="recent" value="${esc(asked.end)}" required></label>` +
        '<button type="submit">Show</button>'
      : "") +
    "</form>"
  );
}

/** What a `change` or `submit` on the chooser asks for: null when it was neither. */
export function periodAsked(event) {
  const target = event.target;
  if (event.type === "change" && target.dataset && target.dataset.period !== undefined) {
    return target.value === CHOOSE_DATES ? { dates: true } : { asked: { term_id: Number(target.value) } };
  }
  if (event.type === "submit" && target.dataset && target.dataset.form === "period") {
    event.preventDefault();
    const typed = new FormData(target);
    return { asked: { start: typed.get("start"), end: typed.get("end") } };
  }
  return null;
}

/** `[[url, label], ...]` as buttons; `saveFile()` answers them. */
export const files = (rows) =>
  `<p class="actions files">${rows.map(([url, label]) => `<button type="button" data-file="${esc(url)}">${esc(label)}</button>`).join("")}</p>`;

/** Fetch a file and hand it to the browser to save. Answers with a note to show. */
export async function saveFile(button, asked, { fetchImpl = fetch } = {}) {
  button.disabled = true;
  const answer = await fetchFile(button.dataset.file, asked, fetchImpl);
  button.disabled = false;
  if (!answer.ok) return answer.refusal ? { step: answer.refusal } : { problem: answer.sentence };
  const url = URL.createObjectURL(answer.blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = answer.name;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
  return { note: `Saved ${answer.name}. Who took it and when is recorded.` };
}

/** A period in words, each date kept on one line. */
export const days = (text) => esc(text).replace(/(\d{1,2}) (\w{3}) (\d{4})/g, "$1&nbsp;$2&nbsp;$3");

export const day = (iso) => (iso ? esc(dayFirst(iso)) : "");

