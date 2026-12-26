/**
 * School transport in a real browser (`docs/transport.md`): the attendant's list with the
 * network going away, which `tests/js/` can only fake; the bursar moving a pupil with the
 * new total on screen before anything is saved; and what a parent sees.
 *
 * Runs against the same demo as `screens.test.js` (see its header), at Harbour, on its own
 * class, JSS 3B, its own bus and its own people (`manage.py seed_ui`). Ada and Bayo Rider
 * are marked present today and Chidi Rider absent.
 */

import assert from "node:assert/strict";
import { after, before, describe, test } from "./timed.js";

import { chromium } from "playwright";

const DOMAIN = process.env.SCREENS_DOMAIN || "classnode.test";
const PORT = process.env.SCREENS_PORT || "8000";
const PASSWORD = process.env.SCREENS_PASSWORD || "demo-pass-2026";
const PORTAL = `http://app.${DOMAIN}:${PORT}`;
const HARBOUR = `http://harbour-demo.${DOMAIN}:${PORT}`;
const PHONE = { width: 390, height: 844 };

let browser;

async function signedIn(identifier, options = {}) {
  const context = await browser.newContext({ viewport: PHONE, serviceWorkers: "allow", ...options });
  const door = await context.newPage();
  await door.goto(`${PORTAL}/staff-sign-in/`);
  const status = await door.evaluate(async ({ identifier, password }) => {
    const { csrf_token: token } = await (await fetch("/api/csrf/")).json();
    const response = await fetch("/api/login/", {
      method: "POST",
      headers: { "content-type": "application/json", "X-CSRFToken": token },
      body: JSON.stringify({ identifier, password }),
    });
    return response.status;
  }, { identifier, password: PASSWORD });
  assert.equal(status, 200, `signing in as ${identifier}`);
  await door.close();
  return context;
}

before(async () => {
  browser = await chromium.launch({
    // Full Chromium: the headless shell ignores the flag below, and no worker starts.
    channel: "chromium",
    args: [
      `--host-resolver-rules=MAP *.${DOMAIN} 127.0.0.1, MAP ${DOMAIN} 127.0.0.1`,
      `--unsafely-treat-insecure-origin-as-secure=${HARBOUR}`,
    ],
  });
});

after(async () => {
  await browser?.close();
});

const rider = (page, name) => page.locator(".bus-rider", { hasText: name });
const tick = (page, name, label) => rider(page, name).getByRole("button", { name: label });
const afternoon = (page) => page.locator('[data-way="afternoon"]').click();

describe("the attendant's bus list with no connection", () => {
  let context;
  let page;
  const sends = [];

  test("online, their own bus opens, and who is present and not on it is named", async () => {
    context = await signedIn("harbour.uibusattendant");
    page = await context.newPage();
    page.on("request", (request) => {
      if (request.url().endsWith("/boarding/")) sends.push(request.postDataJSON());
    });
    await page.goto(`${HARBOUR}/transport/bus/`);
    await page.waitForSelector('[data-state="run"]');
    await page.evaluate(() => navigator.serviceWorker.ready);
    await page.reload();
    await page.waitForSelector('[data-state="run"]');
    await afternoon(page);
    // A run before this one may have left ticks: start from none.
    for (const name of ["Ada Rider", "Bayo Rider"]) {
      if (await tick(page, name, "Boarded").getAttribute("aria-pressed") === "true") await tick(page, name, "Boarded").click();
    }
    await page.waitForFunction(() => !/Kept on this phone/.test(document.getElementById("transport-bus").innerHTML));
    const flag = await page.locator('[data-check="missing"]').innerText();
    assert.match(flag, /Ada Rider/);
    assert.match(flag, /Bayo Rider/);
    assert.doesNotMatch(flag, /Chidi Rider/, "absent from school");
    assert.match(await rider(page, "Chidi Rider").innerText(), /Absent today/);
  });

  test("offline, the page opens from the phone and takes the ticks", async () => {
    sends.length = 0;
    await context.setOffline(true);
    await page.reload();
    await page.waitForSelector('[data-state="run"]', { timeout: 15000 });
    assert.match(await page.locator("#transport-bus").innerText(), /This is a copy from today/);
    await afternoon(page);
    await tick(page, "Ada Rider", "Boarded").click();
    await tick(page, "Bayo Rider", "Boarded").click();
    await page.waitForSelector('[data-check="clear"]');
    await tick(page, "Ada Rider", "Dropped").click();
    // Drawn as ticked only once it is written down on the phone.
    await page.waitForSelector('[data-half="dropped"][aria-pressed="true"]');
    await page.reload();
    await page.waitForSelector('[data-state="run"]', { timeout: 15000 });
    await afternoon(page);
    assert.equal(await tick(page, "Ada Rider", "Dropped").getAttribute("aria-pressed"), "true", "kept over a reload");
    assert.match(await page.locator("#transport-bus").innerText(), /Kept on this phone/);
  });

  test("back online, they are sent once and the school has them", async () => {
    sends.length = 0; // Attempts made with no network never left the phone.
    await context.setOffline(false);
    await page.evaluate(() => {
      window.dispatchEvent(new Event("online"));
      window.dispatchEvent(new Event("online"));
    });
    await page.waitForFunction(
      () => !/Kept on this phone|This is a copy/.test(document.getElementById("transport-bus").innerHTML), null, { timeout: 15000 },
    );
    assert.equal(new Set(sends.map((body) => body.key)).size, 1, "one run, one request");
    assert.equal(sends.length, 1);
    assert.equal(sends[0].ticks.length, 3);
    const held = await page.evaluate(async () => {
      const { buses } = await (await fetch("/api/transport/bus/")).json();
      return (await (await fetch(`/api/transport/bus/${buses[0].id}/`)).json()).afternoon.ticked;
    });
    assert.deepEqual(held.filter((row) => row.boarded).length, 2);
    assert.deepEqual(held.filter((row) => row.dropped).length, 1);
    await context.close();
  });
});

