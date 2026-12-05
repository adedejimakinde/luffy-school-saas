/* The exam paper shuffler's files (static/website/tools/shuffler): reading a real .docx with and without a picture,
   and writing the PDF and the Word file read back. The sample .docx files are tests/fixtures/tools/, made by make_fixtures.py. */

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { describe, test } from "node:test";
import { fileURLToPath } from "node:url";

import { textOf, tokens, unzip, readDocxLines } from "../../static/website/tools/open-file-app.js";
import { zip } from "../../static/website/tools/download-xlsx-app.js";
import { buildDocx } from "../../static/website/tools/shuffler/docx-app.js";
import { makePapers } from "../../static/website/tools/shuffler/options-app.js";
import { PAGE, buildPdf, encode, layout, width, wrap } from "../../static/website/tools/shuffler/output-app.js";
import { parseQuestions, problemsOf } from "../../static/website/tools/shuffler/parse.js";
import { SAMPLE } from "../../static/website/tools/shuffler/sample-app.js";

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const buffer = (name) => { const b = readFileSync(join(ROOT, "tests/fixtures/tools", name)); return b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength); };

const HEADER = { school: "Crestfield Demo College", subject: "Mathematics", className: "JSS 2", term: "First Term", session: "2026/2027", time: "1 hour 30 minutes", instructions: "Answer all questions. Choose the correct option." };

function papersOf(text, options = {}) {
  const questions = parseQuestions(text).questions.map((q, i) => ({ ...q, id: i + 1 }));
  const papers = makePapers(questions, { code: "K7M2QX", versions: 3, ...options });
  return { questions, papers, doc: { header: HEADER, code: papers.code, papers: papers.versions } };
}

describe("a Word file of questions, with automatic numbering", () => {
  test("the numbers Word keeps outside the text are written out, and the lines break where the file does", async () => {
    const { lines } = await readDocxLines(buffer("questions.docx"));
    assert.equal(lines[0], "Crestfield Demo College, JSS 2 Mathematics");
    assert.deepEqual(lines.slice(1, 8), ["1. Simplify 3x + 5x.", "A. 15x", "B. 8x", "C. 8x^2", "D. 35x", "Answer: B", "2. What is the value of 3 × 4 + 6?"]);
    assert.deepEqual(lines.slice(8, 13), ["a) 18", "b) 30", "c) 72", "d) 42", "Answer: A"], "options split by line breaks inside one paragraph");
    assert.ok(lines.includes("5. Express 0.75 as a fraction in its simplest form."));
  });

  test("five questions come out with their answers and nothing flagged; the heading line is left out", async () => {
    const { lines } = await readDocxLines(buffer("questions.docx"));
    const { questions, skipped } = parseQuestions(lines.join("\n"));
    assert.deepEqual(skipped, ["Crestfield Demo College, JSS 2 Mathematics"]);
    assert.equal(questions.length, 5);
    assert.deepEqual(questions.map((q) => q.answer), [1, 0, 2, 3, 1]);
    assert.deepEqual(questions.map((q) => q.picture), [false, false, false, false, false]);
    for (const q of questions) assert.deepEqual(problemsOf(q), []);
    assert.equal(questions[3].options[3].text, "All of the above");
  });
});

describe("the same file with a picture in question 3", () => {
  test("the picture is noticed, belongs to question 3, and is a warning, not an error", async () => {
    const { lines } = await readDocxLines(buffer("questions-with-picture.docx"));
    const { questions } = parseQuestions(lines.join("\n"));
    assert.equal(questions.length, 5);
    assert.deepEqual(questions.map((q) => q.picture), [false, false, true, false, false]);
    assert.deepEqual(problemsOf(questions[2]), ["picture"]);
    assert.equal(questions[2].stem, "Look at the triangle. What is the size of angle x?", "the mark is not left in the text");
    assert.deepEqual(questions.map((q) => q.answer), [1, 0, 2, 3, 1]);
  });

  test("a file with no picture is never said to have one", async () => {
    const { lines } = await readDocxLines(buffer("questions.docx"));
    assert.equal(lines.some((l) => /[\uE000\uE001]/.test(l)), false);
  });

  test("the calculator's own score files still read as before", async () => {
    const { lines } = await readDocxLines(buffer("scores-no-table.docx"));
    assert.equal(lines[0], "JSS 2A Mathematics");
  });
});

