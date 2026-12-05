/* The exam paper shuffler's papers on A4: one layout, three uses (docs/website-tools.md).
   `layout()` places every line of every paper, answer key and the marking sheet on pages, in points, in the
   standard Helvetica fonts; `buildPdf()` writes those pages as a PDF and `draw()` puts the same lines on the page
   for Print, so the printed paper and the downloaded one break at the same place and carry the same page numbers.
   Loaded only when Download all as PDF or Print is pressed, so it is never part of the page's own weight.
   No imports: it is an entry point of its own (tests/test_pages.py). Nothing here reads or sends anything. */

const REGULAR = "278,278,355,556,556,889,667,191,333,333,389,584,278,333,278,278,556,556,556,556,556,556,556,556,556,556,278,278,584,584,584,556,1015,667,667,722,722,667,611,778,722,278,500,667,556,833,722,778,667,778,722,667,611,722,667,944,667,667,611,278,278,278,469,556,333,556,556,500,556,556,278,556,556,222,222,500,222,833,556,556,556,556,333,500,278,556,500,722,500,500,500,334,260,334,584".split(",").map(Number);
const BOLD = "278,333,474,556,556,889,722,238,333,333,389,584,278,333,278,278,556,556,556,556,556,556,556,556,556,556,333,333,584,584,584,611,975,722,722,722,722,667,611,778,722,278,556,722,611,833,722,778,667,778,722,667,611,722,667,944,667,667,611,333,278,333,584,556,333,556,611,556,611,556,333,611,611,278,278,556,278,889,611,611,611,611,389,556,333,556,556,778,556,556,500,389,280,389,584".split(",").map(Number);

/* ---- Text in the PDF's fonts ---- */

/** The standard fonts hold Latin-1 and a few more (WinAnsi). These are the signs a maths paper uses that they do not: written out in words instead. */
const WORDS = {
  "−": "-", "√": "sqrt", "π": "pi", "≤": "<=", "≥": ">=", "≠": "=/=", "≈": "~=", "∠": "angle ", "θ": "theta",
  "α": "alpha", "β": "beta", "γ": "gamma", "Δ": "Delta", "Σ": "Sigma", "∑": "sum", "∞": "infinity", "∴": "therefore", "→": "->",
  "←": "<-", "′": "'", "″": '"', " ": " ", " ": " ", " ": " ", " ": " ", "•": "•", "∈": "in", "∪": "U", "∩": "n",
  "⁰": "^0", "⁴": "^4", "⁵": "^5", "⁶": "^6", "⁷": "^7", "⁸": "^8", "⁹": "^9", "ⁿ": "^n",
  "₀": "_0", "₁": "_1", "₂": "_2", "₃": "_3", "₄": "_4", "₅": "_5", "₆": "_6", "₇": "_7", "₈": "_8", "₉": "_9",
};
/** Characters outside Latin-1 that WinAnsi puts in 0x80 to 0x9f. */
const WINANSI = { "€": 0x80, "‚": 0x82, "…": 0x85, "‘": 0x91, "’": 0x92, "“": 0x93, "”": 0x94, "•": 0x95, "\u2013": 0x96, "\u2014": 0x97, "™": 0x99 };
const WIDE = { 0x80: 556, 0x82: 222, 0x85: 1000, 0x91: 222, 0x92: 222, 0x93: 333, 0x94: 333, 0x95: 350, 0x96: 556, 0x97: 1000, 0x99: 1000,
  0xa0: 278, 0xa1: 333, 0xa2: 556, 0xa3: 556, 0xa4: 556, 0xa5: 556, 0xa6: 260, 0xa7: 556, 0xa9: 737, 0xab: 556, 0xae: 737, 0xb0: 400, 0xb1: 584, 0xb2: 333, 0xb3: 333,
  0xb5: 556, 0xb6: 537, 0xb7: 278, 0xb9: 333, 0xbb: 556, 0xbc: 834, 0xbd: 834, 0xbe: 834, 0xbf: 611, 0xc6: 1000, 0xd0: 722, 0xd7: 584, 0xd8: 778, 0xde: 667, 0xdf: 611,
  0xe6: 889, 0xf0: 556, 0xf7: 584, 0xf8: 611, 0xfe: 556 };

