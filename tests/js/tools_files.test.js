/* Reading a real .xlsx, .docx and typed PDF, and writing an .xlsx and a PDF (static/website/tools/*).
   The sample sheets are tests/fixtures/tools/, made by make_fixtures.py. Every name in them is made up. */

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { describe, test } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";

import { buildResults, fileName, tableOf, UNIT } from "../../static/website/tools/calc.js";
import { buildPdf, plain, wrap } from "../../static/website/tools/download-pdf-app.js";
import { readPdf, rowsFromItems } from "../../static/website/tools/open-pdf-app.js";
import { parsePaste } from "../../static/website/tools/parse.js";
import { findTable, guessMode, guessRoles, guessScale } from "../../static/website/tools/table.js";
import { readDocx, readXlsx } from "../../static/website/tools/open-file-app.js";
import { buildXlsx, zip } from "../../static/website/tools/download-xlsx-app.js";

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const buffer = (name) => { const b = readFileSync(join(ROOT, "tests/fixtures/tools", name)); return b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength); };
const PDFJS = {
  lib: pathToFileURL(join(ROOT, "static/website/tools/pdfjs/pdf.min.mjs")).href,
  worker: pathToFileURL(join(ROOT, "static/website/tools/pdfjs/pdf.worker.min.mjs")).href,
};

/** What the page does after reading: find the table, guess, and work the results out. */
function calculate(rows, name = "") {
  const table = findTable(rows);
  const roles = guessRoles(table);
  const options = { mode: guessMode(table, roles), scale: guessScale(name, table.headers, table.titles) };
  return { table, roles, options, results: buildResults(table, roles, options) };
}

const EXPECTED = [
  ["Damilola Ojo", "1st", 94], ["Ọlámidé Adéyẹmí", "2nd=", 89], ["Chinedu Okafor", "2nd=", 89], ["Zainab Bello", "2nd=", 89],
  ["Emeka Nwosu", "5th", 69], ["Ngozi Eze", "6th", 40], ["Funke Balogun", "", null], ["Ibrahim Musa", "", null],
];

function check(results, { unicode = true } = {}) {
  const got = results.students.map((s) => [s.name, s.position, s.total == null ? null : s.total / UNIT]);
  const want = EXPECTED.map(([n, p, t]) => [!unicode && n.startsWith("Ọ") ? "Olamide Adeyemi" : n, p, t]);
  // 89 is shared three ways, so the next student is 5th; incomplete students keep the order they came in.
  assert.deepEqual(got.map(([n, p, t]) => [n, p, t]), want.map(([n, p, t]) => [n, p, t]));
}

describe("a .xlsx with a title row, an S/N column and two sheets", () => {
  test("both sheets are found, with their names, and the shared strings read", async () => {
    const sheets = await readXlsx(buffer("scores.xlsx"));
    assert.deepEqual(sheets.map((s) => s.name), ["JSS 2A Maths", "JSS 2B Maths"]);
    assert.equal(sheets[0].rows[0][0], "Crestfield Demo College, JSS 2A Mathematics, First Term");
    assert.deepEqual(sheets[0].rows[2].slice(0, 4), ["S/N", "Student Name", "Admission No", "CA 1"]);
    assert.equal(sheets[0].rows[3][1], "Damilola Ojo");
    assert.equal(sheets[0].rows[3][3], "19");
    assert.equal(sheets[1].rows[2][1], "Tunde Alabi");
  });

  test("the first sheet gives positions, ties, ABS and a blank as Incomplete", async () => {
    const [first] = await readXlsx(buffer("scores.xlsx"));
    const { table, roles, options, results } = calculate(first.rows, "scores.xlsx");
    assert.deepEqual(table.headers.slice(0, 3), ["S/N", "Student Name", "Admission No"]);
    assert.deepEqual(roles, ["ignore", "name", "admission", "score", "score", "score", "ignore", "ignore", "ignore"]);
    assert.deepEqual(options, { mode: "one", scale: "jss" });
    check(results);
    assert.equal(results.students[0].admission, "CDC/24/001");
  });

  test("the second sheet is read on its own", async () => {
    const sheets = await readXlsx(buffer("scores.xlsx"));
    const { results } = calculate(sheets[1].rows);
    assert.deepEqual(results.students.map((s) => [s.name, s.position]), [["Kemi Ajayi", "1st"], ["Tunde Alabi", "2nd"]]);
  });

  test("inline strings, which our own download writes, are read too", async () => {
    const bytes = buildXlsx({ sheet: "T", rows: [["Name", "CA"], ["Ada & <Bayo>", 12.5], ["Chi", ""]] });
    const [sheet] = await readXlsx(bytes.buffer);
    assert.deepEqual(sheet.rows, [["Name", "CA"], ["Ada & <Bayo>", "12.5"], ["Chi"]]);
  });

  test("a file that is not a zip, and a zip that is not a workbook, say so plainly", async () => {
    await assert.rejects(readXlsx(new TextEncoder().encode("a,b,c").buffer), /not a zip/i);
    await assert.rejects(readXlsx(zip([{ name: "hello.txt", text: "hi" }]).buffer), /Excel/);
    await assert.rejects(readXlsx(new ArrayBuffer(0)), /zip/);
  });
});