describe("the office", () => {
  test("the bursar sees both suggestions and the new total before a move is saved", async () => {
    const context = await signedIn("harbour.bursar");
    const page = await context.newPage();
    await page.goto(`${HARBOUR}/transport/`);
    await page.waitForSelector('[data-state="home"]');
    assert.match(await page.locator("[data-over]").first().innerText(), /3 riders, 2 seats/);
    await page.locator('[data-route]', { hasText: "Lekki route" }).waitFor();
    // Whichever route a run before this one left the pupil on.
    let to = null;
    for (const [from, other, stop] of [["Marina route", "Lekki route", "Lekki Junction"], ["Lekki route", "Marina route", "Broad Street"]]) {
      await page.locator("[data-route]", { hasText: from }).locator('[data-action="riders"]').click();
      await page.waitForSelector('[data-state="riders"]');
      if (await page.locator("[data-rider]", { hasText: "Bayo Rider" }).count()) {
        to = [other, stop];
        break;
      }
      await page.locator('[data-action="home"]').click();
      await page.waitForSelector('[data-state="home"]');
    }
    await page.locator("[data-rider]", { hasText: "Bayo Rider" }).locator('[data-action="move"]').click();
    await page.locator("#f-routeId").selectOption({ label: to[0] });
    await page.locator("#f-stopId").selectOption({ index: 1 });
    await page.waitForSelector("[data-bill]");
    const bill = page.locator("[data-bill]");
    assert.match(await bill.innerText(), /Credit ₦[\d,.]+, for \d+ of \d+ weeks left/);
    assert.equal(await bill.locator("input:checked").count(), 0, "nothing is chosen for them");
    assert.match(await page.locator("[data-total]").innerText(), /choose above/);
    await page.locator("#f-credit-suggested").check();
    await page.locator("#f-charge-full").check();
    assert.match(await page.locator("[data-total]").innerText(), /New total after saving: Owes ₦[\d,]+\.\d\d/);
    await page.locator("#f-credit-reason").fill("Moved house");
    assert.equal(await page.evaluate(() => document.activeElement.id), "f-credit-reason", "typing is not interrupted");
    await page.locator('.sheet button[type="submit"]').click();
    await page.waitForSelector('[data-state="home"]');
    assert.match(await page.locator('[role="status"]').first().innerText(), /Bayo Rider is on/);
    await context.close();
  });
});

describe("a parent", () => {
  test("sees their own child's stop and times, the school's number and no driver", async () => {
    const context = await signedIn("harbour.uibusparent");
    const page = await context.newPage();
    await page.goto(`${HARBOUR}/cards/`);
    await page.locator('a[href="/transport/family/"]').click();
    await page.waitForSelector('[data-state="family"]');
    const text = await page.locator("#transport-family").innerText();
    assert.match(text, /Ada Rider, JSS.3B/);
    assert.match(text, /Marina Gate[\s\S]*6:30 AM[\s\S]*3:30 PM/);
    assert.match(text, /0803.?000.?0001|\+234 ?803/);
    assert.doesNotMatch(text, /Baba Sule|0000002|Bayo|Chidi/);
    await context.close();
  });
});
