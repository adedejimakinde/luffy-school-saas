/* "Download PDF": a plain A4 broadsheet written in the browser, in the standard Helvetica fonts.
   Loaded only when the button is pressed, and never part of the page's own weight. */

const REGULAR = "278,278,355,556,556,889,667,191,333,333,389,584,278,333,278,278,556,556,556,556,556,556,556,556,556,556,278,278,584,584,584,556,1015,667,667,722,722,667,611,778,722,278,500,667,556,833,722,778,667,778,722,667,611,722,667,944,667,667,611,278,278,278,469,556,333,556,556,500,556,556,278,556,556,222,222,500,222,833,556,556,556,556,333,500,278,556,500,722,500,500,500,334,260,334,584".split(",").map(Number);
const BOLD = "278,333,474,556,556,889,722,238,333,333,389,584,278,333,278,278,556,556,556,556,556,556,556,556,556,556,333,333,584,584,584,611,975,722,722,722,722,667,611,778,722,278,556,722,611,833,722,778,667,778,722,667,611,722,667,944,667,667,611,333,278,333,584,556,333,556,611,556,611,556,333,611,611,278,278,556,278,889,611,611,611,611,389,556,333,611,556,778,556,556,500,389,280,389,584".split(",").map(Number);

/** Plain ASCII: accents are dropped (Helvetica has no dot-below letters), quotes and dashes made simple. */
export function plain(text) {
  return String(text ?? "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[\u2018\u2019]/g, "'").replace(/[\u201c\u201d]/g, '"').replace(/[\u2013\u2014]/g, "-")
    .replace(/[^\x20-\x7e]/g, "?");
}
const width = (text, size, bold) => [...text].reduce((n, ch) => n + (bold ? BOLD : REGULAR)[ch.charCodeAt(0) - 32], 0) * size / 1000;

/** `text` broken into lines that fit `max` points; a word too long for a line is broken where it must be. */
export function wrap(text, max, size, bold) {
  const lines = [];
  let line = "";
  for (let word of text.split(/\s+/).filter(Boolean)) {
    while (width(word, size, bold) > max && word.length > 1) {
      let cut = word.length - 1;
      while (cut > 1 && width(word.slice(0, cut), size, bold) > max) cut--;
      if (line) { lines.push(line); line = ""; }
      lines.push(word.slice(0, cut));
      word = word.slice(cut);
    }
    const next = line ? `${line} ${word}` : word;
    if (line && width(next, size, bold) > max) { lines.push(line); line = word; } else line = next;
  }
  if (line) lines.push(line);
  return lines.length ? lines : [""];
}

const num = (n) => (Math.round(n * 100) / 100).toString();
const str = (s) => `(${s.replace(/[\\()]/g, "\\$&")})`;

/** {title, date, ties, head, rows, numeric} to bytes. `ties` is the line that says what follows a tie. `rows` are arrays of display text, `numeric` flags the right-aligned columns. */
export function buildPdf({ title, date, ties, head, rows, numeric, credit }) {
  const wide = head.length > 8;
  const [W, H] = wide ? [841.89, 595.28] : [595.28, 841.89];
  const M = 36, size = 9, lead = 12, pad = 4;
  const natural = head.map((h, c) => Math.max(width(plain(h), size, true), ...rows.map((r) => Math.min(width(plain(r[c]), size), 60))) + 2 * pad);
  const fixed = head.map((_, c) => (c === 1 ? 0 : Math.min(natural[c], c === 0 ? 62 : 70)));
  const room = W - 2 * M - fixed.reduce((a, b) => a + b, 0);
  const cols = fixed.map((w, c) => (c === 1 ? Math.max(room, 90) : w));
  const scale = (W - 2 * M) / cols.reduce((a, b) => a + b, 0);
  const widths = scale < 1 ? cols.map((w) => w * scale) : cols;
  const xs = widths.map((_, c) => M + widths.slice(0, c).reduce((a, b) => a + b, 0));

  const pages = [];
  let out, y;
  const start = () => { out = []; pages.push(out); y = H - M; };
  const text = (s, x, yy, bold, color = "0.05 0.09 0.15") => out.push(`BT /${bold ? "F2" : "F1"} ${size} Tf ${color} rg ${num(x)} ${num(yy)} Td ${str(s)} Tj ET`);
  const rowAt = (cells, bold, fill, textColor) => {
    const wrapped = cells.map((c, i) => wrap(plain(c), widths[i] - 2 * pad, size, bold));
    const h = Math.max(...wrapped.map((l) => l.length)) * lead + 2 * pad - 2;
    if (y - h < M + 30) return null;
    if (fill) out.push(`${fill} rg ${num(M)} ${num(y - h)} ${num(W - 2 * M)} ${num(h)} re f`);
    wrapped.forEach((lines, i) => lines.forEach((l, k) => {
      const w = width(l, size, bold);
      text(l, numeric[i] ? xs[i] + widths[i] - pad - w : xs[i] + pad, y - pad - size - k * lead + 1, bold, textColor);
    }));
    out.push(`0.89 0.9 0.92 RG 0.5 w ${num(M)} ${num(y - h)} m ${num(W - M)} ${num(y - h)} l S`);
    y -= h;
    return h;
  };
  const header = () => rowAt(head, true, "0.078 0.239 0.549", "1 1 1");
  start();
  out.push(`BT /F2 16 Tf 0.05 0.09 0.15 rg ${M} ${num(y - 16)} Td ${str(plain(title))} Tj ET`);
  y -= 24;
  out.push(`BT /F1 10 Tf 0.36 0.39 0.46 rg ${M} ${num(y - 10)} Td ${str(plain(date))} Tj ET`);
  if (ties) {
    y -= 14;
    out.push(`BT /F1 10 Tf 0.36 0.39 0.46 rg ${M} ${num(y - 10)} Td ${str(plain(ties))} Tj ET`);
  }
  y -= 22;
  header();
  rows.forEach((cells, n) => {
    if (rowAt(cells, false, n % 2 ? "0.96 0.96 0.97" : null) === null) { start(); header(); rowAt(cells, false, n % 2 ? "0.96 0.96 0.97" : null); }
  });
  pages.forEach((p, i) => {
    p.push(`BT /F1 8 Tf 0.36 0.39 0.46 rg ${M} 22 Td ${str(plain(credit))} Tj ET`);
    const label = `Page ${i + 1} of ${pages.length}`;
    p.push(`BT /F1 8 Tf 0.36 0.39 0.46 rg ${num(W - M - width(label, 8))} 22 Td ${str(label)} Tj ET`);
  });

  const objects = ["<< /Type /Catalog /Pages 2 0 R >>", "", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"];
  const kids = [];
  pages.forEach((p, i) => {
    const body = p.join("\n");
    objects.push(`<< /Length ${body.length} >>\nstream\n${body}\nendstream`);
    objects.push(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${num(W)} ${num(H)}] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents ${5 + 2 * i} 0 R >>`);
    kids.push(`${6 + 2 * i} 0 R`);
  });
  objects[1] = `<< /Type /Pages /Kids [${kids.join(" ")}] /Count ${pages.length} >>`;
  let file = "%PDF-1.4\n";
  const offsets = objects.map((o, i) => { const at = file.length; file += `${i + 1} 0 obj\n${o}\nendobj\n`; return at; });
  const xref = file.length;
  file += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n${offsets.map((o) => `${String(o).padStart(10, "0")} 00000 n \n`).join("")}trailer\n<< /Size ${objects.length + 1} /Root 1 0 R /Info << /Title ${str(plain(title))} /Producer (classnode.co) >> >>\nstartxref\n${xref}\n%%EOF\n`;
  return Uint8Array.from(file, (ch) => ch.charCodeAt(0));
}