describe("the A4 layout", () => {
  const { doc, questions } = papersOf(SAMPLE);
  const { pages, lost } = layout(doc);
  const texts = (page) => page.ops.filter((o) => o.k === "t");

  test("papers first, then the answer keys, then the marking sheet", () => {
    assert.deepEqual(pages.map((p) => `${p.kind}${p.type ? ` ${p.type}` : ""}`).filter((x, i, a) => x !== a[i - 1]), ["paper A", "paper B", "paper C", "key A", "key B", "key C", "sheet"]);
  });

  test("every page is A4, nothing runs off it, and every line is where a printer can reach", () => {
    for (const p of pages) for (const op of texts(p)) {
      const w = width(op.enc, op.size, op.bold);
      assert.ok(op.x >= 40 && op.x + w <= PAGE.width - 40 + 0.5, `${op.text} at ${op.x} wide ${w}`);
      assert.ok(op.y > 20 && op.y < PAGE.height - 10, `${op.text} at y ${op.y}`);
    }
  });

  test("every page has its footer: the type, the page number and the credit; 'Turn over' on every page of a paper but the last", () => {
    for (const p of pages) {
      const all = texts(p).map((o) => o.text);
      assert.ok(all.includes("Made with the free exam paper shuffler at www.classnode.co"));
      assert.ok(all.some((t) => /^(Type [A-D]|Marking sheet)(?: answer key)?, page \d+ of \d+$/.test(t)), all.join("|"));
    }
    const papers = pages.filter((p) => p.kind === "paper");
    for (const type of ["A", "B", "C"]) {
      const mine = papers.filter((p) => p.type === type);
      mine.forEach((p, i) => assert.equal(texts(p).some((o) => o.text === "Turn over"), i < mine.length - 1, `Type ${type} page ${i + 1}`));
    }
  });

  test("a short paper fits on one page and has no 'Turn over'; the sample's ten questions spill one onto a second page", () => {
    const short = papersOf(SAMPLE.split("\n\n").slice(0, 5).join("\n\n"), { versions: 2 });
    assert.equal(layout(short.doc).pages.filter((p) => p.kind === "paper").length, 2, "one page for each of two types");
    assert.equal(layout(short.doc).pages.some((p) => texts(p).some((o) => o.text === "Turn over")), false);
    assert.equal(pages.filter((p) => p.kind === "paper").length, 6, "two pages for each of three types");
  });

  test("the page has the school, subject and class, term and session, time, TYPE in large letters, instructions and the questions", () => {
    const first = texts(pages[0]);
    const find = (t) => first.find((o) => o.text === t);
    assert.ok(find("Crestfield Demo College"));
    assert.ok(find("Mathematics, JSS 2"));
    assert.ok(find("First Term, 2026/2027"));
    assert.ok(find("Time allowed: 1 hour 30 minutes"));
    assert.ok(find("TYPE A").size >= 36);
    assert.ok(first.some((o) => o.text === "Instructions: "));
    assert.ok(first.some((o) => o.text === "Answer all questions. Choose the correct option."));
  });

  test("options are in two columns when they are short, and one under another when they are not", () => {
    const short = papersOf("1. Pick\nA. 3\nB. 4\nC. 5\nD. 6\nAnswer: A\n2. Pick a long one\nA. This option is a long sentence that cannot fit in half of the line at all\nB. Another quite long option that goes on and on and on for a while\nAnswer: B");
    const { pages: p } = layout({ ...short.doc, papers: short.doc.papers.slice(0, 1) });
    const ts = p[0].ops.filter((o) => o.k === "t");
    const letters = (n) => ts.filter((o) => /^[A-D]\.$/.test(o.text));
    const xs = [...new Set(letters().map((o) => Math.round(o.x)))];
    assert.equal(xs.length, 2, `columns at ${xs}`);
    const rows = new Set(letters().map((o) => o.y));
    assert.ok(rows.size >= 4);
  });

  test("a question is never split between two pages, and a long paper numbers its pages", () => {
    const text = Array.from({ length: 60 }, (_, i) => `${i + 1}. Question number ${i + 1} with some words to fill a line?\nA. one\nB. two\nC. three\nD. four\nAnswer: B`).join("\n");
    const long = papersOf(text, { versions: 2 });
    const out = layout(long.doc);
    const mine = out.pages.filter((p) => p.kind === "paper" && p.type === "A");
    assert.ok(mine.length >= 3);
    mine.forEach((p, i) => assert.ok(p.ops.some((o) => o.text === `Type A, page ${i + 1} of ${mine.length}`)));
    for (const p of mine) {
      // Each question's number, stem and four options are all on the page that has its number.
      for (const op of p.ops.filter((o) => o.k === "t" && /^\d+\.$/.test(o.text))) {
        const after = p.ops.filter((o) => o.k === "t" && o.y > op.y && o.y < op.y + 60 && /^[A-D]\.$/.test(o.text));
        assert.equal(after.length, 4, `question ${op.text} on one page`);
      }
    }
    const shown = mine.flatMap((p) => p.ops.filter((o) => o.k === "t" && /^\d+\.$/.test(o.text)).map((o) => +o.text.slice(0, -1)));
    assert.deepEqual(shown, Array.from({ length: 60 }, (_, i) => i + 1));
  });

  test("the answer key page shows number and letter for every question, and the marking sheet every type side by side", () => {
    const key = pages.find((p) => p.kind === "key" && p.type === "B");
    const v = doc.papers[1];
    const letters = texts(key).filter((o) => o.bold && /^[A-D]$/.test(o.text)).map((o) => o.text);
    assert.deepEqual(letters, v.items.map((i) => i.answer));
    const sheet = pages.find((p) => p.kind === "sheet");
    assert.ok(texts(sheet).some((o) => o.text === "Type C"));
    const cells = texts(sheet).filter((o) => /^[A-D]$/.test(o.text) && o.bold).map((o) => o.text);
    assert.deepEqual(cells, v.items.map((_, n) => doc.papers.map((p) => p.items[n].answer)).flat());
    assert.ok(texts(sheet).some((o) => /Paper code K7M2QX/.test(o.text)));
  });

  test("signs the PDF fonts lack are written in words and reported, everything else passes through", () => {
    assert.equal(encode("√9 ≤ x² × ½"), "sqrt9 <= x² × ½");
    const lostSet = new Set();
    encode("√ π ọ é", lostSet);
    assert.deepEqual([...lostSet].sort(), ["π", "√"].sort());
    assert.equal(encode("ọ"), "o", "dot-below letters lose the dot");
    const root = papersOf("1. Find √49.\nA. 6\nB. 7\nAnswer: B");
    assert.deepEqual(layout(root.doc).lost, ["√"]);
    assert.deepEqual(lost, []);
  });

  test("wrapping breaks at words, never loses one, and breaks a word too long for the line", () => {
    const lines = wrap("one two three four five six seven eight nine ten eleven twelve", 80, 11, false);
    assert.equal(lines.map((l) => l.text).join(" "), "one two three four five six seven eight nine ten eleven twelve");
    for (const l of lines) assert.ok(width(l.enc, 11, false) <= 80);
    const long = wrap("Supercalifragilisticexpialidocious", 60, 11, false);
    assert.ok(long.length > 1);
    assert.equal(long.map((l) => l.text).join(""), "Supercalifragilisticexpialidocious");
  });
});

