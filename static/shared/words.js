/** A file's kind and size, a count, and what the last action did. Shared with `/assignments/`. */

import { esc } from "../web/html.js";

const KINDS = {
  pdf: "PDF", doc: "Word", docx: "Word", xls: "Excel", xlsx: "Excel", ppt: "PowerPoint", pptx: "PowerPoint",
  jpg: "Photo", png: "Picture",
};
export const kindOf = (type) => KINDS[type] || "File";

export function sizeOf(bytes) {
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  return `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

export const counted = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/** What the last action did, or why it could not. */
export const said = (note, problem) =>
  (note ? `<p class="msg" role="status">${esc(note)}</p>` : "") +
  (problem ? `<p class="problem" role="alert">${esc(problem)}</p>` : "");