/** `text` as WinAnsi codes in a string, one character per code. Anything the fonts lack is written out in words, or "?" and noted in `lost`. */
export function encode(text, lost) {
  let out = "";
  for (const ch of String(text ?? "").normalize("NFC")) {
    const code = ch.codePointAt(0);
    if (code === 0xa0 || code === 0x200b) { out += " "; continue; }
    if (code >= 0x20 && code <= 0x7e) { out += ch; continue; }
    if (WINANSI[ch]) { out += String.fromCharCode(WINANSI[ch]); continue; }
    if (code >= 0xa1 && code <= 0xff) { out += ch; continue; }
    if (WORDS[ch] !== undefined) { out += WORDS[ch]; if (lost && !"−    ".includes(ch)) lost.add(ch); continue; }
    const base = ch.normalize("NFD").replace(/[̀-ͯ]/g, "");
    if (base !== ch && base.length === 1 && base.charCodeAt(0) < 0x7f) { out += base; continue; }
    if (code < 0x20) { out += " "; continue; }
    out += "?";
    if (lost) lost.add(ch);
  }
  return out;
}

const glyph = (code, bold) => {
  if (code >= 32 && code <= 126) return (bold ? BOLD : REGULAR)[code - 32];
  if (WIDE[code]) return WIDE[code];
  const base = String.fromCharCode(code).normalize("NFD")[0];
  return base && base.charCodeAt(0) >= 32 && base.charCodeAt(0) <= 126 ? (bold ? BOLD : REGULAR)[base.charCodeAt(0) - 32] : 556;
};
/** Width in points of an encoded string. */
export const width = (enc, size, bold) => { let n = 0; for (let i = 0; i < enc.length; i++) n += glyph(enc.charCodeAt(i), bold); return (n * size) / 1000; };

/** `text` broken into lines that fit `max` points: [{text, enc}]. A word too long for a line is broken where it must be. */
export function wrap(text, max, size, bold, lost) {
  const lines = [];
  let line = null;
  const put = (o, e) => {
    if (line && width(`${line.enc} ${e}`, size, bold) <= max) { line.text += ` ${o}`; line.enc += ` ${e}`; }
    else { if (line) lines.push(line); line = { text: o, enc: e }; }
  };
  for (const word of String(text ?? "").split(/\s+/).filter(Boolean)) {
    let o = word, e = encode(word, lost);
    while (width(e, size, bold) > max && [...o].length > 1) {
      const chars = [...o];
      let cut = chars.length - 1;
      while (cut > 1 && width(encode(chars.slice(0, cut).join(""), lost), size, bold) > max) cut--;
      if (line) { lines.push(line); line = null; }
      lines.push({ text: chars.slice(0, cut).join(""), enc: encode(chars.slice(0, cut).join(""), lost) });
      o = chars.slice(cut).join("");
      e = encode(o, lost);
    }
    put(o, e);
  }
  if (line) lines.push(line);
  return lines.length ? lines : [{ text: "", enc: "" }];
}

/* ---- The pages ---- */

export const PAGE = { width: 595.28, height: 841.89 };
const M = 52, TOP = 50, LIMIT = PAGE.height - 66, CONTENT = PAGE.width - 2 * M;
export const CREDIT = "Made with the free exam paper shuffler at www.classnode.co";

/**
 * `doc`: {header: {school, subject, className, term, session, time, instructions}, code, papers: [{type, items}]}
 * where each item is {number, stem, options: [{letter, text}], answer}. Returns {pages, lost}: each page is
 * {ops, label, kind}, each op a text {k:"t", x, y, size, bold, gray, text, enc}, a line {k:"l"} or a box {k:"r"},
 * with y measured down from the top of the page. `lost` lists the signs the PDF fonts do not have.
 */
