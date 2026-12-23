/**
 * The bursar records an expense with a receipt photo on a phone, in well under a minute.
 *
 * Only a browser shows the whole path: a camera-sized photo made smaller on the phone, the
 * form sent, the new line drawn with its receipt, and the figure moved. Runs against the
 * demo `screens.test.js` runs against (see its header), as Harbour's bursar, whose expenses
 * need no approval; each run records one more and nothing else counts them.
 */

import assert from "node:assert/strict";
import { after, before, describe, test } from "./timed.js";

import { chromium } from "playwright";

const DOMAIN = process.env.SCREENS_DOMAIN || "classnode.test";
const PORT = process.env.SCREENS_PORT || "8000";
const PASSWORD = process.env.SCREENS_PASSWORD || "demo-pass-2026";
const PORTAL = `http://app.${DOMAIN}:${PORT}`;
const HARBOUR = `http://harbour-demo.${DOMAIN}:${PORT}`;

let browser;
let page;

before(async () => {
  browser = await chromium.launch({
    args: [`--host-resolver-rules=MAP *.${DOMAIN} 127.0.0.1, MAP ${DOMAIN} 127.0.0.1`],
  });
  const context = await browser.newContext({ viewport: { width: 360, height: 740 }, hasTouch: true, isMobile: true });
  page = await context.newPage();
  await page.goto(`${PORTAL}/staff-sign-in/`);
  const status = await page.evaluate(async (password) => {
    const { csrf_token: token } = await (await fetch("/api/csrf/")).json();
    const response = await fetch("/api/login/", {
      method: "POST",
      headers: { "content-type": "application/json", "X-CSRFToken": token },
      body: JSON.stringify({ identifier: "harbour.bursar", password }),
    });
    return response.status;
  }, PASSWORD);
  assert.equal(status, 200, "signing in as harbour.bursar");
});

after(async () => {
  await browser?.close();
});

/** A JPEG the size a phone camera takes, 3000 by 4000, drawn in the page. */
const photo = () =>
  page.evaluate(async () => {
    const canvas = document.createElement("canvas");
    [canvas.width, canvas.height] = [3000, 4000];
    const ink = canvas.getContext("2d");
    ink.fillStyle = "white";
    ink.fillRect(0, 0, 3000, 4000);
    ink.fillStyle = "black";
    ink.font = "160px sans-serif";
    for (let line = 1; line < 20; line += 1) ink.fillText(`Receipt line ${line}`, 200, line * 190);
    const blob = await new Promise((done) => canvas.toBlob(done, "image/jpeg", 0.95));
    return Array.from(new Uint8Array(await blob.arrayBuffer()));
  });

describe("recording an expense on a phone", () => {
  test("a receipt photo goes with it, made smaller first, and the new line shows", async () => {
    const picture = { name: "IMG_0001.jpg", mimeType: "image/jpeg", buffer: Buffer.from(await photo()) };
    const what = `Diesel ${Date.now()}`;
    let sent = 0;
    page.on("request", async (request) => {
      if (request.method() === "POST" && request.url().includes("/api/money/expenses/")) {
        sent = Number((await request.allHeaders())["content-length"]);
      }
    });

    const started = Date.now();
    await page.goto(`${HARBOUR}/money/`);
    await page.click("text=Record an expense");
    await page.fill('[name="amount"]', "15,000");
    // The picker is drawn over the select once it has loaded; the select is what is sent.
    await page.locator('[name="category_id"]').selectOption({ label: "Diesel and power" }, { force: true });
    await page.fill('[name="description"]', what);
    await page.fill('[name="paid_to"]', "Total filling station");
    await page.setInputFiles('[name="receipt"]', picture);
    await page.click("text=Save expense");
    const line = page.locator(".expense", { hasText: what });
    await line.waitFor();
    assert.ok(Date.now() - started < 60_000, "under a minute");

    assert.match(await line.innerText(), /₦15,000/);
    assert.match(await line.innerText(), /Receipt/);
    assert.ok(sent > 0 && sent < 1_500_000, `${sent} bytes were sent for a photo of ${picture.buffer.length}`);
    assert.equal(
      await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth), true,
      "the page does not scroll sideways",
    );
  });
});
