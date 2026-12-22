/**
 * The free CBT practice in a real browser: www.classnode.co/tools/cbt-practice/ (`docs/cbt-practice.md`).
 *
 * A subject test on a 320px phone with text at 130%: Start, answering, flag for review, the question
 * strip, the calculator, the network cut mid-test (answering, moving and submitting go on), a reload
 * that carries on where it was, the submit question, the result, Copy result and the review, and a page
 * that never scrolls sideways. Then the clock running out, the full mock with its subject tabs, the
 * two-column screen on a computer, and questions with pictures (a wide diagram under the stem, a picture
 * for an option with no words) at 320px with text at 130% and at 200%, fetched only when shown. And
 * questions with maths and chemistry (`docs/maths.md`): KaTeX fetched only for a paper that has some,
 * long formulas scrolling inside their own box, and the maths still drawn with the network cut.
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
async function phone(width = 320, size = 130, { clock = false, paper = paperFor } = {}) {
  const context = await browser.newContext({ viewport: { width, height: 720 }, deviceScaleFactor: 2, reducedMotion: "reduce" });
  const page = await context.newPage();
  const cdp = await context.newCDPSession(page);
  await cdp.send("Page.setFontSizes", { fontSizes: { standard: Math.round(16 * size / 100), fixed: Math.round(13 * size / 100) } });
  const seen = { papers: 0, counts: [], posts: [], errors: [], offline: false };
  page.on("pageerror", (e) => seen.errors.push(String(e)));
  page.on("request", (r) => { if (r.method() !== "GET") seen.posts.push({ url: r.url(), body: r.postData() }); });
  await page.route("**/tools/cbt-practice/paper/**", (route) => {
    seen.papers += 1;
    return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(paper(route.request().url())) });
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

/** A drawing `width` by `height` to stand in for a picture: the real ones are WebP from `practice/pictures.py`. */
const drawing = (width, height, fill) =>
  `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}"><rect width="100%" height="100%" fill="${fill}"/><circle cx="50%" cy="50%" r="30%" fill="#fff"/></svg>`;

const PICTURES = {
  stem: { width: 960, height: 480, fill: "#2a7" },
  option: { width: 400, height: 300, fill: "#c33" },
  second: { width: 640, height: 640, fill: "#36c" },
};

const pictured = (name, alt) => ({
  src: `/tools/cbt-practice/pictures/${name}.webp`, small: `/tools/cbt-practice/pictures/${name}-small.webp`,
  alt, width: PICTURES[name].width, height: PICTURES[name].height, small_width: PICTURES[name].width / 2,
});

/** The first question has a wide diagram under its stem and its own B is a picture with no words; the second, a picture. */
function picturedPaper(url) {
  const paper = paperFor(url);
  const [first, second] = paper.sections[0].items;
  first.picture = pictured("stem", "A plant cell with its wall, membrane, nucleus and vacuole labelled");
  const b = first.options.find((o) => o.index === 1);
  b.text = "";
  b.picture = pictured("option", "A thin line just inside the cell wall");
  second.picture = pictured("second", "A square diagram");
  return paper;
}

