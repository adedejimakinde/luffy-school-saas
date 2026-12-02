/**
 * The free CBT practice in a real browser: www.classnode.co/tools/cbt-practice/ (`docs/cbt-practice.md`).
 *
 * A subject test on a 320px phone with text at 130%: Start, answering, flag for review, the question
 * strip, the calculator, the network cut mid-test (answering, moving and submitting go on), a reload
 * that carries on where it was, the submit question, the result, Copy result and the review, and a page
 * that never scrolls sideways. Then the clock running out, the full mock with its subject tabs, and the
 * two-column screen on a computer.
 *
 * The paper and the count are answered here (`page.route`): the demo has no live practice question,
 * and the server's side of both is `practice/tests/`. So the test reads the public site and writes
 * nothing, and shares the demo with the other files here (`.github/scripts/run-screens.sh`).
 */

import assert from "node:assert/strict";
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { after, before, describe, test } from "./timed.js";

import { chromium } from "playwright";

const DOMAIN = process.env.SCREENS_DOMAIN || "classnode.test";
const PORT = process.env.SCREENS_PORT || "8000";
const OUT = join(process.env.SCREENS_OUT || "screens", "cbt-practice");
const SITE = `http://${DOMAIN}:${PORT}`;

const NAMES = { "use-of-english": "Use of English", physics: "Physics", chemistry: "Chemistry", biology: "Biology", economics: "Economics" };

/** `n` questions in `subject`; the answer is each question's own C, and a long stem now and then to wrap. */
function section(subject, n, start) {
  return {
    subject,
    name: NAMES[subject],
    items: Array.from({ length: n }, (_, i) => ({
      id: start + i,
      topic: "Practice topic",
      stem: i % 5 === 0
        ? `${NAMES[subject]} question ${i + 1}: a longer question about photosynthesis, chlorophyll and the light reactions that has to wrap on a small phone`
        : `${NAMES[subject]} question ${i + 1}`,
      options: [3, 0, 2, 1].map((index) => ({ index, text: `Option ${"ABCD"[index]} of question ${i + 1}` })),
      answer: 2,
      explanation: `Option C is right for question ${i + 1}.`,
    })),
  };
}

function paperFor(url) {
  const query = new URL(url).searchParams;
  const subjects = (query.get("subjects") || "").split(",");
  const sections = subjects.map((s, i) => section(s, s === "use-of-english" ? 60 : 40, 1000 * (i + 1)));
  const total = sections.reduce((n, s) => n + s.items.length, 0);
  return { mode: query.get("mode"), sections, seconds: total * 40 };
}

let browser;

before(async () => {
  mkdirSync(OUT, { recursive: true });
  browser = await chromium.launch({ args: [`--host-resolver-rules=MAP *.${DOMAIN} 127.0.0.1, MAP ${DOMAIN} 127.0.0.1`] });
});
after(async () => { await browser?.close(); });

/** A phone `width` wide with text at `size` percent; the paper and the count answered here. */
async function phone(width = 320, size = 130, { clock = false } = {}) {
  const context = await browser.newContext({ viewport: { width, height: 720 }, deviceScaleFactor: 2, reducedMotion: "reduce" });
  const page = await context.newPage();
  const cdp = await context.newCDPSession(page);
  await cdp.send("Page.setFontSizes", { fontSizes: { standard: Math.round(16 * size / 100), fixed: Math.round(13 * size / 100) } });
  const seen = { papers: 0, counts: [], posts: [], errors: [], offline: false };
  page.on("pageerror", (e) => seen.errors.push(String(e)));
  page.on("request", (r) => { if (r.method() !== "GET") seen.posts.push({ url: r.url(), body: r.postData() }); });
  await page.route("**/tools/cbt-practice/paper/**", (route) => {
    seen.papers += 1;
    return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(paperFor(route.request().url())) });
  });
  await page.route("**/tools/cbt-practice/count/", (route) => {
    // A routed request is answered here even with the context offline, so the cut is ours to make.
    if (seen.offline) return route.abort("internetdisconnected");
    seen.counts.push(JSON.parse(route.request().postData()));
    return route.fulfill({ status: 204 });
  });
  await page.addInitScript(() => {
    // Served over plain http here, which has no clipboard: it is stood in for.
    window.__copied = null;
    Object.defineProperty(navigator, "clipboard", { value: { writeText: async (text) => { window.__copied = text; } } });
  });
  if (clock) await page.clock.install({ time: new Date("2026-12-02T09:00:00Z") });
  const offline = async (on) => {
    seen.offline = on;
    await context.setOffline(on);
  };
  return { context, page, seen, offline };
}

