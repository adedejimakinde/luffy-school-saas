/* Class position and grade calculator: the sums. No page, no network, no storage.
   Scores are whole numbers of millionths, so 0.1 + 0.2 is exactly 0.3 and two
   totals are equal only when they are. See docs/website-tools.md. */

export const UNIT = 1e6;

export const SCALES = {
  jss: { label: "JSS: A to F", bands: [["A", 70], ["B", 60], ["C", 50], ["D", 45], ["E", 40], ["F", 0]] },
  sss: {
    label: "SSS: A1 to F9 (WAEC style)",
    bands: [["A1", 75], ["B2", 70], ["B3", 65], ["C4", 60], ["C5", 55], ["C6", 50], ["D7", 45], ["E8", 40], ["F9", 0]],
  },
  none: { label: "No grades", bands: [] },
};

const MISSING = new Set(["abs", "absent", "ab", "a", "-", "--", "---", "\u2013", "\u2014", "n/a", "na", "nil", "x", "nr"]);
const NUMBER = /^(\d+(\.\d*)?|\.\d+)%?$/;

/** One score cell: a number (in units), a missing score (blank, ABS, a dash) or text that is neither. */
export function parseScore(cell) {
  const text = cell == null ? "" : String(cell).trim();
  if (text === "" || MISSING.has(text.toLowerCase())) return { kind: "missing", text };
  if (!NUMBER.test(text)) return { kind: "invalid", text };
  const [whole, fraction = ""] = text.replace("%", "").split(".");
  const padded = (fraction + "000000").slice(0, 6);
  let units = Number(whole) * UNIT + Number(padded);
  if (fraction.length > 6 && fraction[6] >= "5") units += 1;
  return { kind: "number", text, units };
}

/** `units` as the person would write it: no trailing zeros, at most `dp` decimals. */
export function format(units, dp = 2) {
  const text = (units / UNIT).toFixed(dp);
  return text.includes(".") ? text.replace(/\.?0+$/, "") : text;
}

/** 1st, 2nd, 3rd, 4th, 11th, 12th, 13th, 21st, 22nd, 101st, 111th. */
export function ordinal(n) {
  const tail = n % 100;
  if (tail >= 11 && tail <= 13) return `${n}th`;
  return `${n}${["th", "st", "nd", "rd"][n % 10] || "th"}`;
}

/** The grade for a plain number on a scale ("jss", "sss" or "none"). */
export function gradeFor(value, scale) {
  const bands = (SCALES[scale] || SCALES.none).bands;
  if (!bands.length || !Number.isFinite(value)) return "";
  return bands.find(([, from]) => value >= from)[0];
}

/** The grade for `units / count`, compared exactly: 209 over 3 subjects is 69.67, a B, never rounded up to an A. */
export function gradeForRatio(units, count, scale) {
  const bands = (SCALES[scale] || SCALES.none).bands;
  if (!bands.length) return "";
  return bands.find(([, from]) => units >= from * UNIT * count)[0];
}

/** Competition ranking: [{rank, tied}] for each total, `null` for a student with no total. 89, 89, 89, 70 is 1, 1, 1, 4. */
export function rankTotals(totals) {
  const result = totals.map(() => null);
  const order = totals.map((_, i) => i).filter((i) => totals[i] != null).sort((a, b) => totals[b] - totals[a]);
  let start = 0;
  while (start < order.length) {
    let end = start;
    while (end + 1 < order.length && totals[order[end + 1]] === totals[order[start]]) end++;
    for (let k = start; k <= end; k++) result[order[k]] = { rank: start + 1, tied: end > start };
    start = end + 1;
  }
  return result;
}

export function positionLabel({ rank, tied }) {
  return ordinal(rank) + (tied ? "=" : "");
}

const SUMMARY_ROW = /^(class\s+)?(average|total|mean|highest|lowest|maximum|minimum|max|min)\b/i;

/**
 * Totals, grades and positions.
 * `table` is {headers, rows}; `roles` says what each column is: "name", "admission", "score", "total" or "ignore";
 * `options` is {mode: "one" | "many", scale: "jss" | "sss" | "none"}.
 */
