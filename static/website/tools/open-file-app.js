/* Opens an Excel (.xlsx) or Word (.docx) file in the browser with a small zip reader (DecompressionStream),
   no library. Loaded only when such a file is chosen. */

const ENTITY = /&(#x[0-9a-f]+|#\d+|lt|gt|amp|quot|apos);/gi;
const NAMED = { lt: "<", gt: ">", amp: "&", quot: '"', apos: "'" };

export function decode(text) {
  return text.replace(ENTITY, (m, e) => {
    if (e[0] !== "#") return NAMED[e.toLowerCase()];
    const code = e[1].toLowerCase() === "x" ? parseInt(e.slice(2), 16) : parseInt(e.slice(1), 10);
    return code > 0 && code <= 0x10ffff ? String.fromCodePoint(code) : "";
  });
}

export function attr(attrs, name) {
  const found = new RegExp(`(?:^|\\s)${name}="([^"]*)"`).exec(attrs || "");
  return found ? decode(found[1]) : null;
}

/** Yields {open, attrs, self}, {close} and {text} for each piece of the document, in order. */
export function* tokens(xml) {
  const piece = /<(\/?)([\w:.-]+)([^>]*?)(\/?)>|([^<]+)/g;
  let m;
  while ((m = piece.exec(xml))) {
    if (m[5] !== undefined) yield { text: m[5] };
    else if (m[1]) yield { close: m[2] };
    else {
      yield { open: m[2], attrs: m[3], self: m[4] === "/" };
      if (m[4] === "/") yield { close: m[2] };
    }
  }
}

const MAX = 120 * 1024 * 1024;

async function inflate(bytes) {
  if (typeof DecompressionStream === "undefined") throw new Error("This browser cannot open Excel or Word files. Use a recent Chrome, or paste the scores instead.");
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("deflate-raw"));
  return new Uint8Array(await new Response(stream).arrayBuffer());
}

/** The files in a zip, as a Map from name to a function that returns its bytes. */
export function unzip(buffer) {
  const bytes = new Uint8Array(buffer);
  const view = new DataView(buffer);
  let end = -1;
  for (let i = bytes.length - 22; i >= Math.max(0, bytes.length - 65557); i--) {
    if (view.getUint32(i, true) === 0x06054b50) { end = i; break; }
  }
  if (end < 0) throw new Error("This is not a zip-based file (.xlsx or .docx).");
  const count = view.getUint16(end + 10, true);
  let at = view.getUint32(end + 16, true);
  const files = new Map();
  for (let n = 0; n < count; n++) {
    if (at + 46 > bytes.length || view.getUint32(at, true) !== 0x02014b50) throw new Error("This file looks damaged.");
    const flags = view.getUint16(at + 8, true), method = view.getUint16(at + 10, true);
    const packed = view.getUint32(at + 20, true), size = view.getUint32(at + 24, true);
    const nameLength = view.getUint16(at + 28, true), extra = view.getUint16(at + 30, true), comment = view.getUint16(at + 32, true);
    const local = view.getUint32(at + 42, true);
    const name = new TextDecoder().decode(bytes.subarray(at + 46, at + 46 + nameLength));
    files.set(name, async () => {
      if (flags & 1) throw new Error("This file is password protected. Remove the password and try again.");
      if (packed === 0xffffffff || size === 0xffffffff || size > MAX) throw new Error("This file is too large to open here.");
      const start = local + 30 + view.getUint16(local + 26, true) + view.getUint16(local + 28, true);
      const data = bytes.subarray(start, start + packed);
      if (method === 0) return data;
      if (method !== 8) throw new Error("This file uses a compression this page cannot read.");
      return inflate(data);
    });
    at += 46 + nameLength + extra + comment;
  }
  return files;
}

export async function textOf(files, name) {
  const read = files.get(name);
  return read ? new TextDecoder().decode(await read()) : null;
}

const column = (ref) => [...ref.replace(/\d+/g, "")].reduce((n, ch) => n * 26 + ch.charCodeAt(0) - 64, 0) - 1;