describe("a .docx", () => {
  test("the largest table is read, not the small one beside it", async () => {
    const { rows } = await readDocx(buffer("scores.docx"));
    assert.equal(rows[0][1], "Student Name");
    assert.equal(rows.length, 9);
    check(calculate(rows).results);
  });

  test("with no table the lines of text are the sheet", async () => {
    const { rows, lines } = await readDocx(buffer("scores-no-table.docx"));
    assert.equal(rows, undefined);
    assert.equal(lines[0], "JSS 2A Mathematics");
    const table = parsePaste(lines.join("\n"));
    assert.deepEqual(table.slice(0, 2), [["Name", "Score 1", "Score 2", "Score 3"], ["Damilola Ojo", "19", "18", "57"]]);
  });

  test("something that is not a docx is refused", async () => {
    await assert.rejects(readDocx(buffer("scores.xlsx")), /Word/);
  });
});

describe("a typed PDF", () => {
  test("rows are rebuilt from where the text sits", async () => {
    const rows = await readPdf(buffer("scores.pdf"), PDFJS);
    const { table, results } = calculate(rows);
    assert.deepEqual(table.headers.slice(0, 4), ["S/N", "Student Name", "Admission No", "CA 1"]);
    check(results, { unicode: false });
  });

  test("a PDF with no text layer says so, and asks for the Excel or Word file", async () => {
    await assert.rejects(readPdf(buffer("scanned.pdf"), PDFJS), (e) => e.noText && /no text/.test(e.message) && /Excel or Word/.test(e.message));
  });

  test("a damaged PDF is a message, not a crash", async () => {
    await assert.rejects(readPdf(new TextEncoder().encode("%PDF-1.4 nonsense").buffer, PDFJS), /could not be opened/);
  });

  test("rows from positions: y is the row, x is the column, and a missing cell stays empty", () => {
    const at = (str, x, y) => ({ str, x, y, w: str.length * 5, h: 10 });
    const rows = rowsFromItems([[
      at("Name", 10, 700), at("CA", 200, 700), at("Exam", 260, 700),
      at("Ada", 10, 680), at("18", 200, 680), at("52", 260, 680),
      at("Bayo", 10, 660), at("40", 260.4, 660.3),
    ]]);
    assert.deepEqual(rows, [["Name", "CA", "Exam"], ["Ada", "18", "52"], ["Bayo", "", "40"]]);
  });
});