describe("questions with pictures", () => {
  for (const size of [130, 200]) {
    test(`a picture under the stem and in an option fits a 320px phone with text at ${size}%, and comes when its question does`, async () => {
      const { context, page, seen } = await phone(320, size, { paper: picturedPaper });
      const asked = [];
      await page.route("**/tools/cbt-practice/pictures/**", (route) => {
        const name = route.request().url().match(/pictures\/(\w+?)(-small)?\.webp$/)[1];
        asked.push(name);
        const p = PICTURES[name];
        return route.fulfill({ status: 200, contentType: "image/svg+xml", body: drawing(p.width, p.height, p.fill) });
      });
      try {
        await page.goto(`${SITE}/tools/cbt-practice/biology/`);
        assert.deepEqual(asked, [], "no picture with the page");
        await page.getByRole("button", { name: "Start the test" }).click();
        await page.waitForSelector('[data-state="exam"]');
        const stem = page.locator(".sit-question .sit-picture");
        await stem.evaluate((img) => img.decode());
        assert.equal(await stem.getAttribute("alt"), "A plant cell with its wall, membrane, nucleus and vacuole labelled");
        assert.equal(await stem.getAttribute("loading"), "lazy");
        const option = page.locator('.sit-option[data-option="1"] img.sit-option-picture');
        await option.scrollIntoViewIfNeeded();
        await option.evaluate((img) => img.decode());
        assert.equal(await option.getAttribute("alt"), "A thin line just inside the cell wall");
        assert.ok(!asked.includes("second"), "the second question's picture waits for its question");
        // Each picture is inside its card and its button, and scaled to fit, its shape kept.
        const fit = await page.evaluate(() => {
          const box = (el) => el.getBoundingClientRect();
          const img = document.querySelector(".sit-question .sit-picture");
          const card = document.querySelector(".sit-question");
          const opt = document.querySelector('.sit-option[data-option="1"]');
          const pic = opt.querySelector("img");
          return {
            stem: [box(img).left >= box(card).left, box(img).right <= box(card).right + 0.5, Math.abs(box(img).width / box(img).height - 2) < 0.02],
            option: [box(pic).left >= box(opt).left, box(pic).right <= box(opt).right + 0.5, Math.abs(box(pic).width / box(pic).height - 4 / 3) < 0.02],
            width: document.documentElement.clientWidth,
            stemWidth: box(img).width,
          };
        });
        assert.deepEqual(fit.stem, [true, true, true], JSON.stringify(fit));
        assert.deepEqual(fit.option, [true, true, true], JSON.stringify(fit));
        assert.ok(fit.stemWidth > fit.width * 0.6, `the diagram is drawn as wide as the card allows ${JSON.stringify(fit)}`);
        await noSideways(page, "the exam with pictures");
        await everyButtonFits(page, ".sit-bar .btn, .sit-option", "the exam with pictures");
        await page.screenshot({ path: join(OUT, `pictures-exam-320-${size}.png`), fullPage: true });

        // The picture option is chosen by tapping its picture, and kept like any other.
        await option.click();
        assert.equal((await kept(page, "cbt-practice:subject:biology")).answers["1000"], 1);
        await page.locator(".sit-bar").getByRole("button", { name: /Next/ }).click();
        await page.waitForSelector("text=Question 2 of 40");
        // The picture is lazy, and `decode()` asked before its load has started is refused
        // (`EncodingError` in Chromium 141), though it then loads: wait for the load first.
        await page.waitForFunction(() => {
          const img = document.querySelector(".sit-question .sit-picture");
          return img.complete && img.naturalWidth > 0;
        });
        await page.locator(".sit-question .sit-picture").evaluate((img) => img.decode());
        assert.ok(asked.includes("second"));

        await page.getByRole("button", { name: "Submit test" }).click();
        await page.getByRole("alertdialog").getByRole("button", { name: "Submit", exact: true }).click();
        await page.waitForSelector('[data-state="results"]');
        const review = page.locator(".practice-review-item").first();
        assert.equal(await review.locator(".sit-picture").getAttribute("alt"), "A plant cell with its wall, membrane, nucleus and vacuole labelled");
        assert.equal(await review.locator(".sit-option-picture").getAttribute("alt"), "A thin line just inside the cell wall");
        assert.match(await review.textContent(), /\(correct answer\)/);
        await review.locator(".sit-option-picture").scrollIntoViewIfNeeded();
        const inside = await review.evaluate((item) => [...item.querySelectorAll("img")].map((img) => {
          const [a, b] = [img.getBoundingClientRect(), item.getBoundingClientRect()];
          return a.left >= b.left && a.right <= b.right + 0.5 && a.width > 0;
        }));
        assert.deepEqual(inside, [true, true], "the review's pictures fit their card");
        // At 200% the score table above is wider than the phone, with or without pictures; 130% is the standard (#368).
        if (size === 130) await noSideways(page, "the result with pictures");
        await page.screenshot({ path: join(OUT, `pictures-result-320-${size}.png`) });
        assert.deepEqual(seen.errors, []);
      } finally {
        await context.close();
      }
    });
  }
});

