/**
 * The share picture of the CBT centre setup page (`website.cbt_centre`), 1200 x 630 PNG:
 * the page's own lab drawing and headline on a light blue ground, drawn with the site's
 * stylesheets under reduced motion, so the drawing is the finished one (every screen lit).
 *
 *   node scripts/centre_share.mjs
 *
 * Writes `static/website/share/site-cbt-centre.png`, which `website.views.cbt_centre_setup`
 * names as the page's og:image. Run it again when `H1` in `website/cbt_centre.py` or the
 * drawing in `website/templates/website/cbt_centre.html` changes.
 */

import { readFileSync, unlinkSync, writeFileSync } from "node:fs";
import { join } from "node:path";

import pw from "playwright";
const { chromium } = pw;

const ROOT = new URL("..", import.meta.url).pathname;
const template = readFileSync(join(ROOT, "website/templates/website/cbt_centre.html"), "utf8");
const svg = template.match(/<svg class="cc-lab-svg"[\s\S]*?<\/svg>/)[0].replace(/ role="img" aria-label="[^"]*"/, ' aria-hidden="true"');
const headline = readFileSync(join(ROOT, "website/cbt_centre.py"), "utf8").match(/^H1 = "([^"]*)"/m)[1];
const html = `<!doctype html>
<html lang="en"><meta charset="utf-8">
<link rel="stylesheet" href="file://${ROOT}static/web/design.css">
<link rel="stylesheet" href="file://${ROOT}static/website/centre.css">
<style>
* { box-sizing: border-box; }
html, body { margin: 0; }
body { width: 1200px; height: 630px; overflow: hidden; display: grid; grid-template-columns: 5fr 6fr; gap: 48px; align-items: center;
  padding: 0 72px; background: color-mix(in srgb, var(--brand) 7%, var(--card)); font-family: "Hanken Grotesk", system-ui, sans-serif; color: var(--text); }
h1 { margin: 0 0 20px; font-size: 64px; line-height: 1.08; font-weight: 700; letter-spacing: -0.03em; text-wrap: balance; }
p { margin: 0; font-size: 28px; line-height: 1.4; text-wrap: balance; }
.brand { margin: 0 0 32px; font-size: 40px; font-weight: 700; color: var(--brand); letter-spacing: -0.01em; }
.cc-lab-svg { width: 100%; height: auto; }
</style>
<body>
<div><p class="brand">classnode</p><h1>${headline}</h1><p>Computers, solar power, network, software and training for schools in Ibadan, Osun and Ekiti.</p></div>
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
