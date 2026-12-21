/**
 * The share picture of the CBT centre setup page (`website.cbt_centre`), 1200 x 630 PNG:
 * the page's hero drawing (the CBT room) and its headline on a light blue ground, drawn with the site's
 * stylesheets under reduced motion, so the drawing is the finished one (every screen lit).
 *
 *   node scripts/centre_share.mjs
 *
 * Writes `static/website/share/site-cbt-centre.png` (then reduced to 128 colours with Pillow's
 * `quantize`, which keeps it near 60 KB), which `website.views.cbt_centre_setup`
 * names as the page's og:image. Run it again when `H1` in `website/cbt_centre.py` or the
 * drawing (`scripts/centre_art.py`, `website/templates/website/parts/centre_hero.svg.html`) changes.
 */

import { readFileSync, unlinkSync, writeFileSync } from "node:fs";
import { join } from "node:path";

import pw from "playwright";
const { chromium } = pw;

const ROOT = new URL("..", import.meta.url).pathname;
const part = readFileSync(join(ROOT, "website/templates/website/parts/centre_hero.svg.html"), "utf8");
const svg = part.match(/<svg class="cc-hero-svg"[\s\S]*?<\/svg>/)[0].replace(/ role="img" aria-label="[^"]*"/, ' aria-hidden="true"');
const headline = readFileSync(join(ROOT, "website/cbt_centre.py"), "utf8").match(/^H1 = "([^"]*)"/m)[1];
const html = `<!doctype html>
<html lang="en"><meta charset="utf-8">
<link rel="stylesheet" href="file://${ROOT}static/web/design.css">
<link rel="stylesheet" href="file://${ROOT}static/website/centre.css">
<style>
* { box-sizing: border-box; }
html, body { margin: 0; }
body { width: 1200px; height: 630px; overflow: hidden; display: grid; grid-template-columns: 5fr 7fr; gap: 40px; align-items: center;
  padding: 0 56px 0 72px; background: color-mix(in srgb, var(--brand) 7%, var(--card)); font-family: "Hanken Grotesk", system-ui, sans-serif; color: var(--text); }
h1 { margin: 0 0 20px; font-size: 60px; line-height: 1.08; font-weight: 700; letter-spacing: -0.03em; text-wrap: balance; }
p { margin: 0; font-size: 26px; line-height: 1.4; text-wrap: balance; }
.brand { margin: 0 0 32px; font-size: 40px; font-weight: 700; color: var(--brand); letter-spacing: -0.01em; }
.cc-hero-svg { width: 100%; height: auto; }
</style>
<body>
<div><p class="brand">classnode</p><h1>${headline}</h1><p>Computers, solar power, network, exam server, CBT software and staff training for schools.</p></div>
${svg}
</body></html>`;
const file = join(ROOT, "scripts", ".centre-share.html");
writeFileSync(file, html);
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1200, height: 630 }, deviceScaleFactor: 1, reducedMotion: "reduce" });
await page.goto(`file://${file}`);
await page.evaluate(() => document.fonts.ready);
await page.screenshot({ path: join(ROOT, "static/website/share/site-cbt-centre.png") });
await browser.close();
unlinkSync(file);
