/* Reads a typed PDF: pdf.js (self-hosted, loaded only now) gives the text and where it sits; y is the row, x the column. */

/** Rows of cells from pages of {str, x, y, w, h} text pieces. */
export function rowsFromItems(pages) {
  const lines = [];
  for (const items of pages) {
    const sorted = items.filter((i) => i.str.trim()).sort((a, b) => b.y - a.y || a.x - b.x);
    const page = [];
    for (const item of sorted) {
      const line = page.find((l) => Math.abs(l.y - item.y) <= Math.max(2, item.h * 0.5));
      if (line) line.items.push(item); else page.push({ y: item.y, items: [item] });
    }
    lines.push(...page.sort((a, b) => b.y - a.y));
  }
  const cellsOf = (line) => {
    const cells = [];
    for (const it of line.items.sort((a, b) => a.x - b.x)) {
      const last = cells[cells.length - 1];
      if (last && it.x - last.x1 <= Math.max(1.5, it.h * 0.7)) {
        last.str += (it.x - last.x1 > it.h * 0.1 ? " " : "") + it.str.trim(); last.x1 = it.x + it.w;
      } else cells.push({ str: it.str.trim(), x0: it.x, x1: it.x + it.w });
    }
    return cells;
  };
  const rows = lines.map(cellsOf);
  // Columns come from the rows that hold numbers, so a wide heading cannot join two columns together.
  const spans = [];
  const numbered = rows.filter((r) => r.length >= 2 && r.some((c) => /\d/.test(c.str)));
  const counts = new Map();
  numbered.forEach((r) => counts.set(r.length, (counts.get(r.length) || 0) + 1));
  const usual = [...counts].sort((a, b) => b[1] - a[1] || b[0] - a[0])[0]?.[0] || 2;
  // A footer or a title line has fewer cells than a student's row, and would join two columns if it counted.
  numbered.filter((r) => r.length >= Math.ceil(usual * 0.75)).flatMap((r) => r).sort((a, b) => a.x0 - b.x0).forEach((c) => {
    const last = spans[spans.length - 1];
    if (last && c.x0 <= last.x1) last.x1 = Math.max(last.x1, c.x1); else spans.push({ x0: c.x0, x1: c.x1 });
  });
  if (!spans.length) return rows.map((r) => r.map((c) => c.str));
  const columnOf = (c) => {
    const mid = (c.x0 + c.x1) / 2;
    let best = 0, gap = Infinity;
    spans.forEach((s, i) => { const d = mid < s.x0 ? s.x0 - mid : mid > s.x1 ? mid - s.x1 : 0; if (d < gap) { gap = d; best = i; } });
    return best;
  };
  return rows.map((cells) => {
    const row = Array(spans.length).fill("");
    cells.forEach((c) => { const i = columnOf(c); row[i] = row[i] ? `${row[i]} ${c.str}` : c.str; });
    return row;
  });
}

/** Rows from the PDF's bytes. `lib` and `worker` are where pdf.js and its worker are served. */
export async function readPdf(buffer, { lib, worker }) {
  const pdfjs = await import(lib);
  pdfjs.GlobalWorkerOptions.workerSrc = worker;
  let doc;
  const task = pdfjs.getDocument({ data: new Uint8Array(buffer), isEvalSupported: false, useSystemFonts: false, verbosity: 0 });
  try {
    doc = await task.promise;
  } catch (e) {
    if (e && e.name === "PasswordException") throw new Error("This PDF is password protected. Remove the password and try again.");
    throw new Error("This PDF could not be opened. Try the Excel or Word file instead.");
  }
  const pages = [];
  for (let n = 1; n <= Math.min(doc.numPages, 60); n++) {
    const content = await (await doc.getPage(n)).getTextContent();
    pages.push(content.items.filter((i) => typeof i.str === "string").map((i) => ({ str: i.str, x: i.transform[4], y: i.transform[5], w: i.width, h: i.height || Math.abs(i.transform[3]) || 10 })));
  }
  await task.destroy();
  if (pages.flat().map((i) => i.str.trim()).join("").length < 10) {
    const none = new Error("This PDF has no text we can read. It looks scanned or photographed. Please upload the Excel or Word file instead.");
    none.noText = true;
    throw none;
  }
  return rowsFromItems(pages);
}
