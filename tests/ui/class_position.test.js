/**
 * The class position and grade calculator, in a real browser: classnode.co/tools/class-position-calculator/
 * (`docs/website-tools.md`).
 *
 * The whole flow on a phone-sized screen (320, 360 and 390 wide, and 390 with text at 130%): a sample
 * class, the columns check, the results, a page that never scrolls sideways, a results table that scrolls
 * inside its own box, Copy results, Download Excel and Download PDF opened again, Print broadsheet, and
 * Start again. Then each kind of file (the three fixtures in tests/fixtures/tools, an old .xls, a scanned
 * PDF and a file that is not a spreadsheet at all), and the keyboard.
 *
 * **Nothing is sent.** Every request the browser makes through a run of files and pasted scores is
 * recorded, and none may be anything but a GET of this host's own page and files, none may carry a score or
 * a name in its address, headers or body, and nothing may be left in the browser's storage.
 *
 * Needs the same running server as the other files here (`.github/scripts/run-screens.sh`). It reads
 * the public site only and writes nothing, so it shares the demo with them.
 */

import assert from "node:assert/strict";
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { after, before, describe, test } from "./timed.js";

import { chromium } from "playwright";

import { readXlsx } from "../../static/website/tools/open-file-app.js";
import { readPdf } from "../../static/website/tools/open-pdf-app.js";

const DOMAIN = process.env.SCREENS_DOMAIN || "classnode.test";
const PORT = process.env.SCREENS_PORT || "8000";
const OUT = join(process.env.SCREENS_OUT || "screens", "class-position");
const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const FIXTURES = join(ROOT, "tests/fixtures/tools");
const URL_ = `http://${DOMAIN}:${PORT}/tools/class-position-calculator/`;
const PDFJS = {
  lib: pathToFileURL(join(ROOT, "static/website/tools/pdfjs/pdf.min.mjs")).href,
  worker: pathToFileURL(join(ROOT, "static/website/tools/pdfjs/pdf.worker.min.mjs")).href,
};

const SAMPLE_TOP = [
  ["1st", "Damilola Ojo", "94", "A"], ["2nd=", "Ngozi Eze", "89", "A"], ["2nd=", "Chinedu Okafor", "89", "A"], ["2nd=", "Zainab Bello", "89", "A"],
  ["5th", "Kemi Ajayi", "85", "A"],
];

let browser;
const buffer = (file) => { const b = readFileSync(file); return b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength); };

before(async () => {
  mkdirSync(OUT, { recursive: true });
  browser = await chromium.launch({ args: [`--host-resolver-rules=MAP *.${DOMAIN} 127.0.0.1, MAP ${DOMAIN} 127.0.0.1`] });
});
after(async () => { await browser?.close(); });