/** The first question has a fraction, a long line of its own, roots, chemistry, a price and a bad formula. */
function mathsPaper(url) {
  const paper = paperFor(url);
  const [first, second] = paper.sections[0].items;
  first.stem = "A trader pays $5 (\u20a61,500) for \\(\\frac{3}{4}\\) kg. Evaluate:\n"
    + "\\[x = \\frac{-b \\pm \\sqrt{b^2 - 4ac}}{2a} + \\int_0^{10} (3t^2 + 2t + 1)\\,dt + \\sum_{n=1}^{20} n^2 + 9.8\\,\\mathrm{m\\,s^{-2}}\\]";
  const said = ["\\(\\sqrt[3]{27}\\)", "\\(\\ce{2H2 + O2 -> 2H2O}\\)", "\\(10^{-3}\\,\\mathrm{mol\\,dm^{-3}}\\)", "\\(\\frac{1}{\\) kept as typed"];
  first.options = first.options.map((option) => ({ ...option, text: said[option.index] }));
  first.explanation = "Because \\(x^2 + y^2 = r^2\\).";
  second.stem = "What is \\(\\sqrt{x^2}\\)?";
  return paper;
}

describe("questions with maths", () => {
  for (const size of [130, 200]) {
    test(`maths and chemistry fit a 320px phone with text at ${size}%, and are drawn with the network cut`, async () => {
      const { context, page, seen, offline } = await phone(320, size, { paper: mathsPaper });
      const asked = [];
      page.on("request", (r) => { if (r.url().includes("/katex/")) asked.push(r.url()); });
      try {
        await page.goto(`${SITE}/tools/cbt-practice/biology/`);
        await page.waitForSelector('#practice [data-state="ready"]');
        assert.deepEqual(asked, [], "nothing of KaTeX with the page");
        await page.getByRole("button", { name: "Start the test" }).click();
        await page.waitForSelector('[data-state="exam"]');
        await page.waitForSelector(".sit-question .maths-display .katex");
        await offline(true);

        const drawn = await page.evaluate(() => {
          const stem = document.querySelector(".sit-question");
          const line = stem.querySelector(".maths-display > .katex-display");
          const card = stem.getBoundingClientRect();
          const box = line.getBoundingClientRect();
          return {
            inside: box.left >= card.left && box.right <= card.right + 0.5,
            scrolls: line.scrollWidth > line.clientWidth && getComputedStyle(line).overflowX === "auto",
            mathml: stem.querySelectorAll(".katex-mathml math").length,
            options: document.querySelectorAll(".sit-option .katex").length,
            text: stem.textContent,
            raw: [...document.querySelectorAll(".sit-option-text")].map((o) => o.textContent).filter((t) => t.includes("kept as typed")),
          };
        });
        assert.equal(drawn.inside, true, JSON.stringify(drawn));
        assert.equal(drawn.scrolls, true, "the long line scrolls in its own box");
        assert.equal(drawn.mathml, 5, "the stem's two and the options' three, each with its MathML for a screen reader");
        assert.equal(drawn.options, 3);
        assert.match(drawn.text, /A trader pays \$5 \(\u20a61,500\) for/);
        assert.equal(drawn.raw.length, 1);
        assert.ok(drawn.raw[0].endsWith("\\(\\frac{1}{\\) kept as typed"), "the formula that will not draw is shown as typed");
        assert.ok(await page.evaluate(() => document.fonts.check('16px KaTeX_Main')), "its fonts came before the network went");
        await noSideways(page, "the exam with maths");
        await everyButtonFits(page, ".sit-bar .btn", "the exam with maths");
        await page.screenshot({ path: join(OUT, `maths-exam-320-${size}.png`), fullPage: true });

        // The next question's maths is drawn with no network at all.
        await page.locator(".sit-option").nth(2).click();
        await page.locator(".sit-bar").getByRole("button", { name: /Next/ }).click();
        await page.waitForSelector(".sit-question .katex .sqrt");
        await page.getByRole("button", { name: "Submit test" }).click();
        await page.getByRole("alertdialog").getByRole("button", { name: "Submit", exact: true }).click();
        await page.waitForSelector('[data-state="results"]');
        const review = page.locator(".practice-review-item").first();
        assert.ok((await review.locator(".katex").count()) >= 5, "the review draws the stem, options and explanation");
        if (size === 130) await noSideways(page, "the result with maths");
        await review.screenshot({ path: join(OUT, `maths-review-320-${size}.png`) });
        assert.deepEqual(seen.errors, []);
      } finally {
        await context.close();
      }
    });
  }
});