async function sharedStrings(files) {
  const xml = await textOf(files, "xl/sharedStrings.xml");
  const list = [];
  if (!xml) return list;
  let text = null, phonetic = 0, inT = false;
  for (const t of tokens(xml)) {
    if (t.open === "si") text = "";
    else if (t.open === "rPh") phonetic++;
    else if (t.close === "rPh") phonetic--;
    else if (t.open === "t") inT = true;
    else if (t.close === "t") inT = false;
    else if (t.close === "si") { list.push(text); text = null; }
    else if (t.text !== undefined && inT && !phonetic && text !== null) text += decode(t.text);
  }
  return list;
}

function readSheet(xml, shared) {
  const rows = [];
  let cell = null, field = "", row = -1;
  for (const t of tokens(xml)) {
    if (t.open === "row") row = attr(t.attrs, "r") ? +attr(t.attrs, "r") - 1 : row + 1;
    else if (t.open === "c") cell = { col: column(attr(t.attrs, "r") || "A"), type: attr(t.attrs, "t"), v: "", s: "" };
    else if (t.open === "v" || t.open === "t") field = t.open;
    else if (t.close === "v" || t.close === "t") field = "";
    else if (t.text !== undefined && cell && field) cell[field === "v" ? "v" : "s"] += decode(t.text);
    else if (t.close === "c" && cell) {
      let value = cell.v;
      if (cell.type === "s") value = shared[+cell.v] ?? "";
      else if (cell.type === "inlineStr") value = cell.s;
      else if (cell.type === "b") value = cell.v === "1" ? "TRUE" : "FALSE";
      else if (cell.type === "e") value = "";
      else if (cell.type !== "str" && cell.v !== "" && Number.isFinite(+cell.v)) value = String(+(+cell.v).toPrecision(12));
      (rows[row] ||= [])[cell.col] = value;
      cell = null;
    }
  }
  return Array.from(rows, (r) => Array.from(r || [], (c) => c ?? ""));
}

/** [{name, rows}] for each visible sheet. */
export async function readXlsx(buffer) {
  const files = unzip(buffer);
  const book = await textOf(files, "xl/workbook.xml");
  if (!book) throw new Error("This does not look like an Excel (.xlsx) file.");
  const rels = {};
  for (const t of tokens((await textOf(files, "xl/_rels/workbook.xml.rels")) || "")) {
    if (t.open === "Relationship") rels[attr(t.attrs, "Id")] = attr(t.attrs, "Target");
  }
  const found = [];
  for (const t of tokens(book)) {
    if (t.open === "sheet") found.push({ name: attr(t.attrs, "name"), target: rels[attr(t.attrs, "r:id")], hidden: /hidden/i.test(attr(t.attrs, "state") || "") });
  }
  const shared = await sharedStrings(files);
  const sheets = [];
  for (const s of found.filter((f) => !f.hidden || found.every((x) => x.hidden))) {
    if (!s.target) continue;
    const xml = await textOf(files, s.target.startsWith("/") ? s.target.slice(1) : `xl/${s.target}`);
    if (xml) sheets.push({ name: s.name, rows: readSheet(xml, shared) });
  }
  if (!sheets.length) throw new Error("No sheet with scores was found in this file.");
  return sheets;
}

const clean = (s) => s.replace(/\s+/g, " ").trim();

/** {rows} from the largest table, or {lines} when the document has none. */
export async function readDocx(buffer) {
  const xml = await textOf(unzip(buffer), "word/document.xml");
  if (!xml) throw new Error("This does not look like a Word (.docx) file.");
  const tables = [], lines = [], stack = [];
  let line = "", inText = false;
  for (const t of tokens(xml)) {
    const top = stack[stack.length - 1];
    if (t.open === "w:tbl") stack.push({ rows: [], row: null, cell: null, span: 1 });
    else if (t.open === "w:tr" && top) top.row = [];
    else if (t.open === "w:tc" && top) { top.cell = ""; top.span = 1; }
    else if (t.open === "w:gridSpan" && top && top.cell !== null) top.span = +attr(t.attrs, "w:val") || 1;
    else if (t.open === "w:t") inText = true;
    else if (t.close === "w:t") inText = false;
    else if ((t.open === "w:tab" || t.open === "w:br") && !(t.attrs || "").trim()) { if (top && top.cell !== null) top.cell += " "; else line += "\t"; }
    else if (t.text !== undefined && inText) { if (top && top.cell !== null) top.cell += decode(t.text); else if (!top) line += decode(t.text); }
    else if (t.close === "w:p") { if (top && top.cell !== null) top.cell += " "; else if (!top) { if (line.trim()) lines.push(line.replace(/\t+$/, "")); line = ""; } }
    else if (t.close === "w:tc" && top) { top.row.push(clean(top.cell), ...Array(top.span - 1).fill("")); top.cell = null; }
    else if (t.close === "w:tr" && top) { top.rows.push(top.row); top.row = null; }
    else if (t.close === "w:tbl") {
      const done = stack.pop();
      if (stack.length) stack[stack.length - 1].cell += " " + done.rows.flat().join(" ");
      else tables.push(done.rows);
    }
  }
  const size = (rows) => rows.flat().filter(Boolean).length;
  const best = tables.sort((a, b) => size(b) - size(a))[0];
  return best && size(best) ? { rows: best } : { lines };
}