/** A phone: `width` wide, text at `size` percent, every request recorded. */
async function phone(width = 390, size = 100, secure = true) {
  const context = await browser.newContext({ viewport: { width, height: 800 }, acceptDownloads: true, deviceScaleFactor: 2, reducedMotion: "reduce" });
  const page = await context.newPage();
  const cdp = await context.newCDPSession(page);
  await cdp.send("Page.setFontSizes", { fontSizes: { standard: Math.round(16 * size / 100), fixed: Math.round(13 * size / 100) } });
  const seen = { requests: [], sockets: 0, errors: [], pageErrors: [] };
  page.on("request", (r) => seen.requests.push({ url: r.url(), method: r.method(), body: r.postData(), headers: r.headers() }));
  page.on("websocket", () => seen.sockets++);
  page.on("pageerror", (e) => seen.pageErrors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error") seen.errors.push(m.text()); });
  await page.addInitScript((secure) => {
    // These pages are served over plain http here, which has no clipboard. The page copies with
    // navigator.clipboard where there is one and with a selected textarea where there is not:
    // each path is stood in for, and each is asked in its own test.
    window.__copied = null;
    if (secure) navigator.clipboard = { writeText: async (text) => { window.__copied = text; } };
    else if (navigator.clipboard) Object.defineProperty(navigator, "clipboard", { value: undefined });
    const exec = document.execCommand.bind(document);
    document.execCommand = (name, ...rest) => {
      if (name === "copy" && document.activeElement && document.activeElement.tagName === "TEXTAREA") window.__copied = document.activeElement.value;
      return name === "copy" ? true : exec(name, ...rest);
    };
    window.__beacons = 0;
    const send = navigator.sendBeacon?.bind(navigator);
    navigator.sendBeacon = (...a) => { window.__beacons++; return send ? send(...a) : false; };
  }, secure);
  const response = await page.goto(URL_);
  assert.equal(response.status(), 200);
  await page.waitForSelector("#cp-tool[data-ready=true]");
  return { context, page, seen };
}

async function noSideways(page, label) {
  const [scroll, width] = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
  assert.ok(scroll <= width, `${label}: the page scrolls sideways (${scroll}px of content in ${width}px)`);
}

async function rows(page, selector = "#cp-table-body tr") {
  return page.locator(selector).evaluateAll((trs) => trs.map((tr) => [...tr.children].map((c) => c.textContent.trim())));
}

async function sample(page) {
  await page.getByRole("button", { name: "Try a sample class" }).click();
  await page.waitForSelector("#cp-check:not([hidden])");
  await page.getByRole("button", { name: "Show results" }).click();
  await page.waitForSelector("#cp-results:not([hidden])");
}

describe("the full flow on a phone", () => {
  for (const [width, size] of [[390, 100], [360, 100], [320, 100], [320, 130], [390, 130]]) {
    test(`a sample class at ${width}px with text at ${size}%`, async () => {
      const { context, page, seen } = await phone(width, size);
      try {
        await noSideways(page, "step 1");
        await page.screenshot({ path: join(OUT, `step1-${width}-${size}.png`), fullPage: true });

        await page.getByRole("button", { name: "Try a sample class" }).click();
        await page.waitForSelector("#cp-check:not([hidden])");
        assert.equal(await page.locator("#cp-add").isHidden(), true);
        assert.equal(await page.locator("#cp-preview-body tr").count(), 8);
        const roles = await page.locator("#cp-preview-head select").evaluateAll((s) => s.map((x) => x.value));
        assert.deepEqual(roles, ["name", "score", "score", "score"]);
        assert.equal(await page.locator('input[name="cp-mode"]:checked').inputValue(), "one");
        assert.equal(await page.locator('input[name="cp-scale"]:checked').inputValue(), "jss");
        assert.equal(await page.locator("#cp-preview-body td.cp-bad").count(), 0);
        assert.ok(await page.locator("#cp-preview-body td.cp-gap").count() >= 1, "the ABS is marked as missing");
        await noSideways(page, "step 2");
        await page.screenshot({ path: join(OUT, `step2-${width}-${size}.png`), fullPage: true });

        await page.getByRole("button", { name: "Show results" }).click();
        await page.waitForSelector("#cp-results:not([hidden])");
        const table = await rows(page);
        assert.deepEqual(table.slice(0, 5).map((r) => [r[0], r[1], r[5], r[6]]), SAMPLE_TOP);
        assert.deepEqual(table.slice(-2).map((r) => [r[0], r[1]]), [["Incomplete", "Funke Balogun"], ["Incomplete", "Ibrahim Musa"]]);
        assert.deepEqual(await page.locator("#cp-summary dd").allTextContents(), ["12", "94", "76", "2"]);
        assert.equal(await page.locator("#cp-sheet-title").textContent(), "JSS 2A");
        assert.match(await page.locator("#cp-date").textContent(), /^\d{1,2} [A-Z][a-z]+ \d{4}$/);
        assert.match(await page.locator("#cp-scale-line").textContent(), /A 70 and above, B 60, C 50, D 45, E 40, F below 40/);
        await noSideways(page, "step 3");

        // The table scrolls in its own box, and the box can be reached and named from the keyboard.
        const box = page.locator("#cp-results .cp-scroll");
        assert.equal(await box.getAttribute("tabindex"), "0");
        const fits = await box.evaluate((el) => ({ inner: el.scrollWidth, outer: el.clientWidth, page: document.documentElement.clientWidth, right: el.getBoundingClientRect().right }));
        assert.ok(fits.right <= fits.page + 1, `the box overflows the page: ${JSON.stringify(fits)}`);
        if (width <= 360) assert.ok(fits.inner > fits.outer, `the table scrolls inside its box at ${width}px: ${JSON.stringify(fits)}`);
        const wrapped = await page.locator("#cp-table-body th").first().evaluate((el) => getComputedStyle(el).overflowWrap);
        assert.equal(wrapped, "anywhere", "names may wrap");

        // Every target is 44px tall.
        for (const name of ["Download Excel", "Download PDF", "Copy results", "Print broadsheet", "Start again"]) {
          const height = (await page.getByRole("button", { name }).boundingBox()).height;
          assert.ok(height >= 44, `${name} is ${height}px tall`);
        }
        await page.screenshot({ path: join(OUT, `step3-${width}-${size}.png`), fullPage: true });
        assert.deepEqual(seen.pageErrors, []);
      } finally {
        await context.close();
      }
    });
  }

  test("the promo sits right under the table and links to the homepage", async () => {
    const { context, page } = await phone();
    try {
      await sample(page);
      const promo = page.locator("#cp-promo");
      assert.match(await promo.textContent(), /^Doing this for JSS 1 to SSS 3\? Classnode works out every class's broadsheet and prints report cards for every student automatically\. First term free\./);
      assert.equal(await promo.locator("a").getAttribute("href"), "/");
      const [table, below] = await Promise.all([page.locator("#cp-results .cp-scroll").boundingBox(), promo.boundingBox()]);
      assert.ok(below.y >= table.y + table.height && below.y - (table.y + table.height) < 40, "right under the table");
    } finally {
      await context.close();
    }
  });

  for (const secure of [true, false]) test(`Copy results puts one student per line on the clipboard and says Copied (${secure ? "clipboard" : "selected text"})`, async () => {
    const { context, page } = await phone(390, 100, secure);
    try {
      await sample(page);
      await page.getByRole("button", { name: "Copy results" }).click();
      await page.getByRole("button", { name: "Copied" }).waitFor();
      assert.equal(await page.evaluate(() => navigator.clipboard === undefined), !secure);
      const text = await page.evaluate(() => window.__copied);
      const lines = text.split("\n");
      assert.equal(lines.length, 12);
      assert.equal(lines[0], "1st  Damilola Ojo  94  A");
      assert.equal(lines[1], "2nd=  Ngozi Eze  89  A");
      assert.equal(lines[11], "Incomplete  Ibrahim Musa");
      await page.getByRole("button", { name: "Copy results" }).waitFor({ timeout: 4000 });
    } finally {
      await context.close();
    }
  });

  test("Download Excel is a real .xlsx named after the class", async () => {
    const { context, page } = await phone();
    try {
      await sample(page);
      const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Download Excel" }).click()]);
      assert.equal(download.suggestedFilename(), "jss-2a-results.xlsx");
      const path = join(OUT, "downloaded.xlsx");
      await download.saveAs(path);
      const [sheet] = await readXlsx(buffer(path));
      assert.equal(sheet.name, "JSS 2A");
      assert.deepEqual(sheet.rows[0], ["Position", "Name", "CA 1 (20)", "CA 2 (20)", "Exam (60)", "Total", "Grade"]);
      assert.deepEqual(sheet.rows[1], ["1st", "Damilola Ojo", "19", "18", "57", "94", "A"]);
      assert.equal(sheet.rows.length, 13);
      assert.equal(readFileSync(path).subarray(0, 2).toString("latin1"), "PK");
    } finally {
      await context.close();
    }
  });

  test("Download PDF loads its code only when pressed, and the PDF has the class, date, table and credit", async () => {
    const { context, page, seen } = await phone();
    try {
      await sample(page);
      const before = seen.requests.length;
      assert.equal(seen.requests.some((r) => /download-pdf-app|pdfjs/.test(r.url)), false, "nothing of the PDF is loaded before the button");
      const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Download PDF" }).click()]);
      assert.equal(download.suggestedFilename(), "jss-2a-results.pdf");
      const path = join(OUT, "downloaded.pdf");
      await download.saveAs(path);
      assert.ok(seen.requests.slice(before).some((r) => /download-pdf-app/.test(r.url)), "the PDF module was fetched on the press");
      assert.equal(seen.requests.some((r) => /pdf\.min|pdf\.worker/.test(r.url)), false, "pdf.js is for reading a PDF, not for making one");
      const bytes = readFileSync(path);
      assert.equal(bytes.subarray(0, 5).toString(), "%PDF-");
      assert.match(bytes.toString("latin1"), /\/MediaBox \[0 0 595\.28 841\.89\]/);
      const text = (await readPdf(buffer(path), PDFJS)).flat().join(" | ");
      for (const want of ["JSS 2A", "Position", "Damilola Ojo", "2nd=", "Incomplete", "After a tie: Next position is skipped (1st, 2nd, 2nd, 4th)", "Made with the free calculator at www.classnode.co", "Page 1 of 1"]) assert.ok(text.includes(want), `${want} in ${text}`);
    } finally {
      await context.close();
    }
  });

  test("After a tie: skipped is chosen already, and the other choice changes the table, the PDF and nothing else", async () => {
    const { context, page } = await phone();
    try {
      await sample(page);
      const positions = () => page.locator("#cp-table-body tr td:first-child").allTextContents();
      const first = await positions();
      assert.deepEqual(first.slice(0, 5), ["1st", "2nd=", "2nd=", "2nd=", "5th"]);
      await page.getByRole("button", { name: "Change columns" }).click();
      assert.equal(await page.getByLabel("Next position is skipped (1st, 2nd, 2nd, 4th)").isChecked(), true);
      await page.getByLabel("Next position follows on (1st, 2nd, 2nd, 3rd)").check();
      await page.getByRole("button", { name: "Show results" }).click();
      assert.deepEqual((await positions()).slice(0, 5), ["1st", "2nd=", "2nd=", "2nd=", "3rd"]);
      assert.equal(await page.locator("#cp-ties").textContent(), "After a tie: Next position follows on (1st, 2nd, 2nd, 3rd)");
      const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Download PDF" }).click()]);
      const path = join(OUT, "downloaded-follows-on.pdf");
      await download.saveAs(path);
      const text = (await readPdf(buffer(path), PDFJS)).flat().join(" | ");
      assert.ok(text.includes("After a tie: Next position follows on (1st, 2nd, 2nd, 3rd)"), text);
    } finally {
      await context.close();
    }
  });

  test("Print broadsheet shows the class name, the date, the table and the credit and nothing else", async () => {
    const { context, page } = await phone(1024);
    try {
      await sample(page);
      await page.emulateMedia({ media: "print" });
      const visible = (selector) => page.locator(selector).first().isVisible();
      for (const shown of ["#cp-sheet-title", "#cp-date", "#cp-ties", "#cp-table-body", "#cp-credit"]) assert.equal(await visible(shown), true, `${shown} prints`);
      for (const hidden of [".site-head", ".site-foot", "#cp-add", "#cp-check", "#cp-summary", "#cp-excel", "#cp-promo", "#cp-scale", ".cp-privacy", ".cp-steps", "#faq-title", ".cta"]) {
        assert.equal(await visible(hidden), false, `${hidden} stays off the paper`);
      }
      assert.equal((await page.locator("#cp-credit").textContent()).trim(), "Made with the free calculator at www.classnode.co");
      const pdf = await page.pdf({ format: "A4", landscape: true });
      assert.equal(pdf.subarray(0, 5).toString(), "%PDF-");
      const text = (await readPdf(pdf.buffer.slice(pdf.byteOffset, pdf.byteOffset + pdf.byteLength), PDFJS)).flat().join(" | ");
      assert.ok(text.includes("Damilola Ojo") && text.includes("Made with the free calculator"));
      assert.ok(!text.includes("Private by design") && !text.includes("Do this for every class"), "only the sheet");
    } finally {
      await context.close();
    }
  });

  test("Start again clears the scores from the page", async () => {
    const { context, page } = await phone();
    try {
      await page.locator("#cp-paste").fill("Marker Adewale Okonkwo 18 17 52\nZephyr Quill 15 14 40");
      await page.getByRole("button", { name: "Use pasted scores" }).click();
      await page.waitForSelector("#cp-check:not([hidden])");
      await page.getByRole("button", { name: "Show results" }).click();
      await page.waitForSelector("#cp-results:not([hidden])");
      assert.ok((await page.content()).includes("Marker Adewale Okonkwo"));
      await page.getByRole("button", { name: "Start again" }).click();
      await page.waitForSelector("#cp-add:not([hidden])");
      assert.equal(await page.locator("#cp-paste").inputValue(), "");
      assert.equal((await page.content()).includes("Marker Adewale"), false, "the names are gone from the page");
      assert.equal(await page.evaluate(() => document.activeElement.id), "cp-add-title");
    } finally {
      await context.close();
    }
  });
});

describe("each kind of file", () => {
  async function upload(page, file) {
    await page.locator("#cp-file").setInputFiles(file);
  }
  const buffers = (name, mimeType, text) => ({ name, mimeType, buffer: Buffer.from(text) });

  test("an .xlsx with a title row, an S/N column and two sheets: pick a sheet", async () => {
    const { context, page } = await phone();
    try {
      await upload(page, join(FIXTURES, "scores.xlsx"));
      await page.waitForSelector("#cp-check:not([hidden])");
      assert.equal(await page.locator("#cp-sheet-row").isVisible(), true);
      assert.deepEqual(await page.locator("#cp-sheet option").allTextContents(), ["JSS 2A Maths", "JSS 2B Maths"]);
      const roles = await page.locator("#cp-preview-head select").evaluateAll((s) => s.map((x) => x.value));
      assert.deepEqual(roles, ["ignore", "name", "admission", "score", "score", "score", "ignore", "ignore", "ignore"]);
      await page.getByRole("button", { name: "Show results" }).click();
      await page.waitForSelector("#cp-results:not([hidden])");
      assert.deepEqual((await rows(page)).slice(0, 5).map((r) => [r[0], r[1]]), [["1st", "Damilola Ojo"], ["2nd=", "Ọlámidé Adéyẹmí"], ["2nd=", "Chinedu Okafor"], ["2nd=", "Zainab Bello"], ["5th", "Emeka Nwosu"]]);
      await page.getByRole("button", { name: "Change columns" }).click();
      await page.locator("#cp-sheet").selectOption("1");
      await page.waitForSelector("#cp-preview-body tr");
      assert.equal(await page.locator("#cp-preview-body tr").count(), 2);
    } finally {
      await context.close();
    }
  });

  test("a changed column role changes the result", async () => {
    const { context, page } = await phone();
    try {
      await page.getByRole("button", { name: "Try a sample class" }).click();
      await page.waitForSelector("#cp-check:not([hidden])");
      await page.locator("#cp-role-3").selectOption("ignore");
      await page.getByRole("button", { name: "Show results" }).click();
      await page.waitForSelector("#cp-results:not([hidden])");
      assert.equal((await rows(page))[0][4], "37", "Damilola's CA 1 and CA 2, with no exam");
    } finally {
      await context.close();
    }
  });

  test("a .docx with a table, and a .csv", async () => {
    const { context, page } = await phone();
    try {
      await upload(page, join(FIXTURES, "scores.docx"));
      await page.waitForSelector("#cp-check:not([hidden])");
      await page.getByRole("button", { name: "Show results" }).click();
      await page.waitForSelector("#cp-results:not([hidden])");
      assert.equal((await rows(page))[0][1], "Damilola Ojo");
      await page.getByRole("button", { name: "Start again" }).click();
      await upload(page, buffers("scores.csv", "text/csv", "Name;CA;Exam\nAda Obi;18;52\nBayo Ade;15;ABS\n"));
      await page.waitForSelector("#cp-check:not([hidden])");
      await page.getByRole("button", { name: "Show results" }).click();
      await page.waitForSelector("#cp-results:not([hidden])");
      assert.deepEqual((await rows(page)).map((r) => r[0]), ["1st", "Incomplete"]);
    } finally {
      await context.close();
    }
  });

  test("a typed PDF loads pdf.js only now, and goes to the check with a warning", async () => {
    const { context, page, seen } = await phone();
    try {
      assert.equal(seen.requests.some((r) => /pdf/.test(r.url) && !/class-position/.test(r.url)), false, "no pdf.js on the first load");
      await upload(page, join(FIXTURES, "scores.pdf"));
      await page.waitForSelector("#cp-check:not([hidden])", { timeout: 60000 });
      assert.equal(await page.locator("#cp-pdf-note").isVisible(), true);
      assert.ok(seen.requests.some((r) => /pdf\.min/.test(r.url)), "pdf.js was fetched for the PDF");
      assert.deepEqual(await page.locator("#cp-preview-head select").evaluateAll((s) => s.map((x) => x.value)), ["ignore", "name", "admission", "score", "score", "score", "ignore"].slice(0, 7));
      await page.getByRole("button", { name: "Show results" }).click();
      await page.waitForSelector("#cp-results:not([hidden])");
      assert.equal((await rows(page))[0][1], "Damilola Ojo");
    } finally {
      await context.close();
    }
  });

  test("a scanned PDF says there is no text and asks for the Excel or Word file", async () => {
    const { context, page } = await phone();
    try {
      await upload(page, join(FIXTURES, "scanned.pdf"));
      await page.getByRole("alert").filter({ hasText: "no text" }).waitFor({ timeout: 60000 });
      assert.match(await page.locator("#cp-message").textContent(), /scanned or photographed.*Excel or Word file/);
      assert.equal(await page.locator("#cp-add").isVisible(), true, "still on step 1");
    } finally {
      await context.close();
    }
  });

  test("an old .xls or .doc is told to Save As, and nothing crashes on a bad file", async () => {
    const { context, page, seen } = await phone();
    try {
      for (const [file, expect] of [
        [buffers("old.xls", "application/vnd.ms-excel", "x"), /\.xls.*Save As.*\.xlsx/],
        [buffers("old.doc", "application/msword", "x"), /\.doc.*Save As.*\.docx/],
        [buffers("photo.png", "image/png", "x"), /Excel \(\.xlsx\), CSV, Word \(\.docx\) and PDF/],
        [buffers("broken.xlsx", "application/octet-stream", "not a zip at all, not even close"), /zip/i],
        [buffers("broken.docx", "application/octet-stream", "PK nonsense"), /zip|damaged|Word/i],
        [buffers("broken.pdf", "application/pdf", "%PDF-1.4 nonsense"), /could not be opened/],
        [buffers("empty.csv", "text/csv", ""), /empty/],
        [buffers("words.csv", "text/csv", "just some words\nand more words\n"), /could not find a table/],
      ]) {
        await upload(page, file);
        await page.getByRole("alert").filter({ hasText: expect }).waitFor({ timeout: 30000 });
        assert.match(await page.locator("#cp-message").textContent(), expect);
        await page.locator("#cp-file").setInputFiles([]);
      }
      assert.deepEqual(seen.pageErrors, []);
    } finally {
      await context.close();
    }
  });

  test("pasting from Excel, and lines of Name 18 17 52", async () => {
    const { context, page } = await phone();
    try {
      await page.locator("#cp-paste").fill("Name\tCA\tExam\nAda Obi\t18\t52\nBayo Ade\t15\t40");
      await page.getByRole("button", { name: "Use pasted scores" }).click();
      await page.waitForSelector("#cp-check:not([hidden])");
      await page.getByRole("button", { name: "Back" }).click();
      await page.locator("#cp-paste").fill("Ada Obi 18 17 52\nBayo Ade 15 14 40\nChi Eze 12 ABS 30");
      await page.getByRole("button", { name: "Use pasted scores" }).click();
      await page.waitForSelector("#cp-check:not([hidden])");
      await page.getByRole("button", { name: "Show results" }).click();
      await page.waitForSelector("#cp-results:not([hidden])");
      assert.deepEqual((await rows(page)).map((r) => [r[0], r[1]]), [["1st", "Ada Obi"], ["2nd", "Bayo Ade"], ["Incomplete", "Chi Eze"]]);
      await page.getByRole("button", { name: "Start again" }).click();
      await page.getByRole("button", { name: "Use pasted scores" }).click();
      assert.match(await page.locator("#cp-message").textContent(), /Paste your scores/);
    } finally {
      await context.close();
    }
  });

  test("SSS is chosen for a file named SSS, never for JSS 2", async () => {
    const { context, page } = await phone();
    try {
      for (const [name, scale] of [["sss2-physics.csv", "sss"], ["jss2-physics.csv", "jss"], ["SS 1 results.csv", "sss"]]) {
        await page.locator("#cp-file").setInputFiles(buffers(name, "text/csv", "Name,CA,Exam\nAda,10,50\nBayo,12,40\n"));
        await page.waitForSelector("#cp-check:not([hidden])");
        assert.equal(await page.locator('input[name="cp-scale"]:checked').inputValue(), scale, name);
        await page.getByRole("button", { name: "Back" }).click();
        await page.locator("#cp-file").setInputFiles([]);
      }
    } finally {
      await context.close();
    }
  });

  test("a drop on the zone reads the file", async () => {
    const { context, page } = await phone();
    try {
      await page.evaluate(() => {
        const data = new DataTransfer();
        data.items.add(new File(["Name,CA,Exam\nAda,10,50\n"], "dropped.csv", { type: "text/csv" }));
        document.getElementById("cp-drop").dispatchEvent(new DragEvent("drop", { dataTransfer: data, bubbles: true, cancelable: true }));
      });
      await page.waitForSelector("#cp-check:not([hidden])");
    } finally {
      await context.close();
    }
  });
});

describe("the keyboard", () => {
  test("the drop zone takes focus, shows it, and is a file input; the steps move focus to their heading", async () => {
    const { context, page } = await phone(1024);
    try {
      // The skip link, the logo, the nav and the menu come first; Tab until the file input has focus.
      for (let i = 0; i < 40 && (await page.evaluate(() => document.activeElement.id)) !== "cp-file"; i++) await page.keyboard.press("Tab");
      assert.equal(await page.evaluate(() => document.activeElement.id), "cp-file");
      const outline = await page.locator("#cp-drop").evaluate((el) => getComputedStyle(el).outlineStyle + " " + getComputedStyle(el).outlineWidth);
      assert.match(outline, /^solid [1-9]/, "a visible focus ring on the zone");
      await page.keyboard.press("Tab");
      assert.equal(await page.evaluate(() => document.activeElement.id), "cp-paste");
      await page.getByRole("button", { name: "Try a sample class" }).focus();
      await page.keyboard.press("Enter");
      await page.waitForSelector("#cp-check:not([hidden])");
      assert.equal(await page.evaluate(() => document.activeElement.id), "cp-check-title");
      await page.getByRole("button", { name: "Show results" }).focus();
      await page.keyboard.press("Space");
      await page.waitForSelector("#cp-results:not([hidden])");
      assert.equal(await page.evaluate(() => document.activeElement.id), "cp-results-title");
    } finally {
      await context.close();
    }
  });
});

describe("nothing is sent", () => {
  test("a run through pasted scores, an .xlsx, a .docx, a PDF and a download sends no score anywhere", async () => {
    const { context, page, seen } = await phone();
    try {
      const secrets = ["Marker Adewale Okonkwo", "Zephyr Quill", "Damilola Ojo", "Zainab Bello", "CDC/24/004", "Chinedu", "Olamide Adeyemi", "Ọlámidé"];
      await page.locator("#cp-paste").fill("Marker Adewale Okonkwo 18 17 52\nZephyr Quill 15 14 40");
      await page.getByRole("button", { name: "Use pasted scores" }).click();
      await page.getByRole("button", { name: "Show results" }).click();
      await page.waitForSelector("#cp-results:not([hidden])");
      await page.getByRole("button", { name: "Copy results" }).click();
      await page.getByRole("button", { name: "Start again" }).click();
      for (const file of ["scores.xlsx", "scores.docx", "scores.pdf"]) {
        await page.locator("#cp-file").setInputFiles(join(FIXTURES, file));
        await page.waitForSelector("#cp-check:not([hidden])", { timeout: 60000 });
        await page.getByRole("button", { name: "Show results" }).click();
        await page.waitForSelector("#cp-results:not([hidden])");
        await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Download Excel" }).click()]);
        await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Download PDF" }).click()]);
        await page.getByRole("button", { name: "Print broadsheet" }).evaluate(() => { window.print = () => {}; });
        await page.getByRole("button", { name: "Start again" }).click();
      }
      await page.waitForTimeout(500);

      // Every request is a GET of this host's own page or files, with nothing in its body.
      const origin = `http://${DOMAIN}:${PORT}`;
      assert.ok(seen.requests.length > 5);
      for (const r of seen.requests) {
        if (r.url.startsWith("blob:") || r.url.startsWith("data:")) continue;
        assert.ok(r.url.startsWith(`${origin}/`), `a request left the host: ${r.url}`);
        assert.equal(r.method, "GET", `${r.method} ${r.url}`);
        assert.equal(r.body, null, `${r.url} carries a body`);
        assert.ok(new URL(r.url).pathname.startsWith("/static/") || r.url === URL_ || /\/(favicon|icon|apple-touch|site\.webmanifest)/.test(r.url), `not the page or a file of it: ${r.url}`);
        const whole = decodeURIComponent(r.url) + JSON.stringify(r.headers);
        for (const secret of secrets) assert.equal(whole.includes(secret), false, `${secret} in a request to ${r.url}`);
        assert.equal(new URL(r.url).search, "", `a query on ${r.url}`);
      }
      assert.equal(seen.sockets, 0);
      assert.equal(await page.evaluate(() => window.__beacons), 0);

      // Nothing is kept: no storage, no cookie, no database, no cache.
      const kept = await page.evaluate(async () => ({
        local: localStorage.length, session: sessionStorage.length,
        databases: indexedDB.databases ? (await indexedDB.databases()).length : 0,
        caches: typeof caches === "undefined" ? 0 : (await caches.keys()).length,
      }));
      assert.deepEqual(kept, { local: 0, session: 0, databases: 0, caches: 0 });
      assert.deepEqual((await context.cookies()).map((c) => c.name), []);
      assert.deepEqual(seen.pageErrors, []);
    } finally {
      await context.close();
    }
  });

  test("the scores are not in the page's own network log even by way of a failed request", async () => {
    const { context, page, seen } = await phone();
    try {
      await sample(page);
      await page.getByRole("button", { name: "Start again" }).click();
      const failed = seen.errors.filter((e) => /Failed to load resource/.test(e));
      assert.deepEqual(failed, [], "no failed request, in particular none to a standard font or a map file");
    } finally {
      await context.close();
    }
  });
});