async function noSideways(page, label) {
  const [scroll, width] = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
  assert.ok(scroll <= width, `${label}: the page scrolls sideways (${scroll}px of content in ${width}px)`);
}

async function everyButtonFits(page, selector, label) {
  const boxes = await page.locator(selector).evaluateAll((els) => els.filter((e) => e.offsetParent).map((e) => {
    const r = e.getBoundingClientRect();
    return { text: e.textContent.trim(), left: r.left, right: r.right, width: r.width, scroll: e.scrollWidth, client: e.clientWidth };
  }));
  const width = await page.evaluate(() => document.documentElement.clientWidth);
  for (const box of boxes) {
    assert.ok(box.left >= 0 && box.right <= width + 0.5, `${label}: "${box.text}" leaves the screen ${JSON.stringify(box)}`);
    assert.ok(box.scroll <= box.client + 1, `${label}: "${box.text}" is cut off ${JSON.stringify(box)}`);
  }
}

const kept = (page, key) => page.evaluate((k) => JSON.parse(localStorage.getItem(k) || "null"), key);

describe("one subject on a 320px phone with text at 130%", () => {
  test("start, answer, flag, calculate, lose the network, reload, submit, and review", async () => {
    const { context, page, seen, offline } = await phone(320, 130);
    try {
      const response = await page.goto(`${SITE}/tools/cbt-practice/biology/`);
      assert.equal(response.status(), 200);
      await page.waitForSelector('#practice [data-state="ready"] [data-action="start"]:not([disabled])');
      assert.match(await page.locator("main").innerText(), /JAMB-style practice\. Classnode is not affiliated with JAMB\./);
      await noSideways(page, "the page");
      await page.screenshot({ path: join(OUT, "subject-ready-320-130.png"), fullPage: true });

      await page.getByRole("button", { name: "Start the test" }).click();
      await page.waitForSelector('[data-state="exam"]');
      assert.equal(seen.papers, 1);
      assert.equal(await page.locator(".site-head").isVisible(), false, "the test is the page");
      assert.match(await page.locator(".sit-timer-value").first().textContent(), /^26:(40|39|38)$/);
      await noSideways(page, "the exam");
      await everyButtonFits(page, ".sit-bar .btn, .sit-question-head .sit-flag, .sit-option", "the exam");

      // Answer the first, flag it, then the bar's Next.
      await page.locator(".sit-option").nth(2).click(); // drawn third: its own C, right
      await page.getByRole("button", { name: "Flag for review" }).click();
      await page.locator(".sit-bar").getByRole("button", { name: /Next/ }).click();
      await page.waitForSelector("text=Question 2 of 40");
      assert.match(await page.locator(".sit-strip .tile").first().getAttribute("aria-label"), /answered, flagged for review/);

      // The calculator, from the bar: 12 × 3 = 36.
      await page.locator(".sit-bar").getByRole("button", { name: /Calculator/ }).click();
      for (const key of ["1", "2", "Times", "3", "Equals"]) await page.locator(".sit-calc").getByRole("button", { name: key, exact: true }).click();
      assert.equal(await page.locator(".sit-calc-shown").textContent(), "36");
      await noSideways(page, "the calculator");
      await page.screenshot({ path: join(OUT, "subject-calculator-320-130.png") });
      await page.locator(".sit-calc").getByRole("button", { name: "Close" }).click();

      // The network drops: answering and moving go on, and every choice is kept on the device.
      await offline(true);
      await page.waitForSelector(".sit-banner-offline");
      for (let i = 0; i < 5; i += 1) {
        await page.locator(".sit-option").nth(i < 3 ? 2 : 0).click();
        await page.locator(".sit-bar").getByRole("button", { name: /Next/ }).click();
      }
      await page.locator(".sit-strip .tile", { hasText: /^3$/ }).click();
      await page.waitForSelector("text=Question 3 of 40");
      const keptOffline = await kept(page, "cbt-practice:subject:biology");
      assert.equal(Object.keys(keptOffline.answers).length, 6);
      assert.equal(keptOffline.flags.length, 1);
      await page.screenshot({ path: join(OUT, "subject-offline-320-130.png") });

      // Back online, a reload carries on where it was, and the paper is not asked for again.
      await offline(false);
      await page.reload();
      await page.waitForSelector('[data-state="exam"]');
      await page.waitForSelector("text=Question 3 of 40");
      assert.match(await page.locator(".sit-progress").textContent(), /Answered 6 of 40.*Flagged 1/);
      assert.equal(seen.papers, 1);

      // Offline again for the submit: the question, then the result, with no network at all.
      await offline(true);
      await page.getByRole("button", { name: "Submit test" }).click();
      const dialog = page.getByRole("alertdialog");
      assert.match(await dialog.textContent(), /You have 34 unanswered and 1 flagged questions\. Submit anyway\?/);
      await dialog.getByRole("button", { name: "Submit", exact: true }).click();
      await page.waitForSelector('[data-state="results"]');
      assert.equal(await page.locator(".site-head").isVisible(), true);
      assert.equal(await page.locator(".practice-total-figure").textContent(), "10"); // 4 of 40
      assert.match(await page.locator(".practice-scores tbody").textContent(), /Biology\s*4 of 40\s*10\/100/);
      assert.match(await page.locator(".practice-time").textContent(), /Time used: \d\d:\d\d of 26:40/);
      assert.equal(await page.locator(".practice-review-item").count(), 40);
      assert.match(await page.locator(".practice-review-item").first().textContent(), /Correct.*Answer: C\. Option C is right for question 1\./s);
      assert.match(await page.locator(".practice-cta").textContent(), /Want this for your SSS 3 class\?.*First term free\./s);
      assert.equal(await page.locator(".practice-cta a").getAttribute("href"), "/cbt-software-for-schools/");
      await noSideways(page, "the result");
      await everyButtonFits(page, ".practice-results .btn", "the result");

      await page.getByRole("button", { name: "Copy result" }).click();
      const copied = await page.evaluate(() => window.__copied);
      assert.match(copied, /^My JAMB-style CBT practice result on Classnode\nBiology: 10\/100 \(4 of 40 correct\)\nTime used: \d\d:\d\d of 26:40\nPractise free at www\.classnode\.co\/tools\/cbt-practice\/$/);
      await page.getByRole("button", { name: /Wrong or blank/ }).click();
      assert.equal(await page.locator(".practice-review-item").count(), 36);
      await page.screenshot({ path: join(OUT, "subject-result-320-130.png"), fullPage: true });

      // The finished count waited for the network, and nothing else was ever sent.
      assert.deepEqual(seen.counts.map((c) => c.event), ["started"]);
      await offline(false);
      await page.evaluate(() => window.dispatchEvent(new Event("online")));
      await page.waitForFunction(() => !localStorage.getItem("cbt-practice:counts"));
      assert.deepEqual(seen.counts, [
        { event: "started", mode: "subject", subjects: ["biology"] },
        { event: "finished", mode: "subject", subjects: ["biology"] },
      ]);
      assert.ok(seen.posts.every((p) => p.url.endsWith("/tools/cbt-practice/count/")), JSON.stringify(seen.posts));
      assert.deepEqual(seen.errors, []);
    } finally {
      await context.close();
    }
  });

  test("at 00:00 the test submits itself", async () => {
    const { context, page } = await phone(320, 130, { clock: true });
    try {
      await page.goto(`${SITE}/tools/cbt-practice/physics/`);
      await page.getByRole("button", { name: "Start the test" }).click();
      await page.waitForSelector('[data-state="exam"]');
      await page.locator(".sit-option").nth(2).click();
      await page.clock.fastForward("22:00");
      await page.waitForSelector(".sit-banner-warn");
      await page.clock.fastForward("05:00");
      await page.waitForSelector('[data-state="results"]');
      assert.match(await page.locator("#practice-results-title").textContent(), /Time is up/);
      assert.match(await page.locator(".practice-time").textContent(), /26:40 of 26:40/);
      assert.equal(await page.locator(".practice-total-figure").textContent(), "3"); // 1 of 40
    } finally {
      await context.close();
    }
  });
});