export function buildResults(table, roles, { mode = "one", scale = "none" } = {}) {
  const at = (role) => roles.map((r, i) => (r === role ? i : -1)).filter((i) => i >= 0);
  const [nameCol] = at("name");
  const [admissionCol] = at("admission");
  const scoreCols = at("score");
  const [totalCol] = at("total");
  const givenTotal = scoreCols.length === 0 && totalCol != null;
  const sourceCols = givenTotal ? [totalCol] : scoreCols;
  const many = mode === "many" && scoreCols.length > 0;
  const notes = [];
  if (mode === "many" && !many) notes.push("An average needs the subject columns marked as Score, so the grade is on the total.");
  if (scoreCols.length && totalCol != null) notes.push("The Total given column is not used: the total is worked out from the Score columns.");

  const students = [];
  let skipped = 0;
  for (const row of table.rows) {
    const name = nameCol == null ? "" : String(row[nameCol] ?? "").trim();
    const scores = sourceCols.map((c) => parseScore(row[c]));
    if (!name && scores.every((s) => s.kind === "missing")) continue;
    if (name && SUMMARY_ROW.test(name)) { skipped++; continue; }
    const complete = scores.length > 0 && scores.every((s) => s.kind === "number");
    const total = complete ? scores.reduce((sum, s) => sum + s.units, 0) : null;
    students.push({
      name: name || "(no name)",
      admission: admissionCol == null ? "" : String(row[admissionCol] ?? "").trim(),
      scores,
      total,
      average: many && complete ? total / sourceCols.length : null,
      grade: complete ? (many ? gradeForRatio(total, sourceCols.length, scale) : gradeForRatio(total, 1, scale)) : "",
      incomplete: !complete,
      unreadable: scores.filter((s) => s.kind === "invalid").length,
    });
  }
  if (skipped) notes.push(`${skipped} summary row${skipped === 1 ? "" : "s"} (such as Total or Average) left out.`);

  const ranks = rankTotals(students.map((s) => s.total));
  students.forEach((s, i) => {
    s.rank = ranks[i] && ranks[i].rank;
    s.tied = !!(ranks[i] && ranks[i].tied);
    s.position = ranks[i] ? positionLabel(ranks[i]) : "";
  });
  const ordered = [...students.filter((s) => !s.incomplete).sort((a, b) => a.rank - b.rank), ...students.filter((s) => s.incomplete)];

  const done = ordered.filter((s) => !s.incomplete);
  const mean = (list) => (list.length ? list.reduce((a, b) => a + b, 0) / list.length : null);
  const sharedGroups = new Set(done.filter((s) => s.tied).map((s) => s.rank)).size;
  return {
    students: ordered,
    scoreHeaders: sourceCols.map((c) => String(table.headers[c] ?? "").trim() || `Column ${c + 1}`),
    many,
    scale,
    givenTotal,
    notes,
    summary: {
      count: ordered.length,
      top: done.length ? done[0].total : null,
      classAverage: mean(done.map((s) => (many ? s.average : s.total))),
      incomplete: ordered.length - done.length,
      sharedPositions: sharedGroups,
    },
  };
}

/** One line per scale for the page, such as "A 70 and above, B 60, ...". */
export function describeScale(scale) {
  const bands = SCALES[scale].bands;
  const last = bands.length - 1;
  return bands.map(([grade, from], i) => (i === 0 ? `${grade} ${from} and above` : i === last ? `${grade} below ${bands[i - 1][1]}` : `${grade} ${from}`)).join(", ");
}

const shown = (s) => (s.kind === "number" ? format(s.units, 4) : s.text);

/** The results as columns and rows for a sheet or a page: `cells` are display text, `values` are numbers where there are numbers. */
export function tableOf(results) {
  const { students, scoreHeaders, many, scale, givenTotal } = results;
  const withAdmission = students.some((s) => s.admission);
  const head = ["Position", "Name", ...(withAdmission ? ["Admission no."] : []), ...(givenTotal ? [] : scoreHeaders), "Total", ...(many ? ["Average"] : []), ...(scale !== "none" ? ["Grade"] : [])];
  const rows = students.map((s) => {
    const done = !s.incomplete;
    const cells = [s.incomplete ? "Incomplete" : s.position, s.name, ...(withAdmission ? [s.admission] : []), ...(givenTotal ? [] : s.scores.map(shown)),
      done ? format(s.total, 4) : "", ...(many ? [done ? format(s.average, 2) : ""] : []), ...(scale !== "none" ? [s.grade] : [])];
    const values = cells.map((c, i) => (i >= (withAdmission ? 3 : 2) && c !== "" && /^\d+(\.\d+)?$/.test(c) ? Number(c) : c));
    return { cells, values };
  });
  const first = withAdmission ? 3 : 2;
  return { head, rows, numeric: head.map((h, i) => i >= first && h !== "Grade") };
}

/** One student per line, for WhatsApp, Word or Docs: "1st  Damilola Ojo  94  A". */
export function copyText(results) {
  return results.students.map((s) => {
    if (s.incomplete) return `Incomplete  ${s.name}`;
    const figures = [format(s.total, 4)];
    if (results.many) figures[0] += ` (average ${format(s.average, 2)})`;
    if (s.grade) figures.push(s.grade);
    return [s.position, s.name, ...figures].join("  ");
  }).join("\n");
}

/** A file name from the class name: "JSS 2A" becomes "jss-2a-results.xlsx". */
export function fileName(className, extension) {
  const slug = String(className || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 40);
  return `${slug || "class"}-results.${extension}`;
}
