/**
 * The share pictures of the Ibadan and Oyo State pages (`website.local`), one per
 * page, 1200 x 630 PNG, drawn from `scripts/share_image.html` with each page's
 * own headline in place of the site's and the places it serves under it.
 *
 *   node scripts/local_share.mjs
 *
 * Writes `static/website/share/<route name>.png`, which `website.views.local_page`
 * names as the page's og:image. Change a page's h1 and run it again.
 */

import { readFileSync, unlinkSync, writeFileSync } from "node:fs";
import { join } from "node:path";

import pw from "playwright";
const { chromium } = pw;

const ROOT = new URL("..", import.meta.url).pathname;
const PAGES = [
  ["site-ibadan", "School management software in Ibadan and across Oyo State"],
  ["site-ibadan-cbt", "CBT software for schools in Ibadan"],
  ["site-ibadan-results", "Result computation software in Ibadan"],
  ["site-ibadan-website", "School website design in Ibadan"],
];
const LINE = "Ibadan, Ogbomoso, Oyo, Iseyin and Saki. First term free.";

const template = readFileSync(join(ROOT, "scripts/share_image.html"), "utf8");
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1200, height: 630 }, deviceScaleFactor: 1 });
for (const [name, headline] of PAGES) {
  const html = template
    .replace(/<h1>[^<]*<\/h1>/, `<h1>${headline}</h1>`)
    .replace(/<p>[^<]*<\/p>/, `<p>${LINE}</p>`);
  const file = join(ROOT, "scripts", `.local-share-${name}.html`);
  writeFileSync(file, html);
  await page.goto(`file://${file}`);
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: join(ROOT, "static/website/share", `${name}.png`) });
  unlinkSync(file);
}
await browser.close();
