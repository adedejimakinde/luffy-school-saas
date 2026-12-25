/**
 * The public site on the phones people hold, upright and on their side: the iPhones from the first SE
 * to the largest Pro Max, the Androids from a folding phone's outer screen to a big Galaxy, and the
 * tablets either way up.
 *
 * At each size nothing makes the page wider than the screen (a phone zooms the whole page out to fit
 * whatever sticks out, so 24px at the edge shrinks every word), no words are cut by the screen or by a
 * box, a field's words are 16px (an iPhone zooms in on a smaller one and stays there), and what a thumb
 * presses is 44px tall. Then the header's menu: every link in it can be reached on the shortest screen,
 * and it opens and shuts on an iPhone too old for popovers.
 *
 * `phone_width.test.js` asks the first of the whole product, at 320px and with large text. Read only.
 */

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { after, before, describe, test } from "./timed.js";

import { chromium } from "playwright";

const DOMAIN = process.env.SCREENS_DOMAIN || "classnode.test";
const PORT = process.env.SCREENS_PORT || "8000";
const SITE = `http://${DOMAIN}:${PORT}`;

/** Every public page but the practice's other subjects and the blog's posts, which are drawn as these are. */
const PAGES = [
  "/", "/pricing/", "/result-computation-software/", "/cbt-software-for-schools/", "/school-result-checker/",
  "/school-fees-management-software/", "/school-website-design/", "/school-management-software-lagos/",
  "/excel-vs-school-software/", "/school-accounting-software/", "/school-admission-software/",
  "/school-timetable-software/", "/school-attendance-software/", "/student-id-card-maker/", "/school-management-app/",
  "/nursery-primary-school-management-software/", "/best-school-management-software-nigeria/", "/ibadan/",
  "/ibadan/cbt-software-for-schools/", "/ibadan/result-computation-software/", "/ibadan/school-website-design/",
  "/cbt-centre-setup/", "/tools/", "/tools/class-position-calculator/", "/tools/exam-paper-shuffler/",
  "/tools/school-result-sheet-template/", "/tools/report-sheet-comments/", "/tools/cbt-practice/",
  "/tools/cbt-practice/mock/", "/tools/cbt-practice/mathematics/", "/faq/", "/about/", "/facts/", "/blog/",
  "/privacy/", "/terms/",
];

const UPRIGHT = [
  [280, 653, "a folding phone, shut"], [320, 568, "the first iPhone SE"], [344, 882, "a Galaxy Fold, shut"],
  [360, 640, "a small Android"], [375, 667, "iPhone 6 to 8 and SE"], [390, 844, "iPhone 12 to 16"],
  [402, 874, "iPhone 16 Pro and 17"], [412, 915, "a Pixel or a Galaxy"], [430, 932, "iPhone 15 Plus"],
  [440, 956, "iPhone Pro Max"],
];
const ON_ITS_SIDE = [
  [568, 320, "the first iPhone SE"], [667, 375, "iPhone 8"], [750, 390, "iPhone 14, inside its notch"],
  [844, 390, "iPhone 14"], [915, 412, "a Pixel"], [956, 440, "iPhone Pro Max"],
];
const TABLETS = [[768, 1024, "an iPad"], [820, 1180, "an iPad Air"], [1024, 768, "an iPad on its side"], [1180, 820, "an iPad Air on its side"]];

/** What a reader would trip over at the width the page has now. Pure. */
function faults() {
  const root = document.documentElement;
  const wide = root.clientWidth;
  const problems = [];
  const name = (el) => `${el.tagName.toLowerCase()}${el.id ? `#${el.id}` : ""} "${(el.textContent || "").trim().replace(/\s+/g, " ").slice(0, 32)}"`;
  if (root.scrollWidth > wide) problems.push(`${root.scrollWidth}px of page in ${wide}px of screen`);
  // Read out and not drawn (a skip link, a label for a screen reader), so never too wide or too small.
  const unseen = (el) => {
    for (let at = el; at && at !== document.body; at = at.parentElement) {
      const style = getComputedStyle(at);
      if (/absolute|fixed/.test(style.position) && (parseFloat(style.width) <= 1.5 || parseFloat(style.height) <= 1.5)) return true;
    }
    return false;
  };
  const shown = (el) => el.checkVisibility({ visibilityProperty: true, opacityProperty: true });

  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const range = document.createRange();
  while (walk.nextNode()) {
    const el = walk.currentNode.parentElement;
    if (!walk.currentNode.data.trim() || !el || el.closest("svg, script, style, option, .skip") || !shown(el)) continue;
    let box = null;
    let scrolls = false;
    for (let at = el; at && at !== document.body; at = at.parentElement) {
      const across = getComputedStyle(at).overflowX;
      if (/auto|scroll/.test(across) && at.scrollWidth > at.clientWidth + 1) scrolls = true;
      if (!box && /hidden|clip/.test(across)) box = at;
    }
    if (scrolls) continue;
    range.selectNodeContents(walk.currentNode);
    const edge = box?.getBoundingClientRect();
    for (const line of range.getClientRects()) {
      if (line.width < 2 || line.height < 2) continue;
      const cut = line.right > wide + 1 || line.left < -1 || (edge && (line.right > edge.right + 1.5 || line.left < edge.left - 1.5));
      if (cut && !unseen(el)) { problems.push(`words cut: ${name(el)}`); break; }
    }
  }

  for (const el of document.querySelectorAll("a[href], button, input:not([type=hidden]), select, textarea, summary")) {
    if (el.closest("svg, .skip") || !shown(el) || unseen(el)) continue;
    const style = getComputedStyle(el);
    if (el.matches("input:not([type=checkbox], [type=radio], [type=range], [type=file]), select, textarea") && parseFloat(style.fontSize) < 16) {
      problems.push(`an iPhone zooms in on ${name(el)}, ${style.fontSize}`);
    }
    // A link in a sentence is as tall as its line; one that covers its card or its row is as tall as that.
    if (el.tagName === "A" && style.display === "inline") continue;
    const over = getComputedStyle(el, "::after");
    const label = el.matches("[type=checkbox], [type=radio]") ? el.closest("label") || document.querySelector(`label[for="${el.id}"]`) : null;
    const tall = Math.max(el.getBoundingClientRect().height, label?.getBoundingClientRect().height ?? 0,
      over.content !== "none" && over.position === "absolute" ? parseFloat(over.height) || 0 : 0);
    if (tall < 43.4) problems.push(`${Math.round(tall)}px tall for a thumb: ${name(el)}`);
  }
  return problems;
}