export function layout(doc) {
  const lost = new Set();
  const pages = [];
  const sections = [];
  let page = null, y = 0, section = null;
  const { header } = doc;

  const begin = (kind, type, label) => { section = { kind, type, label, from: pages.length }; sections.push(section); fresh(); };
  const fresh = () => { page = { ops: [], kind: section.kind, type: section.type }; pages.push(page); y = TOP; };
  const text = (s, x, at, size, bold = false, gray = 0) => page.ops.push({ k: "t", x, y: at, size, bold, gray, text: s.text ?? s, enc: s.enc ?? encode(s, lost) });
  const line = (x1, y1, x2, y2, w = 0.6, gray = 0.5) => page.ops.push({ k: "l", x1, y1, x2, y2, w, gray });
  const box = (x, at, w, h, stroke = 1, gray = 0, fill = null) => page.ops.push({ k: "r", x, y: at, w, h, stroke, gray, fill });
  const centre = (s, at, size, bold, gray) => {
    for (const l of wrap(s, CONTENT, size, bold, lost)) { text(l, (PAGE.width - width(l.enc, size, bold)) / 2, at, size, bold, gray); at += size * 1.25; }
    return at;
  };
  const heading = () => {
    if (header.school) { y = centre(header.school, y + 16, 16, true) - 4; }
    const subject = [header.subject, header.className].filter(Boolean).join(", ");
    if (subject) y = centre(subject, y + 12, 12.5, true) - 2;
    const when = [header.term, header.session].filter(Boolean).join(", ");
    if (when) y = centre(when, y + 11, 11, false) - 2;
    if (header.time) y = centre(`Time allowed: ${header.time}`, y + 11, 11, false) - 2;
  };

  const paper = ({ type, items }) => {
    begin("paper", type, `Type ${type}`);
    heading();
    y += 8;
    const big = `TYPE ${type}`;
    const bw = width(big, 40, true) + 44;
    box((PAGE.width - bw) / 2, y, bw, 54, 2.2, 0);
    text(big, (PAGE.width - width(big, 40, true)) / 2, y + 40, 40, true);
    y += 54 + 20;
    text("Name:", M, y, 11, true);
    line(M + 38, y + 2, M + 300, y + 2, 0.7, 0.2);
    text("Class:", M + 316, y, 11, true);
    line(M + 354, y + 2, M + CONTENT, y + 2, 0.7, 0.2);
    y += 20;
    if (header.instructions) {
      const lead = "Instructions: ";
      const lw = width(lead, 10.5, true);
      const lines = wrap(header.instructions, CONTENT - lw, 10.5, false, lost);
      text(lead, M, y, 10.5, true);
      lines.forEach((l, i) => { text(l, M + lw, y + i * 13.5, 10.5); });
      y += lines.length * 13.5;
    }
    line(M, y + 4, M + CONTENT, y + 4, 1, 0);
    y += 18;

    const NUM = 26, SIZE = 11, LEAD = 14.2;
    const optionX = M + NUM, optionW = CONTENT - NUM;
    for (const item of items) {
      const stem = wrap(item.stem, CONTENT - NUM, SIZE, false, lost);
      const labelled = item.options.map((o) => ({ letter: `${o.letter}.`, lines: null, text: o.text }));
      // Two columns when every option fits on one line in half the width, else one under another.
      const n = labelled.length;
      const fits = (cols) => labelled.every((o) => width(encode(o.text, lost), SIZE, false) + 20 <= optionW / cols - 6);
      const cols = n >= 2 && fits(2) ? 2 : 1;
      const colW = optionW / cols;
      const ops = [];
      let at = 0;
      stem.forEach((l, i) => ops.push({ l, x: M + NUM, at: at + i * LEAD }));
      at += stem.length * LEAD + 1.5;
      if (cols > 1) {
        for (let r = 0; r < Math.ceil(n / cols); r++) {
          labelled.slice(r * cols, r * cols + cols).forEach((o, c) => {
            ops.push({ s: o.letter, x: optionX + c * colW, at, bold: true });
            ops.push({ l: { text: o.text, enc: encode(o.text, lost) }, x: optionX + c * colW + 18, at });
          });
          at += LEAD;
        }
      } else {
        for (const o of labelled) {
          const lines = wrap(o.text, optionW - 18, SIZE, false, lost);
          ops.push({ s: o.letter, x: optionX, at, bold: true });
          lines.forEach((l, i) => ops.push({ l, x: optionX + 18, at: at + i * LEAD }));
          at += lines.length * LEAD;
        }
      }
      const height = at + 6;
      if (y + height > LIMIT && y > TOP + 60) { fresh(); runningHead(`TYPE ${type}`); }
      text(`${item.number}.`, M, y + 11, SIZE, true);
      for (const o of ops) {
        if (o.l) text(o.l, o.x, y + 11 + o.at, SIZE);
        else text(o.s, o.x, y + 11 + o.at, SIZE, o.bold);
      }
      y += height + 4;
    }
  };
  const runningHead = (name) => {
    const label = [name, header.subject, header.className].filter(Boolean).join("   ");
    text(label, M, y + 8, 9.5, true, 0.3);
    line(M, y + 14, M + CONTENT, y + 14, 0.6, 0.6);
    y += 34;
  };

  const sheetHead = (title, note) => {
    heading();
    y += 10;
    text(title, M, y + 18, 20, true);
    y += 26;
    if (note) { for (const l of wrap(note, CONTENT, 10, false, lost)) { text(l, M, y + 10, 10, false, 0.3); y += 12.5; } }
    y += 8;
  };

  const key = ({ type, items }) => {
    begin("key", type, `Type ${type} answer key`);
    sheetHead(`TYPE ${type}: Answer key`, `Paper code ${doc.code}. For the teacher: do not hand this page out.`);
    const columns = 5, cell = CONTENT / columns, rowH = 27;
    items.forEach((item, i) => {
      const col = i % columns;
      if (col === 0 && i && y + rowH > LIMIT) { fresh(); runningHead(`TYPE ${type} ANSWER KEY`); }
      const x = M + col * cell;
      box(x, y, cell, rowH, 0.6, 0.6);
      text(`${item.number}`, x + 8, y + 18, 10, false, 0.35);
      text(item.answer, x + cell - 26, y + 19, 15, true);
      if (col === columns - 1 || i === items.length - 1) y += rowH;
    });
  };

  const sheet = () => {
    begin("sheet", "", "Marking sheet");
    const types = doc.papers.map((p) => p.type);
    sheetHead("Marking sheet", `Paper code ${doc.code}. The answer to each question in every type, as numbered on that paper. For the teacher: do not hand this page out.`);
    const qW = 40, tW = 44, rowH = 17, blockW = qW + types.length * tW, gap = 20;
    const count = doc.papers[0].items.length;
    const perBlock = Math.max(5, Math.floor((LIMIT - y - rowH) / rowH));
    let n = 0;
    while (n < count) {
      const start = y;
      for (let b = 0; b < 2 && n < count; b++) {
        const x = M + b * (blockW + gap);
        box(x, start, blockW, rowH, 0.6, 0.6, 0.9);
        text("No.", x + 6, start + 12, 9.5, true);
        types.forEach((t, c) => text(`Type ${t}`, x + qW + c * tW + 6, start + 12, 9.5, true));
        for (let r = 0; r < perBlock && n < count; r++, n++) {
          const top = start + rowH * (r + 1);
          box(x, top, blockW, rowH, 0.5, 0.7);
          text(`${n + 1}`, x + 6, top + 12, 10, false, 0.2);
          doc.papers.forEach((p, c) => text(p.items[n].answer, x + qW + c * tW + 14, top + 12.5, 11.5, true));
        }
      }
      if (n < count) { fresh(); runningHead("MARKING SHEET"); }
    }
  };

  for (const p of doc.papers) paper(p);
  for (const p of doc.papers) key(p);
  sheet();

  // Footers, once each section's pages are known: its page number, "Turn over", and the credit.
  sections.forEach((s, i) => {
    const end = i + 1 < sections.length ? sections[i + 1].from : pages.length;
    for (let p = s.from; p < end; p++) {
      page = pages[p];
      const n = p - s.from + 1, of = end - s.from;
      const label = `${s.label}, page ${n} of ${of}`;
      line(M, PAGE.height - 52, M + CONTENT, PAGE.height - 52, 0.6, 0.6);
      text(label, M, PAGE.height - 38, 9, false, 0.25);
      if (n < of && s.kind === "paper") { const t = "Turn over"; text(t, M + CONTENT - width(t, 10, true), PAGE.height - 38, 10, true); }
      text(CREDIT, (PAGE.width - width(encode(CREDIT), 7.5, false)) / 2, PAGE.height - 24, 7.5, false, 0.4);
    }
  });
  return { pages, lost: [...lost] };
}