/* ---- The exam paper shuffler's reader (static/website/tools/shuffler): a Word file as the lines a teacher sees ---- */

const ROMAN = [[1000, "m"], [900, "cm"], [500, "d"], [400, "cd"], [100, "c"], [90, "xc"], [50, "l"], [40, "xl"], [10, "x"], [9, "ix"], [5, "v"], [4, "iv"], [1, "i"]];
const roman = (n) => ROMAN.reduce((s, [v, r]) => { while (n >= v) { s += r; n -= v; } return s; }, "");
const letters = (n) => { let s = ""; for (; n > 0; n = Math.floor((n - 1) / 26)) s = String.fromCharCode(97 + ((n - 1) % 26)) + s; return s; };

/** One counter's number written the way its list says: 1, a, A, i or I. */
function numberAs(format, n) {
  if (format === "lowerLetter") return letters(n);
  if (format === "upperLetter") return letters(n).toUpperCase();
  if (format === "lowerRoman") return roman(n);
  if (format === "upperRoman") return roman(n).toUpperCase();
  return String(n);
}

/** The numbered lists of word/numbering.xml: for each list id and level, its format, pattern and first number. */
async function readNumbering(files) {
  const xml = await textOf(files, "word/numbering.xml");
  const abstracts = {}, nums = {};
  if (!xml) return { abstracts, nums };
  let abstract = null, level = null, num = null;
  for (const t of tokens(xml)) {
    if (t.open === "w:abstractNum") abstract = abstracts[attr(t.attrs, "w:abstractNumId")] = {};
    else if (t.close === "w:abstractNum") abstract = null;
    else if (t.open === "w:lvl" && abstract) level = abstract[attr(t.attrs, "w:ilvl")] = { format: "decimal", text: "%1.", start: 1 };
    else if (t.open === "w:numFmt" && level) level.format = attr(t.attrs, "w:val");
    else if (t.open === "w:lvlText" && level) level.text = attr(t.attrs, "w:val") ?? "";
    else if (t.open === "w:start" && level) level.start = +attr(t.attrs, "w:val") || 1;
    else if (t.close === "w:lvl") level = null;
    else if (t.open === "w:num") num = nums[attr(t.attrs, "w:numId")] = { abstract: null };
    else if (t.open === "w:abstractNumId" && num) num.abstract = attr(t.attrs, "w:val");
    else if (t.close === "w:num") num = null;
  }
  return { abstracts, nums };
}

/** Paragraph styles that carry a list (Word's "List Number"): style id to {id, level}. */
async function readStyleLists(files) {
  const xml = await textOf(files, "word/styles.xml");
  const styles = {};
  if (!xml) return styles;
  let style = null;
  for (const t of tokens(xml)) {
    if (t.open === "w:style") style = { id: attr(t.attrs, "w:styleId"), num: null, level: "0" };
    else if (t.open === "w:numId" && style) style.num = attr(t.attrs, "w:val");
    else if (t.open === "w:ilvl" && style) style.level = attr(t.attrs, "w:val") || "0";
    else if (t.close === "w:style" && style) { if (style.num && style.num !== "0") styles[style.id] = { id: style.num, level: style.level }; style = null; }
  }
  return styles;
}

const PICTURE_MARK = "\uE000", EQUATION_MARK = "\uE001"; // shuffler/parse.js's PICTURE and EQUATION

