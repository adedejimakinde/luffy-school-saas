/* Text in, rows out: CSV (quotes, comma or semicolon) and pasted scores. */

const TRAILING = /^(\d+(\.\d+)?|\.\d+|abs|absent|ab|-|\u2013|\u2014)$/i;

export function parseCsv(text) {
  const clean = text.replace(/^\uFEFF/, "");
  const sample = clean.split(/\r\n|\n|\r/).filter((l) => l.trim()).slice(0, 10).join("\n");
  const count = (ch) => sample.split(ch).length - 1;
  const sep = [",", ";", "\t"].sort((a, b) => count(b) - count(a))[0];
  const rows = [];
  let row = [], cell = "", quoted = false, i = 0;
  const endCell = () => { row.push(cell.trim()); cell = ""; };
  const endRow = () => { endCell(); if (row.some((c) => c !== "")) rows.push(row); row = []; };
  while (i < clean.length) {
    const ch = clean[i];
    if (quoted) {
      if (ch === '"' && clean[i + 1] === '"') { cell += '"'; i++; }
      else if (ch === '"') quoted = false;
      else cell += ch;
    } else if (ch === '"' && cell === "") quoted = true;
    else if (ch === sep) endCell();
    else if (ch === "\n" || ch === "\r") { if (ch === "\r" && clean[i + 1] === "\n") i++; endRow(); }
    else cell += ch;
    i++;
  }
  if (cell !== "" || row.length) endRow();
  return rows;
}

/** Lines of "Name 18 17 52": the numbers at the end are the scores, the words before them the name. */
function parseLines(lines) {
  const parsed = lines.map((line) => {
    const words = line.trim().split(/\s+/);
    const scores = [];
    while (words.length > 1 && TRAILING.test(words[words.length - 1])) scores.unshift(words.pop());
    const name = words.join(" ").replace(/^\d{1,3}\s*[.)\-:]\s*/, "").replace(/^\d{1,3}\s+(?=\D)/, "").replace(/[\s:\-]+$/, "");
    return { name, scores, line };
  });
  const width = Math.max(...parsed.map((p) => p.scores.length));
  if (width === 0) return [];
  const head = parsed[0].scores.length === 0 ? parsed.shift() : null;
  let headers = ["Name", ...Array.from({ length: width }, (_, i) => `Score ${i + 1}`)];
  if (head) {
    const pieces = head.line.trim().split(/\s{2,}|\t|,|;/).map((p) => p.trim()).filter(Boolean);
    const words = head.line.trim().split(/\s+/);
    const pick = [pieces, words].find((p) => p.length === width + 1);
    if (pick) headers = pick;
  }
  return [headers, ...parsed.map((p) => [p.name, ...Array.from({ length: width }, (_, i) => p.scores[i] ?? "")])];
}

/** Pasted from Excel or Sheets (tabs), a CSV, or lines typed in WhatsApp. */
export function parsePaste(text) {
  const lines = text.replace(/\r/g, "").split("\n").filter((l) => l.trim());
  if (!lines.length) return [];
  if (lines.some((l) => l.includes("\t")) || lines.filter((l) => /[,;]/.test(l)).length > lines.length / 2) {
    const rows = parseCsv(text);
    const spaced = rows.flat().some((c) => /(^|\s)\d+(\.\d+)?(\s+\d+(\.\d+)?)+$/.test(c));
    if (rows.some((r) => r.length > 1) && !spaced) return rows;
  }
  return parseLines(lines);
}