describe("the PDF", () => {
  const { doc } = papersOf(SAMPLE, { versions: 4 });
  const { pages } = layout(doc);
  const bytes = buildPdf(pages, "Exam papers");
  const text = Buffer.from(bytes).toString("latin1");

  test("is a PDF whose cross-reference table points at its objects", () => {
    assert.ok(text.startsWith("%PDF-1.4"));
    assert.ok(text.trimEnd().endsWith("%%EOF"));
    const start = +/startxref\n(\d+)/.exec(text)[1];
    assert.equal(text.slice(start, start + 4), "xref");
    const offsets = [...text.slice(start).matchAll(/(\d{10}) 00000 n /g)].map((m) => +m[1]);
    offsets.forEach((o, i) => assert.equal(text.slice(o, o + String(i + 1).length + 6), `${i + 1} 0 obj`));
    assert.equal(+/\/Count (\d+)/.exec(text)[1], pages.length);
    assert.equal(pages.filter((p) => p.kind === "key").length, 4);
    assert.equal(pages.filter((p) => p.kind === "sheet").length, 1);
  });

  test("has every stem and option of every type in its text", () => {
    // The strings drawn, with PDF's own escapes undone, and spaces dropped so a wrapped line still matches.
    const drawn = [...text.matchAll(/\(((?:[^\\()]|\\[0-7]{3}|\\.)*)\) Tj/g)]
      .map((m) => m[1].replace(/\\([0-7]{3})/g, (_, o) => String.fromCharCode(parseInt(o, 8))).replace(/\\(.)/g, "$1")).join("").replace(/\s+/g, "");
    for (const v of doc.papers) for (const item of v.items) {
      assert.ok(drawn.includes(encode(item.stem).replace(/\s+/g, "")), item.stem);
      for (const o of item.options) assert.ok(drawn.includes(encode(o.text).replace(/\s+/g, "")), o.text);
    }
  });

  test("each stream is as long as it says", () => {
    for (const m of text.matchAll(/\/Length (\d+) >>\nstream\n([\s\S]*?)\nendstream/g)) assert.equal(m[2].length, +m[1]);
  });
});

