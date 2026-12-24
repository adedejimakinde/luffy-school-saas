/**
 * A photo of a letter goes from a member of staff's phone to a class's parents, and is opened.
 *
 * `tests/js/` walks the page against a stub and `fileshare/tests/` walks the routes. Only a
 * browser shows that the photo really is drawn smaller and sent as the body of the request,
 * that the link saves a file and does not open a page, and that the opening reaches the
 * sender. Runs against the same demo as `screens.test.js`, as Sunrise's administrator and the
 * one parent of UI Shared (`manage.py seed_ui`), both at 360px.
 */

import assert from "node:assert/strict";
import { after, before, describe, test } from "./timed.js";

import { chromium } from "playwright";

const DOMAIN = process.env.SCREENS_DOMAIN || "classnode.test";
const PORT = process.env.SCREENS_PORT || "8000";
const PASSWORD = process.env.SCREENS_PASSWORD || "demo-pass-2026";
const PORTAL = `http://app.${DOMAIN}:${PORT}`;
const SUNRISE = `http://sunrise-demo.${DOMAIN}:${PORT}`;
const TITLE = `Letter about sports day ${Date.now()}`;

let browser;
let sender;
let parent;

async function signedIn(identifier) {
  const context = await browser.newContext({ viewport: { width: 360, height: 740 }, hasTouch: true });
  const page = await context.newPage();
  page.setDefaultTimeout(15_000);
  await page.goto(`${PORTAL}/staff-sign-in/`);
  const status = await page.evaluate(async ({ identifier, password }) => {
    const { csrf_token: token } = await (await fetch("/api/csrf/")).json();
    const response = await fetch("/api/login/", {
      method: "POST",
      headers: { "content-type": "application/json", "X-CSRFToken": token },
      body: JSON.stringify({ identifier, password }),
    });
    return response.status;
  }, { identifier, password: PASSWORD });
  assert.equal(status, 200, `signing in as ${identifier}`);
  return page;
}

before(async () => {
  browser = await chromium.launch({
    args: [`--host-resolver-rules=MAP *.${DOMAIN} 127.0.0.1, MAP ${DOMAIN} 127.0.0.1`],
  });
  sender = await signedIn("sunrise.admin");
  parent = await signedIn("sunrise.uishaparent");
});

after(async () => {
  await browser?.close();
});

/** A photo as big as a phone's camera makes, drawn in the page. */
async function aPhoto(page) {
  const bytes = await page.evaluate(async () => {
    const canvas = Object.assign(document.createElement("canvas"), { width: 3000, height: 4000 });
    const context = canvas.getContext("2d");
    const grain = context.createImageData(3000, 4000);
    // The same speckle every time: a photo's grain is what makes its file big.
    for (let at = 0, n = 7; at < grain.data.length; at += 4) {
      n = (n * 48271) % 2147483647;
      grain.data.set([200 + (n % 40), 200 + (n % 37), 200 + (n % 31), 255], at);
    }
    context.putImageData(grain, 0, 0);
    const blob = await new Promise((done) => canvas.toBlob(done, "image/jpeg", 0.95));
    return new Promise((done) => {
      const reader = new FileReader();
      reader.onload = () => done(reader.result.split(",")[1]);
      reader.readAsDataURL(blob);
    });
  });
  return Buffer.from(bytes, "base64");
}

describe("a photo shared with a class's parents", () => {
  test("is taken, titled and sent from a phone, opened by the parent, and withdrawn", async () => {
    await sender.goto(`${SUNRISE}/shared/`);
    await sender.click('[data-action="send"]');
    const photo = await aPhoto(sender);
    const sent = sender.waitForRequest((r) => r.method() === "PUT");
    await sender.setInputFiles('input[data-pick="photo"]', { name: "image.jpg", mimeType: "image/jpeg", buffer: photo });
    const uploaded = Number((await (await sent).allHeaders())["content-length"]);
    assert.ok(photo.length > 2_000_000, `the photo is as big as a camera's: ${photo.length}`);
    assert.ok(uploaded < photo.length / 2, `the photo went up smaller than it was: ${uploaded}`);
    await sender.fill('input[name="title"]', TITLE);
    await sender.check('input[name="audience"][value="parents"]');
    await sender.check('label:has-text("UI Shared") input');
    await sender.getByText("Ready", { exact: false }).first().waitFor();
    assert.equal(await sender.inputValue('input[name="title"]'), TITLE, "what was typed is still there");
    await sender.click('main button[type="submit"]');
    await sender.getByText("Shared with 1 parent.").waitFor();

    await parent.goto(`${SUNRISE}/shared/family/`);
    const link = parent.locator(".sf-shares > li").filter({ hasText: TITLE }).locator("a[data-open]");
    const saving = parent.waitForEvent("download");
    await link.click();
    const saved = await saving;
    assert.equal(saved.suggestedFilename(), "image.jpg");
    assert.match(parent.url(), /\/shared\/family\/$/, "the page is still there");

    await sender.reload();
    await sender.click('[data-tab="sent"]');
    await sender.click(`[data-action="show"]:has-text("${TITLE}")`);
    await sender.getByText("1 of 1 opened it").waitFor();
    await sender.click('[data-action="ask-withdraw"]');
    await sender.click('[data-action="withdraw"]');
    await sender.getByText("Nobody can open it now").waitFor();

    await parent.reload();
    await parent.waitForSelector("h1");
    await parent.waitForLoadState("networkidle");
    assert.equal(await parent.getByText(TITLE).count(), 0);
  });
});
