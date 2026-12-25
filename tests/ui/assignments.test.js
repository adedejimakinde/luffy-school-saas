/**
 * Photos of written work go from a pupil's phone to the teacher, are marked, and come back.
 *
 * `tests/js/` walks the pages against a stub and `homework/tests/` walks the routes. Only a
 * browser shows that two photos really are drawn smaller and sent, that a dropped connection
 * loses nothing, that a reload (which a phone short of memory does when its camera opens)
 * finds what was up already, and that the pupil's cookie signs them in. Runs against the same
 * demo as `screens.test.js`, as Harbour's Primary 4: its class teacher, its first child's parent and a
 * pupil (`manage.py seed_ui`), all at 360px.
 */

import assert from "node:assert/strict";
import { after, before, describe, test } from "./timed.js";

import { chromium } from "playwright";

const DOMAIN = process.env.SCREENS_DOMAIN || "classnode.test";
const PORT = process.env.SCREENS_PORT || "8000";
const PASSWORD = process.env.SCREENS_PASSWORD || "demo-pass-2026";
const PORTAL = `http://app.${DOMAIN}:${PORT}`;
const HARBOUR = `http://harbour-demo.${DOMAIN}:${PORT}`;
const TITLE = `Exercise 9 ${Date.now()}`;
/** The class this file writes to: Harbour's Primary 4, and nobody else's. */
const PUPIL = { number: "HAR/UI-HWK-01", pin: "20260001" };

let browser;

async function phone() {
  const context = await browser.newContext({ viewport: { width: 360, height: 740 }, hasTouch: true });
  const page = await context.newPage();
  page.setDefaultTimeout(15_000);
  return page;
}

async function signedIn(identifier) {
  const page = await phone();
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

const inADay = () => {
  const day = new Date(Date.now() + 2 * 864e5);
  return `${day.toISOString().slice(0, 10)}T16:00`;
};

describe("photos of written work", () => {
  test("are set, taken, submitted through a dropped connection, marked and returned", async () => {
    const teacher = await signedIn("harbour.uihwkteacher");
    await teacher.goto(`${HARBOUR}/assignments/`);
    await teacher.click('a[href="#new"]');
    // A class teacher in primary has every subject of the class, so is asked which.
    await teacher.waitForSelector('select[name="subject"]', { state: "attached" });
    await teacher.evaluate(() => {
      const field = document.querySelector('select[name="subject"]');
      field.value = [...field.options].find((o) => o.textContent === "Mathematics").value;
      field.dispatchEvent(new Event("change", { bubbles: true }));
    });
    await teacher.fill('input[name="title"]', TITLE);
    await teacher.fill('textarea[name="text"]', "Do questions 1 to 4, then send a photo of each page.");
    await teacher.evaluate((due) => {
      const field = document.querySelector('input[name="due"]');
      field.value = due;
      field.dispatchEvent(new Event("input", { bubbles: true }));
    }, inADay());
    await teacher.fill('input[name="max"]', "20");
    await teacher.click('main button[type="submit"]');
    await teacher.getByText("They and their parents can see it now").waitFor();

    const pupil = await phone();
    await pupil.goto(`${HARBOUR}/assignments/mine/`);
    await pupil.fill('input[name="admission_number"]', PUPIL.number);
    await pupil.fill('input[name="pin"]', PUPIL.pin);
    await pupil.click('main button[type="submit"]');
    await pupil.click(`a:has-text("${TITLE}")`);

    const photo = await aPhoto(pupil);
    const going = pupil.waitForRequest((r) => r.method() === "PUT");
    await pupil.setInputFiles('input[data-pick="photo"]', { name: "one.jpg", mimeType: "image/jpeg", buffer: photo });
    const uploaded = Number((await (await going).allHeaders())["content-length"]);
    assert.ok(photo.length > 2_000_000, `as big as a camera's: ${photo.length}`);
    assert.ok(uploaded < photo.length / 2, `and sent smaller: ${uploaded}`);
    await pupil.getByText("Ready", { exact: false }).first().waitFor();

    // The phone reloads the page while its camera is open: the first photo is still there.
    await pupil.reload();
    await pupil.locator('main:has-text("one.jpg")').waitFor();

    // The second meets no signal. It is kept, said plainly, and goes up when signal is back.
    await pupil.context().setOffline(true);
    await pupil.setInputFiles('input[data-pick="photo"]', { name: "two.jpg", mimeType: "image/jpeg", buffer: photo });
    await pupil.getByText("Nothing you chose is lost").waitFor();
    assert.equal(await pupil.getByText("The school has").count(), 0);
    await pupil.context().setOffline(false);
    await pupil.waitForFunction(() => !document.querySelector("main").textContent.includes("Not sent yet"));

    // Submitting with no signal says it is not submitted; the next press does it.
    const submit = pupil.locator('main button[type="submit"]:not([disabled])');
    await submit.waitFor();
    await pupil.context().setOffline(true);
    await submit.click();
    await pupil.getByText("Not submitted yet").waitFor();
    await pupil.context().setOffline(false);
    await submit.click();
    await pupil.getByText("The school has your work").waitFor();

    await teacher.reload();
    await teacher.getByText("1 submitted, 0 late, 2 not submitted").waitFor();
    await teacher.click('a:has-text("Start marking")');
    await teacher.waitForFunction(() => {
      const photos = [...document.querySelectorAll(".hw-photos img")];
      photos.forEach((p) => p.scrollIntoView());
      return photos.length === 2 && photos.every((p) => p.complete && p.naturalWidth >= 1000);
    });
    await teacher.fill('input[name="mark"]', "17");
    await teacher.fill('textarea[name="comment"]', "Neat work.");
    await teacher.click('main button[type="submit"]');
    await teacher.getByText("17 out of 20 saved").waitFor();

    const parent = await signedIn("harbour.uihwkparent");
    await parent.goto(`${HARBOUR}/assignments/mine/`);
    await parent.click('[data-tab="submitted"]');
    await parent.click(`a:has-text("${TITLE}")`);
    await parent.getByText("The school has it").waitFor();
    assert.equal(await parent.getByText("17 out of 20").count(), 0, "not seen before it is returned");

    await teacher.click('[data-action="return"]');
    await teacher.getByText("1 mark returned").waitFor();
    await parent.reload();
    await parent.getByText("17 out of 20").waitFor();
    await parent.getByText("Neat work.").waitFor();

    // Nobody signed in after the pupil signs out.
    await pupil.goto(`${HARBOUR}/assignments/mine/`);
    await pupil.click('[data-action="sign-out"]');
    await pupil.getByText("You are signed out").waitFor();
    await pupil.reload();
    await pupil.waitForSelector('input[name="pin"]');
  });
});