/* ---- PDF ---- */

const num = (n) => (Math.round(n * 100) / 100).toString();
const str = (enc) => `(${[...enc].map((ch) => { const c = ch.charCodeAt(0); return c > 126 || c < 32 ? `\\${c.toString(8).padStart(3, "0")}` : /[\\()]/.test(ch) ? `\\${ch}` : ch; }).join("")})`;

/** Pages from `layout()` to the bytes of a PDF. */
export function buildPdf(pages, title = "Exam papers") {
  const H = PAGE.height;
  const objects = ["<< /Type /Catalog /Pages 2 0 R >>", "", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"];
  const kids = [];
  pages.forEach((p, i) => {
    const out = [];
    for (const op of p.ops) {
      if (op.k === "t") {
        if (op.enc) out.push(`BT /${op.bold ? "F2" : "F1"} ${num(op.size)} Tf ${num(op.gray)} g ${num(op.x)} ${num(H - op.y)} Td ${str(op.enc)} Tj ET`);
      } else if (op.k === "l") {
        out.push(`${num(op.gray)} G ${num(op.w)} w ${num(op.x1)} ${num(H - op.y1)} m ${num(op.x2)} ${num(H - op.y2)} l S`);
      } else if (op.fill !== null) {
        out.push(`${num(op.fill)} g ${num(op.x)} ${num(H - op.y - op.h)} ${num(op.w)} ${num(op.h)} re f ${num(op.gray)} G ${num(op.stroke)} w ${num(op.x)} ${num(H - op.y - op.h)} ${num(op.w)} ${num(op.h)} re S`);
      } else {
        out.push(`${num(op.gray)} G ${num(op.stroke)} w ${num(op.x)} ${num(H - op.y - op.h)} ${num(op.w)} ${num(op.h)} re S`);
      }
    }
    const body = out.join("\n");
    objects.push(`<< /Length ${body.length} >>\nstream\n${body}\nendstream`);
    objects.push(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${num(PAGE.width)} ${num(H)}] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents ${5 + 2 * i} 0 R >>`);
    kids.push(`${6 + 2 * i} 0 R`);
  });
  objects[1] = `<< /Type /Pages /Kids [${kids.join(" ")}] /Count ${pages.length} >>`;
  let file = "%PDF-1.4\n";
  const offsets = objects.map((o, i) => { const at = file.length; file += `${i + 1} 0 obj\n${o}\nendobj\n`; return at; });
  const xref = file.length;
  file += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n${offsets.map((o) => `${String(o).padStart(10, "0")} 00000 n \n`).join("")}trailer\n<< /Size ${objects.length + 1} /Root 1 0 R /Info << /Title ${str(encode(title))} /Producer (classnode.co) >> >>\nstartxref\n${xref}\n%%EOF\n`;
  return Uint8Array.from(file, (ch) => ch.charCodeAt(0));
}

/* ---- Print ---- */

/** Puts the pages in `root` as A4 sheets, one `div` each, lines placed where `layout()` put them. Styles are set through the
    browser's own style object, never as markup, so a strict Content-Security-Policy allows it. */
export function draw(pages, root, doc = document) {
  root.textContent = "";
  for (const p of pages) {
    const sheet = doc.createElement("div");
    sheet.className = "sp-sheet";
    for (const op of p.ops) {
      const el = doc.createElement("span");
      if (op.k === "t") {
        el.className = op.bold ? "sp-t sp-b" : "sp-t";
        el.textContent = op.text;
        Object.assign(el.style, { left: `${op.x}pt`, top: `${op.y - op.size * 0.85}pt`, fontSize: `${op.size}pt`, color: `rgb(${Math.round(op.gray * 255)},${Math.round(op.gray * 255)},${Math.round(op.gray * 255)})` });
      } else if (op.k === "l") {
        el.className = "sp-l";
        const g = Math.round(op.gray * 255);
        Object.assign(el.style, { left: `${Math.min(op.x1, op.x2)}pt`, top: `${op.y1 - op.w / 2}pt`, width: `${Math.abs(op.x2 - op.x1)}pt`, height: `${op.w}pt`, background: `rgb(${g},${g},${g})` });
      } else {
        el.className = "sp-r";
        const g = Math.round(op.gray * 255);
        Object.assign(el.style, { left: `${op.x}pt`, top: `${op.y}pt`, width: `${op.w}pt`, height: `${op.h}pt`, border: `${op.stroke}pt solid rgb(${g},${g},${g})`, background: op.fill === null ? "none" : `rgb(${Math.round(op.fill * 255)},${Math.round(op.fill * 255)},${Math.round(op.fill * 255)})` });
      }
      sheet.append(el);
    }
    root.append(sheet);
  }
}