/**
 * The paragraphs of a Word file, in order, as lines of text: `{lines}`. A line break inside a paragraph is a new line.
 * Automatic numbering (1. 2. 3., a) b) c) and so on) is written out, because Word keeps it outside the text.
 * A picture or drawing leaves a mark (\uE000) and a Word equation its plain text then a mark (\uE001): the questions page
 * reads them as "this question had a picture" and "check this equation". Text in tables and boxes is read like any other.
 */
export async function readDocxLines(buffer) {
  const files = unzip(buffer);
  const xml = await textOf(files, "word/document.xml");
  if (!xml) throw new Error("This does not look like a Word (.docx) file.");
  const { abstracts, nums } = await readNumbering(files);
  const styleLists = await readStyleLists(files);
  const counters = {};
  const lines = [];
  const stack = []; // paragraphs, because a text box holds paragraphs inside a paragraph
  let inText = false, math = 0, mathStack = [];
  const push = (s) => { if (stack.length) stack[stack.length - 1].text += s; };
  const finish = () => {
    const para = stack.pop();
    if (!para) return;
    let label = "";
    if (!para.num && para.style && styleLists[para.style]) para.num = styleLists[para.style];
    const list = para.num && nums[para.num.id] && abstracts[nums[para.num.id].abstract];
    const level = list && list[para.num.level];
    if (level && level.format !== "bullet" && level.format !== "none") {
      const key = para.num.id, depth = +para.num.level;
      const have = (counters[key] ||= []);
      have[depth] = have[depth] === undefined ? level.start : have[depth] + 1;
      have.length = depth + 1;
      label = level.text.replace(/%(\d)/g, (m, k) => {
        const at = +k - 1, there = list[at];
        return numberAs(there ? there.format : "decimal", have[at] ?? (there ? there.start : 1));
      });
    }
    const text = (label ? `${label} ` : "") + para.text;
    for (const line of text.split("\n")) lines.push(line.replace(/[ \t]+$/, ""));
  };
  for (const t of tokens(xml)) {
    const para = stack[stack.length - 1];
    if (t.open === "w:p") stack.push({ text: "", num: null });
    else if (!para) continue;
    else if (t.open === "w:pStyle") para.style = attr(t.attrs, "w:val");
    else if (t.open === "w:numId") { if (attr(t.attrs, "w:val") !== "0") para.num = { id: attr(t.attrs, "w:val"), level: para.num ? para.num.level : "0" }; }
    else if (t.open === "w:ilvl") para.num = { id: para.num ? para.num.id : null, level: attr(t.attrs, "w:val") || "0" };
    else if (t.open === "w:drawing" || t.open === "w:pict" || t.open === "w:object") push(PICTURE_MARK);
    else if (t.open === "m:oMath") { math++; mathStack = []; }
    else if (t.close === "m:oMath") { if (!--math) push(EQUATION_MARK); }
    else if (math && t.open) {
      if (t.open === "m:t") { inText = true; continue; }
      mathStack.push(t.open);
      if (t.open === "m:rad") push("\u221a");
      else if (t.open === "m:e" && mathStack.includes("m:rad")) push("(");
      else if (t.open === "m:num" || t.open === "m:den") push("(");
      else if (t.open === "m:sup") push("^(");
      else if (t.open === "m:sub") push("_(");
    } else if (math && t.close) {
      if (t.close === "m:t") { inText = false; continue; }
      if (t.close === "m:e" && mathStack.includes("m:rad")) push(")");
      else if (t.close === "m:num") push(")/");
      else if (t.close === "m:den" || t.close === "m:sup" || t.close === "m:sub") push(")");
      mathStack.pop();
    }
    else if (t.open === "w:t") inText = true;
    else if (t.close === "w:t") inText = false;
    else if (t.open === "w:tab") push("\t");
    else if (t.open === "w:br" && !/w:type="(?:page|column)"/.test(t.attrs || "")) push("\n");
    else if (t.text !== undefined && inText) push(decode(t.text));
    else if (t.close === "w:p") finish();
  }
  while (stack.length) finish();
  // "(1)/(2)" and "x^(2)" are what the equation reader writes; plain "1/2" and "x^2" are what a person types.
  return { lines: lines.map((l) => l.replace(/\((\w{1,4})\)\/\((\w{1,4})\)/g, "$1/$2").replace(/([\^_])\((\w{1,3})\)/g, "$1$2")) };
}