let browser;

async function phone(width = 390, height = 844) {
  const context = await browser.newContext({ viewport: { width, height }, hasTouch: true, isMobile: true, reducedMotion: "reduce" });
  return { context, page: await context.newPage() };
}

before(async () => {
  browser = await chromium.launch({
    args: ["--font-render-hinting=full", `--host-resolver-rules=MAP *.${DOMAIN} 127.0.0.1, MAP ${DOMAIN} 127.0.0.1`],
  });
});

after(async () => {
  await browser?.close();
});

describe("every public page on every phone, upright and on its side", () => {
  for (const path of PAGES) {
    test(path, async () => {
      const { context, page } = await phone();
      try {
        const response = await page.goto(`${SITE}${path}`);
        assert.equal(response.status(), 200, path);
        await page.evaluate(() => document.fonts.ready);
        const found = [];
        for (const [width, height, held] of [...UPRIGHT, ...ON_ITS_SIDE, ...TABLETS]) {
          await page.setViewportSize({ width, height });
          found.push(...(await page.evaluate(faults)).map((fault) => `${held}, ${width}px: ${fault}`));
        }
        assert.deepEqual(found, []);
      } finally {
        await context.close();
      }
    });
  }

  test("the list above has every page the sitemap has", async () => {
    const { context, page } = await phone();
    try {
      await page.goto(`${SITE}/faq/`);
      const listed = await page.evaluate(async () => {
        const maps = await Promise.all(["/sitemap-pages.xml", "/sitemap-tools.xml"].map((at) => fetch(at).then((r) => r.text())));
        return maps.join("").match(/<loc>[^<]+/g).map((loc) => new URL(loc.slice(5)).pathname);
      });
      const practice = /^\/tools\/cbt-practice\/(?!mock\/|mathematics\/)[a-z-]+\/$/;
      assert.deepEqual(listed.filter((at) => !PAGES.includes(at) && !practice.test(at)), []);
    } finally {
      await context.close();
    }
  });
});

describe("the header's menu on a phone", () => {
  for (const [width, height, held] of [[320, 454, "the first iPhone SE, under Safari's bars"], [568, 232, "the same on its side"], [844, 340, "iPhone 14 on its side"]]) {
    test(`every link in it can be reached: ${held}, ${width} by ${height}`, async () => {
      const { context, page } = await phone(width, height);
      try {
        await page.goto(`${SITE}/pricing/`);
        await page.locator(".menu-toggle").tap();
        const lost = await page.evaluate(() => [...document.querySelectorAll("#site-menu a")].filter((link) => {
          link.scrollIntoView({ block: "nearest" });
          const box = link.getBoundingClientRect();
          return !link.contains(document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2));
        }).map((link) => link.textContent.trim()));
        assert.deepEqual(lost, []);
        // On its side it stands three across, so nothing in it waits below the screen.
        if (width > 600) assert.equal(await page.locator("#site-menu").evaluate((menu) => menu.scrollHeight - menu.clientHeight), 0);
      } finally {
        await context.close();
      }
    });
  }

  test("it opens and shuts on an iPhone before iOS 17, which has no popovers", async () => {
    const { context, page } = await phone(375, 667);
    try {
      // What such a phone does not have, taken away from this one: the property, the attribute and the selector.
      await page.addInitScript(() => {
        for (const key of ["popover", "showPopover", "hidePopover", "togglePopover"]) delete HTMLElement.prototype[key];
        new MutationObserver(() => document.querySelectorAll("[popover]").forEach((el) => el.removeAttribute("popover")))
          .observe(document, { childList: true, subtree: true });
      });
      const sheet = readFileSync(new URL("../../static/website/website.css", import.meta.url), "utf8");
      await page.route(/\/static\/website\/website\.[^/]*css/, (route) => route.fulfill({
        contentType: "text/css", body: sheet.replaceAll(":popover-open", ":not-on-this-phone").replace(/url\([^)]*\)/g, "none"),
      }));
      const wrong = [];
      page.on("pageerror", (error) => wrong.push(error.message));
      await page.goto(`${SITE}/pricing/`);
      const menu = page.locator("#site-menu");
      const button = page.locator(".menu-toggle");
      assert.equal(await menu.isVisible(), false, "open before anybody asked");
      await button.tap();
      assert.equal(await menu.isVisible(), true, "the button does not open it");
      await button.tap();
      assert.equal(await menu.isVisible(), false, "the button does not shut it");
      await button.tap();
      await menu.getByRole("link", { name: "About" }).tap();
      await page.waitForURL(`${SITE}/about/`);
      assert.deepEqual(wrong, []);
    } finally {
      await context.close();
    }
  });
});
