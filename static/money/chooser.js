/** The term and date chooser on the money pages, and the options of any list. */

import { esc } from "../web/html.js";

export const CHOOSE_DATES = "dates";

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
