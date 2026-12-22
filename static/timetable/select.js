/** The fields the two editing pages choose from. Apart, so a page with no choice does not carry them. */

import { esc } from "../web/html.js";

export function select(id, attributes, options, chosen) {
  const rows = options.map(
    ([value, label]) =>
      `<option value="${esc(value)}"${String(value) === String(chosen) ? " selected" : ""}>${esc(label)}</option>`,
  );
  return `<select id="${id}" ${attributes}>${rows.join("")}</select>`;
}

export const field = (id, label, control) => `<div class="field"><label for="${id}">${label}</label>${control}</div>`;

export const termField = (index) =>
  field("term", "Term", select(
    "term", "data-term", index.terms.map((t) => [t.term_id, `${t.term}${t.is_current ? " (current)" : ""}`]), index.term_id,
  ));
