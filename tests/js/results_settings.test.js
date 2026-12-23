/**
 * Results settings: the grade bands and the tie rule, previewed and then saved.
 *
 * The thing this page exists to keep: nothing is saved that was not shown first, and what
 * was typed is never lost to a refusal or a look at the preview.
 */

import { test } from "node:test";
import assert from "node:assert/strict";

import { mount } from "../../static/results-settings/app.js";
import * as states from "../../static/results-settings/states.js";
import { forgetToken } from "../../static/web/http.js";
import { fakeRoot } from "./fake_dom.js";

const place = (positions) => [88, 61, 61, 50].map((score, i) => ({ score, position: positions[i] }));
const SETTINGS = {
  bands: [
    { minimum: "50", letter: "P", remark: "Pass", covers: "50 to 100" },
    { minimum: "0", letter: "F", remark: "Fail", covers: "0 to 49.99" },
  ],
  tie_rule: "follows_on",
  tie_choices: [
    { value: "follows_on", label: "Next position follows on (1st, 2nd, 2nd, 3rd)", example: place(["1st", "2nd", "2nd", "3rd"]) },
    { value: "skipped", label: "Next position is skipped (1st, 2nd, 2nd, 4th)", example: place(["1st", "2nd", "2nd", "4th"]) },
  ],
  changes: [{ at: "2026-12-20T09:05:00Z", by: "Tunde <b>Alabi</b>", summary: "Changed the tie rule" }],
  version: "v1",
};
const PREVIEW = {
  bands_changed: true,
  tie_changed: true,
  bands: [{ minimum: "0", letter: "Z", remark: "All", covers: "0 to 100" }],
  tie_rule: "skipped",
  tie_label: "Next position is skipped (1st, 2nd, 2nd, 4th)",
  example: place(["1st", "2nd", "2nd", "4th"]),
  reaches: "The new grade bands and tie rule will apply to these results, because they are not approved yet (draft, submitted or checked).",
  classes: ["JSS 1A, First term 2026/2027 (checked)"],
  keeps: "Approved and released results do not change.",
};

/** A server that answers from `answers[METHOD path]` and remembers what it was sent. */
function serve(answers) {
  const sent = [];
  const fetchImpl = async (url, options = {}) => {
    if (url === "/api/csrf/") return { status: 200, json: async () => ({ csrf_token: "t" }) };
    const key = `${options.method || "GET"} ${url}`;
    sent.push([key, options.body ? JSON.parse(options.body) : null]);
    const answer = answers[key];
    if (!answer) throw new Error(`no stub for ${key}`);
    return { status: answer.status || 200, json: async () => answer.body };
  };
  return { fetchImpl, sent };
}

const OPEN = { "GET /api/results/settings/": { body: SETTINGS } };
const PREVIEWED = { "POST /api/results/settings/preview/": { body: PREVIEW } };
const TYPED = { minimum_0: "50", letter_0: "Q", remark_0: "Pass", minimum_1: "0", letter_1: "F", remark_1: "Fail", tie_rule: "skipped" };

async function page(answers) {
  forgetToken();
  const root = fakeRoot({ portal: "app.example.com" });
  const server = serve(answers);
  await mount(root, { fetchImpl: server.fetchImpl });
  return { root, sent: server.sent };
}

test("the form has every band, both choices with their own example, and who changed it", async () => {
  const { root } = await page(OPEN);
  assert.match(root.innerHTML, /name="letter_0" value="P"/);
  assert.match(root.innerHTML, /name="minimum_1" value="0"/);
  assert.match(root.innerHTML, /value="follows_on" checked>/);
  assert.doesNotMatch(root.innerHTML, /value="skipped" checked>/);
  assert.match(root.innerHTML, /88 is 1st, 61 is 2nd, 61 is 2nd, 50 is 4th/);
  assert.match(root.innerHTML, /20\u00a0Dec\u00a02026, \d\d:05/);
  assert.match(root.innerHTML, /by Tunde &lt;b&gt;Alabi/);
  assert.doesNotMatch(root.innerHTML, /data-action="save"/);
});