describe("the full mock", () => {
  test("three subjects with English, its tabs, and a total out of 400, at 320px with text at 130%", async () => {
    const { context, page, seen } = await phone(320, 130);
    try {
      await page.goto(`${SITE}/tools/cbt-practice/mock/`);
      await page.waitForSelector('#practice [data-state="ready"]');
      assert.equal(await page.getByRole("button", { name: "Start the mock" }).isDisabled(), true);
      for (const name of ["Physics", "Chemistry", "Biology"]) await page.getByLabel(name, { exact: true }).check();
      assert.equal(await page.getByLabel("Economics", { exact: true }).isDisabled(), true);
      await noSideways(page, "the picker");
      await page.screenshot({ path: join(OUT, "mock-ready-320-130.png"), fullPage: true });
      await page.getByRole("button", { name: "Start the mock" }).click();
      await page.waitForSelector('[data-state="exam"]');
      assert.match(await page.locator(".sit-timer-value").first().textContent(), /^(2:00:00|1:59:5\d)$/);
      assert.equal(await page.locator(".practice-tab").count(), 4);
      assert.equal(await page.locator(".sit-strip .tile").count(), 60);
      await noSideways(page, "the mock");
      await everyButtonFits(page, ".practice-tab, .sit-bar .btn", "the mock");
      await page.screenshot({ path: join(OUT, "mock-exam-320-130.png") });
      await page.locator(".practice-tab", { hasText: "Chemistry" }).click();
      await page.waitForSelector("text=Chemistry: Question 1 of 40");
      assert.equal(await page.locator(".sit-strip .tile").count(), 40);
      await page.locator(".sit-option").nth(2).click();
      await page.getByRole("button", { name: "Submit test" }).click();
      await page.getByRole("alertdialog").getByRole("button", { name: "Submit", exact: true }).click();
      await page.waitForSelector('[data-state="results"]');
      assert.match(await page.locator(".practice-total").textContent(), /^3\/400$/);
      assert.match(await page.locator(".practice-scores tfoot").textContent(), /Total\s*1 of 180\s*3\/400/);
      await noSideways(page, "the mock's result");
      assert.deepEqual(seen.counts[0], { event: "started", mode: "mock", subjects: ["use-of-english", "physics", "chemistry", "biology"] });
    } finally {
      await context.close();
    }
  });
});

describe("on a computer", () => {
  test("the school's two columns: the question, and the grid with its legend", async () => {
    const context = await browser.newContext({ viewport: { width: 1280, height: 860 }, deviceScaleFactor: 2 });
    const page = await context.newPage();
    await page.route("**/tools/cbt-practice/paper/**", (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(paperFor(route.request().url())) }));
    await page.route("**/tools/cbt-practice/count/", (route) => route.fulfill({ status: 204 }));
    try {
      await page.goto(`${SITE}/tools/cbt-practice/use-of-english/`);
      await page.getByRole("button", { name: "Start the test" }).click();
      await page.waitForSelector('[data-state="exam"]');
      assert.equal(await page.locator(".sit-grid .tile").count(), 60);
      assert.equal(await page.locator(".sit-legend").isVisible(), true);
      assert.equal(await page.locator(".sit-keys").isVisible(), true);
      await page.keyboard.press("c");
      await page.keyboard.press("n");
      await page.waitForSelector("text=Question 2 of 60");
      assert.match(await page.locator(".sit-progress").textContent(), /Answered 1 of 60/);
      await page.screenshot({ path: join(OUT, "subject-exam-1280.png") });
    } finally {
      await context.close();
    }
  });
});