describe("Download Excel", () => {
  test("the file we write opens again with the same words and numbers", async () => {
    const { results } = calculate((await readXlsx(buffer("scores.xlsx")))[0].rows);
    const { head, rows } = tableOf(results);
    const [sheet] = await readXlsx(buildXlsx({ sheet: "JSS 2A", rows: [head, ...rows.map((r) => r.values)] }).buffer);
    assert.deepEqual(sheet.rows[0], ["Position", "Name", "Admission no.", "CA 1", "CA 2", "Exam", "Total", "Grade"]);
    assert.deepEqual(sheet.rows[3].slice(0, 2), ["2nd=", "Chinedu Okafor"]);
    assert.equal(sheet.rows[1][6], "94");
  });

  test("it is a real zip with the parts Excel needs", () => {
    const bytes = buildXlsx({ rows: [["A"], [1]] });
    assert.equal(new TextDecoder("latin1").decode(bytes.subarray(0, 2)), "PK");
    const text = new TextDecoder("latin1").decode(bytes);
    for (const part of ["[Content_Types].xml", "xl/workbook.xml", "xl/worksheets/sheet1.xml", "xl/styles.xml", "_rels/.rels"]) assert.ok(text.includes(part), part);
  });

  test("a formula-looking name is text, and control characters are dropped", async () => {
    const [sheet] = await readXlsx(buildXlsx({ rows: [["Name"], ["=1+1\u0001"]] }).buffer);
    assert.equal(sheet.rows[1][0], "=1+1");
  });

  test("the file is named after the class", () => {
    assert.equal(fileName("JSS 2A", "xlsx"), "jss-2a-results.xlsx");
    assert.equal(fileName("  Ṣé / Class 3!! ", "pdf"), "se-class-3-results.pdf");
    assert.equal(fileName("", "xlsx"), "class-results.xlsx");
  });
});

describe("Download PDF", () => {
  const model = (count) => {
    const rows = Array.from({ length: count }, (_, i) => [`S${i}`, i + 1, `Student ${i} with a rather long surname Adeyemi-Okonkwo`]);
    return { title: "JSS 2A", date: "29 November 2026", head: ["Position", "Name", "Total"], numeric: [false, false, true], credit: "Made with the free calculator at www.classnode.co",
      rows: rows.map(([p, n, name]) => [String(n), name, String(100 - n)]) };
  };

  test("it reads back as an A4 PDF with the class name, date, table and credit", async () => {
    const bytes = buildPdf(model(5));
    assert.equal(new TextDecoder().decode(bytes.subarray(0, 8)), "%PDF-1.4");
    const rows = await readPdf(bytes.buffer, PDFJS);
    const text = rows.flat().join(" ");
    for (const want of ["JSS 2A", "29 November 2026", "Position", "Student 0 with a rather long surname", "Made with the free calculator at www.classnode.co", "Page 1 of 1"]) assert.ok(text.includes(want), want);
  });

  test("a long class runs onto more pages and the header row repeats on each", async () => {
    const bytes = buildPdf(model(120));
    const source = new TextDecoder().decode(bytes);
    const rows = await readPdf(bytes.buffer, PDFJS);
    const pages = Number(/Page 1 of (\d+)/.exec(rows.flat().join(" "))[1]);
    assert.ok(pages >= 3, `${pages} pages`);
    assert.equal(rows.filter((r) => r.includes("Position")).length, pages);
    assert.equal(rows.flat().filter((c) => c.startsWith("Made with the free calculator")).length, pages);
    assert.ok(rows.flat().some((c) => c === `Page ${pages} of ${pages}`));
    assert.match(source, /\/MediaBox \[0 0 595\.28 841\.89\]/);
  });

  test("a wide sheet is turned onto its side", () => {
    const head = Array.from({ length: 10 }, (_, i) => `H${i}`);
    const bytes = buildPdf({ title: "T", date: "d", head, numeric: head.map(() => true), rows: [head.map(() => "1")], credit: "c" });
    assert.match(new TextDecoder().decode(bytes), /\/MediaBox \[0 0 841\.89 595\.28\]/);
  });

  test("dot-below and accented letters become plain ones, and brackets are escaped", async () => {
    assert.equal(plain("Ọlámidé Adéyẹmí"), "Olamide Adeyemi");
    const bytes = buildPdf({ ...model(1), rows: [["1", "Ada (A\\B)", "5"]] });
    const rows = await readPdf(bytes.buffer, PDFJS);
    assert.ok(rows.flat().includes("Ada (A\\B)"));
  });

  test("long names wrap inside their cell instead of running over", () => {
    const lines = wrap("Oluwatobiloba Adewale-Chukwuemeka Johnson", 90, 9, false);
    assert.ok(lines.length >= 2);
    assert.equal(lines.join(" ").replace(/ /g, ""), "Oluwatobiloba Adewale-Chukwuemeka Johnson".replace(/ /g, ""));
    assert.ok(wrap("Supercalifragilisticexpialidocious".repeat(2), 60, 9, false).length > 1);
  });
});