describe("the Word file", () => {
  const { doc } = papersOf(SAMPLE, { versions: 3 });
  const bytes = buildDocx(doc, zip);

  /** Every tag opened is closed, in order: the file is well-formed. */
  function wellFormed(xml) {
    const stack = [];
    for (const t of tokens(xml.replace(/^<\?xml[^>]*\?>/, ""))) {
      if (t.open) stack.push(t.open);
      else if (t.close) assert.equal(stack.pop(), t.close);
    }
    assert.deepEqual(stack, []);
  }

  test("is a zip of well-formed parts, with a footer for each section", async () => {
    const files = unzip(bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength));
    assert.deepEqual([...files.keys()].sort(), ["[Content_Types].xml", "_rels/.rels", "word/_rels/document.xml.rels", "word/document.xml", "word/footer1.xml", "word/footer2.xml", "word/footer3.xml", "word/footer4.xml", "word/footer5.xml", "word/footer6.xml", "word/footer7.xml", "word/styles.xml"].sort());
    for (const name of files.keys()) wellFormed(await textOf(files, name));
    const document = await textOf(files, "word/document.xml");
    assert.equal(document.match(/<w:sectPr>/g).length, 7, "three papers, three keys, the marking sheet");
    assert.equal(document.match(/<w:footerReference /g).length, 7);
    const footer = await textOf(files, "word/footer1.xml");
    assert.match(footer, /Type A, page /);
    assert.match(footer, /Made with the free exam paper shuffler at www\.classnode\.co/);
    assert.match(footer, /instrText[^>]*> PAGE /);
  });

  test("has every stem, every option, every key and the code, and the type in large letters", async () => {
    const files = unzip(bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength));
    const document = await textOf(files, "word/document.xml");
    const body = [...document.matchAll(/<w:t[^>]*>([^<]*)<\/w:t>/g)].map((m) => m[1]).join("\n").replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">");
    for (const v of doc.papers) {
      assert.ok(body.includes(`TYPE ${v.type}`));
      assert.ok(body.includes(`TYPE ${v.type}: Answer key`));
      for (const item of v.items) { assert.ok(body.includes(item.stem), item.stem); for (const o of item.options) assert.ok(body.includes(o.text), o.text); }
    }
    assert.ok(body.includes("Crestfield Demo College"));
    assert.ok(body.includes("Time allowed: 1 hour 30 minutes"));
    assert.ok(body.includes("Paper code K7M2QX"));
    assert.match(document, /<w:sz w:val="84"\/>/);
    assert.match(document, /<w:tblHeader\/>/);
  });

  test("escapes text, so a question with & and < in it still opens", async () => {
    const tricky = papersOf("1. Is 3 < 5 & 5 > 3?\nA. Yes & no\nB. <b>No</b>\nAnswer: A");
    const out = buildDocx(tricky.doc, zip);
    const files = unzip(out.buffer.slice(out.byteOffset, out.byteOffset + out.byteLength));
    const xml = await textOf(files, "word/document.xml");
    wellFormed(xml);
    assert.ok(xml.includes("Is 3 &lt; 5 &amp; 5 &gt; 3?"));
  });
});
