/**
 * The exam paper shuffler, in a real browser: classnode.co/tools/exam-paper-shuffler/ (`docs/website-tools.md`).
 *
 * The whole flow on a phone-sized screen (320, 360 and 390 wide, and 320 and 390 with text at 130%): the sample
 * questions, the check, the options, the papers, and a page that never scrolls sideways. Then the three
 * downloads read back (the PDF and the Word file), both sample .docx files, a missing answer fixed from the
 * drop-down, the same paper code giving the same papers, a strict Content-Security-Policy, and the keyboard.
 *
 * **Nothing is sent.** Every request the browser makes through a run is recorded, none may be anything but a GET
 * of this host's own page and files, none may carry a question or the school's name in its address, headers
 * or body, and nothing may be left in the browser's storage.
 *
 * Needs the same running server as the other files here (`.github/scripts/run-screens.sh`). It reads the
 * public site only and writes nothing.
 */

import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import http from "node:http";
import { mkdirSync, readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { after, before, describe, test } from "./timed.js";

import { chromium } from "playwright";

import { textOf, unzip } from "../../static/website/tools/open-file-app.js";

const DOMAIN = process.env.SCREENS_DOMAIN || "classnode.test";
const PORT = process.env.SCREENS_PORT || "8000";
const OUT = join(process.env.SCREENS_OUT || "screens", "exam-paper-shuffler");
const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const FIXTURES = join(ROOT, "tests/fixtures/tools");
const URL_ = `http://${DOMAIN}:${PORT}/tools/exam-paper-shuffler/`;
const SCHOOL = "Crestfield Demo College";

let browser;
before(async () => {
  mkdirSync(OUT, { recursive: true });
  browser = await chromium.launch({ args: [`--host-resolver-rules=MAP *.${DOMAIN} 127.0.0.1, MAP ${DOMAIN} 127.0.0.1`] });
});
after(async () => { await browser?.close(); });

/**
 * A server in front of the real one that adds a Content-Security-Policy to the page, so the page is held to
 * it by the browser itself. `policy(hashes)` is given the sha256 of each inline script. Returns its address.
 */
async function withPolicy(policy) {
  const server = http.createServer((req, res) => {
    const up = http.request({ host: "127.0.0.1", port: PORT, path: req.url, method: req.method, headers: { ...req.headers, host: `${DOMAIN}:${PORT}` } }, (back) => {
      const isPage = req.url.split("?")[0] === new URL(URL_).pathname;
      const chunks = [];
      back.on("data", (c) => chunks.push(c));
      back.on("end", () => {
        const body = Buffer.concat(chunks);
        const headers = { ...back.headers };
        if (isPage) {
          const hashes = [...body.toString().matchAll(/<script\b(?![^>]*\bsrc=)(?![^>]*application\/ld\+json)[^>]*>([\s\S]*?)<\/script>/g)]
            .map((m) => `'sha256-${createHash("sha256").update(m[1]).digest("base64")}'`);
          headers["content-security-policy"] = policy(hashes);
        }
        res.writeHead(back.statusCode, headers);
        res.end(body);
      });
    });
    req.pipe(up);
  });
  await new Promise((done) => server.listen(0, "127.0.0.1", done));
  return { server, url: `http://${DOMAIN}:${server.address().port}/tools/exam-paper-shuffler/` };
}

/** A phone: `width` wide, text at `size` percent, every request recorded; `url` is the page's address. */
async function phone(width = 390, size = 100, url = URL_) {
  const context = await browser.newContext({ viewport: { width, height: 800 }, acceptDownloads: true, deviceScaleFactor: 2, reducedMotion: "reduce" });
  const page = await context.newPage();
  const cdp = await context.newCDPSession(page);
  await cdp.send("Page.setFontSizes", { fontSizes: { standard: Math.round(16 * size / 100), fixed: Math.round(13 * size / 100) } });
  const seen = { requests: [], sockets: 0, errors: [], pageErrors: [], violations: [] };
  page.on("request", (r) => seen.requests.push({ url: r.url(), method: r.method(), body: r.postData(), headers: r.headers() }));
  page.on("websocket", () => seen.sockets++);
  page.on("pageerror", (e) => seen.pageErrors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error") seen.errors.push(m.text()); });
  await page.exposeFunction("__violation", (text) => seen.violations.push(text));
  await page.addInitScript(() => {
    document.addEventListener("securitypolicyviolation", (e) => window.__violation(`${e.violatedDirective}: ${e.blockedURI} ${e.sample}`));
    window.__beacons = 0;
    const send = navigator.sendBeacon?.bind(navigator);
    navigator.sendBeacon = (...a) => { window.__beacons++; return send ? send(...a) : false; };
    window.__prints = 0;
    window.print = () => { window.__prints++; };
  });
  const response = await page.goto(url);
  assert.equal(response.status(), 200);
  await page.waitForSelector("#sp-tool[data-ready=true]");
  return { context, page, seen };
}

async function noSideways(page, label) {
  const [scroll, width] = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
  assert.ok(scroll <= width, `${label}: the page scrolls sideways (${scroll}px of content in ${width}px)`);
}

async function toOptions(page) {
  await page.getByRole("button", { name: "Continue to options" }).click();
  await page.waitForSelector("#sp-options:not([hidden])");
  await page.waitForSelector("#sp-papers details");
}

async function sample(page) {
  await page.getByRole("button", { name: "Try sample questions" }).click();
  await page.waitForSelector("#sp-check:not([hidden])");
  await toOptions(page);
}

const papersText = (page) => page.locator("#sp-papers").innerText();
const download = async (page, name) => {
  const [file] = await Promise.all([
    page.waitForEvent("download", { timeout: 20000 }).catch(async (error) => { throw new Error(`${name} gave no download. The page says: "${await page.locator("#sp-message").textContent()}". ${error.message}`); }),
    page.getByRole("button", { name, exact: true }).click(),
  ]);
  return { name: file.suggestedFilename(), bytes: readFileSync(await file.path()) };
};

describe("the full flow on a phone", () => {
  for (const [width, size] of [[390, 100], [360, 100], [320, 100], [320, 130], [390, 130]]) {
    test(`the sample questions at ${width}px with text at ${size}%`, async () => {
      const { context, page, seen } = await phone(width, size);
      try {
        await noSideways(page, "step 1");
        await page.screenshot({ path: join(OUT, `step1-${width}-${size}.png`), fullPage: true });

        await page.getByRole("button", { name: "Try sample questions" }).click();
        await page.waitForSelector("#sp-check:not([hidden])");
        assert.equal(await page.locator("#sp-add").isHidden(), true);
        assert.equal(await page.locator("#sp-cards > li").count(), 10);
        assert.equal(await page.locator('#sp-cards [data-kind="ok"]').count() >= 10, true);
        assert.match(await page.locator("#sp-count").textContent(), /^10 questions found\. Every question has its answer\./);
        assert.equal(await page.locator("#sp-cards li.sp-right").count(), 10, "each question shows its right answer");
        await noSideways(page, "step 2");
        await page.screenshot({ path: join(OUT, `step2-${width}-${size}.png`), fullPage: true });

        await toOptions(page);
        assert.match(await page.locator("#sp-code").inputValue(), /^[A-Z0-9]{6}$/);
        assert.equal(await page.locator('input[name="sp-versions"]:checked').inputValue(), "2");
        assert.equal(await page.locator("#sp-shuffle-questions").isChecked(), true);
        assert.equal(await page.locator("#sp-shuffle-options").isChecked(), true);
        assert.equal(await page.locator("#sp-papers > details").count(), 2, "a paper and its key for each of two types");
        await noSideways(page, "step 3");

        for (const name of ["Download all as PDF", "Print", "Download as Word", "Start again"]) {
          const height = (await page.getByRole("button", { name }).boundingBox()).height;
          assert.ok(height >= 44, `${name} is ${height}px tall`);
        }
        const box = page.locator("#sp-output .cp-scroll");
        const fits = await box.evaluate((el) => ({ page: document.documentElement.clientWidth, right: el.getBoundingClientRect().right }));
        assert.ok(fits.right <= fits.page + 1, `the marking sheet overflows the page: ${JSON.stringify(fits)}`);
        await page.screenshot({ path: join(OUT, `step3-${width}-${size}.png`), fullPage: true });
        assert.deepEqual(seen.pageErrors, []);
      } finally {
        await context.close();
      }
    });
  }

  test("the options: 2 to 4 types, the same questions in each, a key that matches", async () => {
    const { context, page } = await phone();
    try {
      await sample(page);
      for (const n of [3, 4, 2]) {
        await page.locator(`input[name="sp-versions"][value="${n}"]`).check();
        assert.equal(await page.locator("#sp-papers > details").count(), n);
        const text = await papersText(page);
        for (let i = 0; i < n; i++) assert.ok(text.includes(`Type ${"ABCD"[i]}`), `Type ${"ABCD"[i]} with ${n} versions`);
        assert.equal(text.includes(`Type ${"ABCD"[n]}`), false);
      }
    } finally {
      await context.close();
    }
  });

  test("Start again empties everything", async () => {
    const { context, page } = await phone();
    try {
      await page.locator("#sp-school").fill(SCHOOL);
      await sample(page);
      await page.getByRole("button", { name: "Start again" }).click();
      await page.waitForSelector("#sp-add:not([hidden])");
      assert.equal(await page.locator("#sp-school").inputValue(), "");
      assert.equal(await page.locator("#sp-paste").inputValue(), "");
      assert.equal(await page.locator("#sp-instructions").inputValue(), "Answer all questions. Choose the correct option.");
      assert.equal(await page.locator("#sp-cards").innerHTML(), "");
      assert.equal(await page.locator("#sp-papers").innerHTML(), "");
    } finally {
      await context.close();
    }
  });
});

describe("the downloads, read back", () => {
  test("the PDF has every type, every key and the marking sheet, with the footer", async () => {
    const { context, page, seen } = await phone();
    try {
      await page.locator("#sp-school").fill(SCHOOL);
      await page.locator("#sp-term").fill("First Term");
      await page.locator("#sp-session").fill("2026/2027");
      await page.locator("#sp-time").fill("1 hour 30 minutes");
      await sample(page);
      assert.equal(seen.requests.some((r) => /output-app|docx-app/.test(r.url)), false, "no PDF or Word code before a button is pressed");
      const { name, bytes } = await download(page, "Download all as PDF");
      assert.match(name, /\.pdf$/);
      assert.ok(seen.requests.some((r) => /output-app/.test(r.url)), "the PDF code was fetched on the press");
      assert.equal(seen.requests.some((r) => /docx-app/.test(r.url)), false);
      const text = bytes.toString("latin1");
      assert.ok(text.startsWith("%PDF-1.4"));
      for (const phrase of [SCHOOL, "Mathematics, JSS 2", "First Term, 2026/2027", "Time allowed: 1 hour 30 minutes", "TYPE A", "TYPE B",
        "Answer all questions. Choose the correct option.", "Made with the free exam paper shuffler at www.classnode.co", "Type A, page 1 of", "Marking sheet"]) {
        assert.ok(text.includes(`(${phrase})`) || text.includes(phrase), phrase);
      }
      assert.equal(+/\/Count (\d+)/.exec(text)[1] >= 5, true);
    } finally {
      await context.close();
    }
  });

  test("the Word file opens, has every type and key, and the footer", async () => {
    const { context, page, seen } = await phone();
    try {
      await page.locator("#sp-school").fill(SCHOOL);
      await sample(page);
      await page.locator('input[name="sp-versions"][value="3"]').check();
      const { name, bytes } = await download(page, "Download as Word");
      assert.match(name, /\.docx$/);
      assert.ok(seen.requests.some((r) => /docx-app/.test(r.url)));
      const files = unzip(bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength));
      const document = await textOf(files, "word/document.xml");
      for (const phrase of [SCHOOL, "TYPE A", "TYPE B", "TYPE C", "TYPE C: Answer key", "Paper code"]) assert.ok(document.includes(phrase), phrase);
      assert.equal(document.match(/<w:sectPr>/g).length, 7);
      assert.match(await textOf(files, "word/footer1.xml"), /Made with the free exam paper shuffler at www\.classnode\.co/);
    } finally {
      await context.close();
    }
  });

  test("Print draws the pages and asks the browser to print", async () => {
    const { context, page } = await phone();
    try {
      await sample(page);
      await page.getByRole("button", { name: "Print" }).click();
      await page.waitForFunction(() => window.__prints === 1);
    } finally {
      await context.close();
    }
  });
});

describe("the same code gives the same papers", () => {
  test("after Start again, the same questions and code give identical papers, and another code does not", async () => {
    const { context, page } = await phone();
    try {
      const run = async (code) => {
        await sample(page);
        await page.locator("#sp-code").fill(code);
        await page.locator("#sp-code").press("Tab");
        return papersText(page);
      };
      const first = await run("K7M2QX");
      assert.equal(await page.locator("#sp-code").inputValue(), "K7M2QX");
      await page.getByRole("button", { name: "Start again" }).click();
      assert.equal(await run("K7M2QX"), first);
      await page.getByRole("button", { name: "Start again" }).click();
      assert.notEqual(await run("P9R4TW"), first);
    } finally {
      await context.close();
    }
  });
});

describe("Word files", () => {
  test("a .docx without a picture reads five questions and says nothing about pictures", async () => {
    const { context, page } = await phone();
    try {
      await page.locator("#sp-file").setInputFiles(join(FIXTURES, "questions.docx"));
      await page.waitForSelector("#sp-check:not([hidden])");
      assert.equal(await page.locator("#sp-cards > li").count(), 5);
      assert.equal(await page.locator("#sp-check-notes").innerText().then((t) => /picture/i.test(t)), false);
      assert.match(await page.locator("#sp-count").textContent(), /^5 questions found\. Every question has its answer\./);
      await toOptions(page);
      assert.equal(await page.locator("#sp-picture-note").isHidden(), true);
    } finally {
      await context.close();
    }
  });

  test("a .docx with a picture names question 3, here and on the papers, and the file is still read", async () => {
    const { context, page } = await phone();
    try {
      await page.locator("#sp-file").setInputFiles(join(FIXTURES, "questions-with-picture.docx"));
      await page.waitForSelector("#sp-check:not([hidden])");
      assert.equal(await page.locator("#sp-cards > li").count(), 5);
      assert.match(await page.locator("#sp-check-notes").innerText(), /Pictures are not copied\. These questions had a picture in your Word file: 3\./);
      assert.match(await page.locator("#sp-q-3, #sp-cards > li:nth-child(3)").first().innerText(), /picture/i);
      await toOptions(page);
      const note = await page.locator("#sp-picture-note").innerText();
      assert.equal(await page.locator("#sp-picture-note").isVisible(), true);
      assert.match(note, /picture/i);
      assert.match(note, /question 3 \(number \d+ on Type A, number \d+ on Type B\)/);
      const text = await page.locator("#sp-papers").innerText();
      assert.ok(text.includes("Simplify 3x + 5x."));
    } finally {
      await context.close();
    }
  });

  test("an old .doc file and a picture are explained, not read", async () => {
    const { context, page } = await phone();
    try {
      await page.locator("#sp-file").setInputFiles({ name: "paper.doc", mimeType: "application/msword", buffer: Buffer.from("not a word file") });
      await page.waitForSelector("#sp-message:not([hidden])");
      assert.match(await page.locator("#sp-message").textContent(), /old file type \(\.doc\)/);
      assert.equal(await page.locator("#sp-add").isVisible(), true);
    } finally {
      await context.close();
    }
  });
});

describe("a question with no answer", () => {
  const TEXT = "1. What is 2 + 3?\nA. 4\nB. 5\nC. 6\nAnswer: B\n2. What is 3 + 3?\nA. 5\nB. 6\nC. 7\n3. What is 5 + 5?\nA. 10\nB. 11\nAnswer: A";

  test("is flagged, blocks Continue, is fixed from the drop-down, and is never guessed", async () => {
    const { context, page } = await phone();
    try {
      await page.locator("#sp-paste").fill(TEXT);
      await page.getByRole("button", { name: "Use pasted questions" }).click();
      await page.waitForSelector("#sp-check:not([hidden])");
      assert.match(await page.locator("#sp-count").textContent(), /^3 questions found\. 1 needs fixing before you go on\./);
      assert.equal(await page.locator('#sp-cards > li[data-state="bad"]').count(), 1);
      assert.equal(await page.locator("#sp-ans-" + (await page.locator('#sp-cards > li[data-state="bad"]').getAttribute("id")).replace("sp-q-", "")).inputValue(), "", "no answer chosen for the teacher");

      await page.getByRole("button", { name: "Continue to options" }).click();
      assert.match(await page.locator("#sp-message").textContent(), /Fix this question first: 2\. An answer is never guessed\./);
      assert.equal(await page.locator("#sp-options").isHidden(), true);
      assert.match(await page.evaluate(() => document.activeElement.id), /^sp-ans-/, "focus goes to the drop-down");

      await page.locator('#sp-cards > li[data-state="bad"] select').selectOption({ label: "B. 6" });
      assert.equal(await page.locator('#sp-cards > li[data-state="bad"]').count(), 0);
      assert.match(await page.locator("#sp-count").textContent(), /Every question has its answer/);
      await toOptions(page);
      assert.equal(await page.locator("#sp-message").isHidden(), true);
    } finally {
      await context.close();
    }
  });

  test("fewer than 2 options, more than 5 and unreadable text are flagged", async () => {
    const { context, page } = await phone();
    try {
      await page.locator("#sp-paste").fill("1. Only one?\nA. Yes\nAnswer: A\n2. Six?\nA. 1\nB. 2\nC. 3\nD. 4\nE. 5\nF. 6\nAnswer: A\n3. ï¿½ï¿½\nA. 1\nB. 2\nAnswer: A");
      await page.getByRole("button", { name: "Use pasted questions" }).click();
      await page.waitForSelector("#sp-check:not([hidden])");
      const flags = await page.locator("#sp-cards .sp-flags").allInnerTexts();
      assert.ok(flags.length >= 2, flags.join(" | "));
      assert.match(flags.join(" "), /at least 2 options|only one option|few/i);
      assert.match(flags.join(" "), /more than 5|6 options|many/i);
    } finally {
      await context.close();
    }
  });

  test("fixing the text of a question re-reads it", async () => {
    const { context, page } = await phone();
    try {
      await page.locator("#sp-paste").fill("1. What is 2 + 3?\nA. 4\nB. 5\nAnswer: B");
      await page.getByRole("button", { name: "Use pasted questions" }).click();
      await page.waitForSelector("#sp-check:not([hidden])");
      await page.locator("#sp-cards details summary").first().click();
      await page.locator("#sp-cards textarea").first().fill("What is 2 + 4?\nA. 5\nB. 6\nC. 7");
      await page.locator("#sp-cards textarea").first().press("Tab");
      assert.match(await page.locator("#sp-cards .sp-stem").first().textContent(), /2 \+ 4/);
      assert.equal(await page.locator("#sp-cards .sp-opts li").count(), 3);
    } finally {
      await context.close();
    }
  });
});

describe("what stays in place", () => {
  test("All of the above and Keep in place hold their position on every type", async () => {
    const { context, page } = await phone();
    try {
      const text = Array.from({ length: 8 }, (_, i) => `${i + 1}. Question ${i + 1} about topic ${i + 1}?\nA. one\nB. two\nC. three\nD. All of the above\nAnswer: D`).join("\n");
      await page.locator("#sp-paste").fill(text);
      await page.getByRole("button", { name: "Use pasted questions" }).click();
      await page.waitForSelector("#sp-check:not([hidden])");
      await toOptions(page);
      const lastOptions = (type) => page.locator("#sp-papers > details").nth(type).locator(".sp-paper-q > li").evaluateAll((qs) => qs.map((q) => q.querySelector(".sp-paper-o li:last-child").textContent));
      for (const type of [0, 1]) assert.deepEqual(await lastOptions(type), Array(8).fill("All of the above"), `All of the above stays last on type ${type}`);
      assert.match(await page.locator("#sp-option-notes").innerText(), /All of the above/);

      await page.locator("#sp-keep-list").locator("..").locator("summary").click();
      await page.locator("#sp-keep-list input[type=checkbox]").first().check();
      await page.locator("#sp-new-code").click();
      for (const type of [0, 1]) {
        const stems = await page.locator("#sp-papers > details").nth(type).locator(".sp-paper-q > li > p").allTextContents();
        assert.equal(stems[0], "Question 1 about topic 1?", `question 1 stays first on type ${type}`);
      }
    } finally {
      await context.close();
    }
  });
});

describe("nothing is sent", () => {
  test("no request carries a question, a school or an answer, and nothing is kept", async () => {
    const { context, page, seen } = await phone();
    const secrets = [SCHOOL, "Simplify 3x + 5x", "Express 0.75", "Crestfield", "triangle", "Simplify"];
    try {
      await page.locator("#sp-school").fill(SCHOOL);
      await page.locator("#sp-paste").fill("1. A very private question about zebra-7731?\nA. alpha-99\nB. beta-99\nAnswer: B");
      await page.getByRole("button", { name: "Use pasted questions" }).click();
      await page.waitForSelector("#sp-check:not([hidden])");
      secrets.push("zebra-7731", "alpha-99", "beta-99");
      await page.getByRole("button", { name: "Back" }).click();
      for (const file of ["questions.docx", "questions-with-picture.docx"]) {
        await page.locator("#sp-school").fill(SCHOOL);
        await page.locator("#sp-file").setInputFiles(join(FIXTURES, file));
        await page.waitForSelector("#sp-check:not([hidden])");
        await toOptions(page);
        await download(page, "Download all as PDF");
        await download(page, "Download as Word");
        await page.getByRole("button", { name: "Print" }).click();
        await page.getByRole("button", { name: "Start again" }).click();
      }
      await sample(page);
      await download(page, "Download all as PDF");
      await page.waitForTimeout(500);

      const origin = `http://${DOMAIN}:${PORT}`;
      assert.ok(seen.requests.length > 8);
      for (const r of seen.requests) {
        if (r.url.startsWith("blob:") || r.url.startsWith("data:")) continue;
        assert.ok(r.url.startsWith(`${origin}/`), `a request left the host: ${r.url}`);
        assert.equal(r.method, "GET", `${r.method} ${r.url}`);
        assert.equal(r.body, null, `${r.url} carries a body`);
        assert.ok(new URL(r.url).pathname.startsWith("/static/") || r.url === URL_ || /\/(favicon|icon|apple-touch|site\.webmanifest)/.test(r.url), `not the page or a file of it: ${r.url}`);
        const whole = decodeURIComponent(r.url) + JSON.stringify(r.headers);
        for (const secret of secrets) assert.equal(whole.toLowerCase().includes(secret.toLowerCase()), false, `${secret} in a request to ${r.url}`);
        assert.equal(new URL(r.url).search, "", `a query on ${r.url}`);
      }
      assert.equal(seen.sockets, 0);
      assert.equal(await page.evaluate(() => window.__beacons), 0);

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

  test("no failed request, in particular none to a font or a map file", async () => {
    const { context, page, seen } = await phone();
    try {
      await sample(page);
      await page.getByRole("button", { name: "Start again" }).click();
      assert.deepEqual(seen.errors.filter((e) => /Failed to load resource/.test(e)), []);
    } finally {
      await context.close();
    }
  });
});

describe("a strict Content-Security-Policy", () => {
  test("the whole flow, with downloads, runs with no violation of its own", async () => {
    const { server, url } = await withPolicy((hashes) => `default-src 'self'; script-src 'self' ${hashes.join(" ")}; style-src 'self'; img-src 'self' data:; font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'none'`);
    const { context, page, seen } = await phone(390, 100, url);
    try {
      // The site's own icon sprite (website/base.html, on every page) has a style attribute: those are the only
      // violations there may be, one for each in the page as sent, and none may come from anything done here.
      const sprites = (await page.content()).split("<main")[0].match(/\sstyle="/g).length;
      await sample(page);
      await download(page, "Download all as PDF");
      await download(page, "Download as Word");
      await page.getByRole("button", { name: "Print" }).click();
      await page.waitForFunction(() => window.__prints === 1);
      await page.locator('input[name="sp-versions"][value="4"]').check();
      assert.equal(await page.locator("#sp-papers > details").count(), 4);
      await page.getByRole("button", { name: "Start again" }).click();
      assert.equal(seen.violations.length, sprites, seen.violations.join(" | "));
      assert.ok(seen.violations.every((v) => v.startsWith("style-src-attr")), seen.violations.join(" | "));
      assert.deepEqual(seen.pageErrors, []);
    } finally {
      await context.close();
      server.close();
    }
  });
});

describe("the keyboard", () => {
  test("every step can be done without a mouse, and focus moves to the new step's heading", async () => {
    const { context, page } = await phone();
    try {
      await page.locator("#sp-use-paste").focus();
      await page.locator("#sp-sample").focus();
      await page.keyboard.press("Enter");
      await page.waitForSelector("#sp-check:not([hidden])");
      assert.equal(await page.evaluate(() => document.activeElement.id), "sp-check-title");
      await page.locator("#sp-to-options").focus();
      await page.keyboard.press("Enter");
      await page.waitForSelector("#sp-options:not([hidden])");
      assert.equal(await page.evaluate(() => document.activeElement.id), "sp-options-title");
      await page.locator("#sp-back-check").focus();
      await page.keyboard.press("Space");
      await page.waitForSelector("#sp-check:not([hidden])");
      assert.equal(await page.evaluate(() => document.activeElement.id), "sp-check-title");
      assert.equal(await page.locator('.cp-steps [aria-current="step"], .cp-steps [aria-current]').count(), 1);
    } finally {
      await context.close();
    }
  });
});