test("submitting previews what was typed, saves nothing, and only then offers Save", async () => {
  const { root, sent } = await page({ ...OPEN, ...PREVIEWED });
  assert.equal(await root.submit(TYPED), true);

  assert.deepEqual(sent.map(([key]) => key), ["GET /api/results/settings/", "POST /api/results/settings/preview/"]);
  assert.deepEqual(sent[1][1], {
    bands: [{ minimum: "50", letter: "Q", remark: "Pass" }, { minimum: "0", letter: "F", remark: "Fail" }],
    tie_rule: "skipped",
    version: "v1",
  });
  assert.match(root.innerHTML, /will apply to these results, because they are not approved yet/);
  assert.match(root.innerHTML, /JSS\u00a01A/);
  assert.match(root.innerHTML, /Approved and released results do not change/);
  assert.match(root.innerHTML, /data-action="save"/);
});

test("Save sends exactly what was previewed, and says it is saved", async () => {
  const after = { ...SETTINGS, tie_rule: "skipped", version: "v2" };
  const { root, sent } = await page({ ...OPEN, ...PREVIEWED, "PUT /api/results/settings/": { body: after } });
  await root.submit(TYPED);
  await root.click({ "data-action": "save" });

  assert.equal(sent[2][0], "PUT /api/results/settings/");
  assert.deepEqual(sent[2][1], sent[1][1]);
  assert.match(root.innerHTML, /role="status">Saved\./);
  assert.match(root.innerHTML, /value="skipped" checked>/);
});

test("a refused band keeps everything typed and says why, on the form", async () => {
  const detail = "Two grades start at 50. Each needs its own mark.";
  const { root } = await page({ ...OPEN, "POST /api/results/settings/preview/": { status: 422, body: { detail } } });
  await root.submit(TYPED);
  assert.match(root.innerHTML, /role="alert">Two grades start at 50\./);
  assert.match(root.innerHTML, /name="letter_0" value="Q"/);
  assert.match(root.innerHTML, /value="skipped" checked>/);
  assert.doesNotMatch(root.innerHTML, /data-action="save"/);
});

test("a save refused because somebody else changed it stays on the preview with the reason", async () => {
  const { root } = await page({ ...OPEN, ...PREVIEWED, "PUT /api/results/settings/": { status: 409, body: { detail: "Somebody else changed these settings." } } });
  await root.submit(TYPED);
  await root.click({ "data-action": "save" });
  assert.match(root.innerHTML, /data-state="preview"/);
  assert.match(root.innerHTML, /role="alert">Somebody else changed these settings\./);
});

test("Go back and edit has what was typed, not what is saved", async () => {
  const { root } = await page({ ...OPEN, ...PREVIEWED });
  await root.submit(TYPED);
  await root.click({ "data-action": "edit" });
  assert.match(root.innerHTML, /name="letter_0" value="Q"/);
});

test("a grade is added at the end and any one is removed", async () => {
  const { root } = await page(OPEN);
  await root.click({ "data-action": "add" });
  assert.match(root.innerHTML, /name="letter_2" value=""/);
  await root.click({ "data-action": "remove", "data-band": "0" });
  assert.match(root.innerHTML, /name="letter_0" value="F"/);
  assert.doesNotMatch(root.innerHTML, /name="letter_2"/);
});

test("nothing changed has nothing to save", () => {
  const html = states.preview({ preview: { ...PREVIEW, bands_changed: false, tie_changed: false } });
  assert.match(html, /You have not changed anything/);
  assert.doesNotMatch(html, /data-action="save"/);
});

test("nothing typed or named by anybody is read as markup", () => {
  const bad = '"><img src=x>';
  const form = states.settings({ ...SETTINGS, draft: { bands: [{ minimum: bad, letter: bad, remark: bad }], tie_rule: "skipped" }, note: bad });
  const shown = states.preview({ preview: { ...PREVIEW, classes: [bad], bands: [{ letter: bad, covers: bad, remark: bad }] }, note: bad });
  assert.doesNotMatch(form + shown, /<img/);
});

test("each refusal is its own page", async () => {
  for (const [status, body, words] of [
    [403, { detail: "Grade bands and positions are set by the principal or an administrator of the school." }, /set by the principal/],
    [404, {}, /own web address/],
    [401, { code: "session_expired" }, /session has ended/],
    [401, {}, /Please sign in/],
    [500, {}, /not working/],
  ]) {
    const { root } = await page({ "GET /api/results/settings/": { status, body } });
    assert.match(root.innerHTML, words, String(status));
    assert.doesNotMatch(root.innerHTML, /<form/);
  }
});

test("a dropped connection while saving loses nothing", async () => {
  const { root } = await page({ ...OPEN, ...PREVIEWED });
  await root.submit(TYPED);
  await root.click({ "data-action": "save" });
  assert.match(root.innerHTML, /did not reach the server/);
  assert.match(root.innerHTML, /data-action="save"/);
});
