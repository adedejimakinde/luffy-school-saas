/* Rows in, a table out: where the header is, what each column is, what sort of sheet it is. */

import { parseScore } from "./calc.js";

export const ROLES = [
  ["name", "Student name"],
  ["admission", "Admission no."],
  ["score", "Score (add up)"],
  ["total", "Total given"],
  ["ignore", "Ignore"],
];

const filled = (row) => row.filter((c) => String(c ?? "").trim() !== "").length;
const isNumber = (c) => parseScore(c).kind === "number";
const SUBJECTS = /\b(math(s|ematics)?|english|biology|chemistry|physics|civic|economics|government|literature|geography|agric(ultural)?|commerce|accounting|computer|ict|science|technology|studies|french|yoruba|igbo|hausa|crs|irs|religious|history|music|art|arts|business|nutrition|drawing|phe|pvs|cca|marketing|data processing)\b/i;
const CA_LIKE = /\b(ca|c\.a|test|exam|examination|assignment|project|mid.?term|continuous|quiz|practical|1st|2nd|3rd|first|second|third)\b/i;
const SCORE_HEAD = /\b(ca|c\.a|test|exam|examination|assignment|project|mid.?term|continuous|quiz|practical|scores?|marks?)\b/i;
const IGNORE = /^(s\/?n|s\/?no|sn|no|no\.|#|sr|serial|pos|position|rank|grade|remarks?|comments?|sex|gender|age|class|average|avg|mean|%|percent(age)?|status)\.?$/i;

/** The header row, its body, and the title lines above it. Blank and one-cell rows are skipped. */
export function findTable(rows) {
  const used = rows.map((r) => r.map((c) => String(c ?? "").trim())).filter((r) => filled(r) > 0);
  let at = -1;
  // A header is text with a row of numbers right under it; a title is not. If no row has that, any text row with numbers soon after.
  for (const reach of [1, 3]) {
    for (let i = 0; i < Math.min(used.length - 1, 25) && at < 0; i++) {
      const row = used[i], n = filled(row);
      if (n < 2 || row.filter((c) => c && isNumber(c)).length / n > 0.4) continue;
      if (used.slice(i + 1, i + 1 + reach).some((r) => r.some(isNumber))) at = i;
    }
  }
  const width = Math.max(0, ...used.map((r) => r.length));
  const pad = (r) => Array.from({ length: width }, (_, i) => r[i] ?? "");
  if (at < 0) return { headers: Array.from({ length: width }, (_, i) => `Column ${i + 1}`), rows: used.map(pad), titles: [], headed: false };
  const headers = pad(used[at]);
  const key = headers.join("|").toLowerCase();
  const body = used.slice(at + 1).filter((r) => pad(r).join("|").toLowerCase() !== key).map(pad);
  const keep = headers.map((h, c) => h !== "" || body.some((r) => r[c] !== ""));
  const cut = (r) => r.filter((_, c) => keep[c]);
  return { headers: cut(headers).map((h, i) => h || `Column ${i + 1}`), rows: body.map(cut), titles: used.slice(0, at).map((r) => r.filter(Boolean).join(" ")), headed: true };
}

/** A role for each column, from its header and then from what is under it. */
export function guessRoles(table) {
  const { headers, rows } = table;
  const share = (c) => {
    const cells = rows.map((r) => String(r[c] ?? "").trim()).filter(Boolean);
    return cells.length ? cells.filter((x) => parseScore(x).kind !== "invalid").length / cells.length : 0;
  };
  const roles = headers.map((h, c) => {
    const head = h.trim();
    const mostlyNumbers = share(c) >= 0.5;
    const empty = rows.every((r) => !String(r[c] ?? "").trim());
    if (empty || IGNORE.test(head)) return "ignore";
    if (/admission|\badm\b|reg(istration)?\.?\s*(no|number)|student\s*(id|no)|^id$|matric/i.test(head)) return "admission";
    if (/^(grand\s+|overall\s+)?(total|sum)(\s+score)?(\s*\(.*\))?$/i.test(head)) return "total";
    if (/name|student|pupil|candidate/i.test(head) && !mostlyNumbers) return "name";
    if (/^(average|avg|mean|position|grade|remark)/i.test(head)) return "ignore";
    return mostlyNumbers || (SCORE_HEAD.test(head) && share(c) > 0) || (SUBJECTS.test(head) && share(c) > 0) ? "score" : "ignore";
  });
  if (!roles.includes("name")) {
    const c = headers.findIndex((_, i) => roles[i] === "ignore" && share(i) < 0.3 && !rows.every((r) => !String(r[i] ?? "").trim()) && !IGNORE.test(headers[i].trim()));
    if (c >= 0) roles[c] = "name";
  }
  // With subject or CA columns present, the sheet's own Total is worked out again from them.
  if (roles.includes("score") && roles.includes("total")) roles.forEach((r, c) => { if (r === "total") roles[c] = "ignore"; });
  const seen = new Set();
  return roles.map((r) => (r === "name" || r === "admission") && seen.has(r) ? "ignore" : (seen.add(r), r));
}

/** "many" when the score columns are subjects, "one" when they are CA and exam. */
export function guessMode(table, roles) {
  const heads = table.headers.filter((_, c) => roles[c] === "score");
  if (heads.length < 2) return "one";
  const subjects = heads.filter((h) => SUBJECTS.test(h) && !CA_LIKE.test(h)).length;
  if (subjects >= 2 || (heads.length >= 5 && !heads.some((h) => CA_LIKE.test(h)))) return "many";
  return "one";
}

/** SSS only from "SSS" or "SS 1/2/3". "JSS 2" is not SSS. Else JSS. */
export function guessScale(...texts) {
  const text = texts.flat().filter(Boolean).join(" ");
  if (/(?<![a-z])sss(?![a-z])/i.test(text) || /(?<![a-z])ss\s*[123](?![0-9])/i.test(text)) return "sss";
  return "jss";
}

/** The first rows of the sheet for the check, with each cell marked as number, missing or text. */
export function previewKinds(table, roles, count = 8) {
  return table.rows.slice(0, count).map((r) => r.map((cell, c) => {
    if (roles[c] !== "score" && roles[c] !== "total") return "";
    const kind = parseScore(cell).kind;
    return kind === "number" ? "" : kind;
  }));
}
