/**
 * The CA ledger page (`static/ca-ledger/`, `docs/ca-ledger.md`): what is chosen,
 * what the check says, a subject's sheet, and marking it as submitted.
 */

import { test } from "node:test";
import assert from "node:assert/strict";

import { classFor, firstClass, mount } from "../../static/ca-ledger/app.js";
import { answerFrom, urlFor } from "../../static/ca-ledger/api.js";
import * as states from "../../static/ca-ledger/states.js";
import { forgetToken } from "../../static/web/http.js";
import { fakeRoot } from "./fake_dom.js";

const DOOR = {
  sessions: ["2025/2026", "2024/2025"],
  current_session: "2025/2026",
  classes: [
    { class_group_id: 11, name: "JSS 2A", exam: "neco" },
    { class_group_id: 21, name: "SS 2A", exam: "waec" },
    { class_group_id: 22, name: "SS 3A", exam: "waec" },
  ],
  may_submit: true,
  may_reopen: true,
};

const MATHS = { subject_id: 5, name: "Mathematics", students: 2, submitted: null, reopened: null, locked: false, may_submit: true };

const CHECK = {
  title: "Prepared for entry on the WAEC CASS portal",
  class_name: "SS 2A",
  session: "2025/2026",
  students: 3,
  left: ["Bola Ade, on 6 May 2026"],
  problems: [
    { key: "no-nlin", title: "1 student with no NLIN recorded.", items: [{ text: "Ada <b>Obi", href: "/roll/?child=1" }], fix_label: "", fix_href: "" },
    { key: "missing-terms", title: "Some terms are missing. They are blank on the sheets, never zero.", items: [], fix_label: "", fix_href: "" },
  ],
  subjects: [MATHS],
  repeats: [
    { student_membership_id: 7, name: "Emeka Nwosu", year: "ss1", label: "SS 1", sessions: ["2023/2024", "2024/2025"], used: "2024/2025", chosen_by: "", reason: "" },
  ],
};

const SUBMITTED = {
  ...CHECK,
  subjects: [{ ...MATHS, submitted: { at: "2027-01-12", by: "Mrs Bello" }, locked: true, may_submit: false }],
};

const PICKED = { exam: "waec", session: "2025/2026", classGroupId: "21", jss3Terms: 0 };

/** Answers by the longest path that matches; keeps what was asked in `seen`. */
function serve(answers, seen = []) {
  return async (url, options = {}) => {
    seen.push({ url, method: options.method || "GET", body: options.body ? JSON.parse(options.body) : null });
    if (url.includes("csrf")) return { ok: true, status: 200, json: async () => ({ csrf_token: "t" }), headers: { get: () => null } };
    const key = Object.keys(answers).sort((a, b) => b.length - a.length).find((k) => url.includes(k));
    if (!key) throw new Error(`no stub for ${url}`);
    const { status = 200, body, blob, headers = {} } = answers[key];
    return {
      ok: status === 200, status,
      json: async () => body,
      blob: async () => blob,
      clone() { return this; },
      headers: { get: (name) => headers[name] || null },
    };
  };
}

const draw = (more) => states.page({ door: DOOR, picked: PICKED, check: CHECK, ...more });

const choice = (over = {}) => ({ exam: "waec", session: "2025/2026", class_group_id: "21", ...over });

test("each sheet offers its own classes, and a class is kept when it is on the sheet", () => {
  assert.equal(firstClass(DOOR, "waec"), "21");
  assert.equal(firstClass({ classes: [] }, "waec"), "");
  assert.equal(classFor(DOOR, "waec", 22), "22");
  assert.equal(classFor(DOOR, "neco", 22), "11");
  const html = draw();
  assert.match(html, />SS 2A</);
  assert.doesNotMatch(html, />JSS 2A</);
});

test("the JSS 3 terms are asked for on the NECO sheet alone", () => {
  assert.doesNotMatch(draw(), /name="jss3_terms"/);
  assert.match(draw({ picked: { ...PICKED, exam: "neco", classGroupId: "11" } }), /name="jss3_terms"/);
  assert.match(urlFor("check/", { ...PICKED, jss3Terms: 2 }), /jss3_terms=0$/);
  assert.match(urlFor("check/", { ...PICKED, exam: "neco", jss3Terms: 2 }), /jss3_terms=2$/);
});

test("the check comes before the downloads, and never blocks one", () => {
  const html = draw();
  assert.ok(html.indexOf("Readiness check") < html.indexOf("Download the sheets"));
  assert.match(html, /2 things to look at/);
  assert.match(html, /blank on the sheets, never zero/);
  assert.match(html, /href="\/roll\/\?child=1"/);
  assert.match(html, /data-action="export" data-format="xlsx">Download Excel/);
  assert.match(html, /This is not an official form/);
  assert.match(html, /Left during the session, so not on these sheets: Bola Ade/);
});

test("a name is text, never markup", () => {
  assert.match(draw(), /Ada &lt;b&gt;Obi/);
  assert.doesNotMatch(draw(), /<b>Obi/);
});

test("with nothing approved there is no sheet to download", () => {
  const html = draw({ check: { ...CHECK, subjects: [] } });
  assert.match(html, /no approved CA yet/);
  assert.match(html, /data-format="xlsx" disabled/);
});

test("a submitted sheet says who and when, and offers the principal a reopen", () => {
  const html = draw({ check: SUBMITTED });
  assert.match(html, /Submitted on [^<]*2027 by Mrs Bello/);
  assert.match(html, /The CA on this sheet cannot be changed/);
  assert.doesNotMatch(html, /data-action="submit"/);
  assert.match(html, /data-ask="reopen:5"/);
  const administrator = states.page({ door: { ...DOOR, may_submit: false, may_reopen: false }, picked: PICKED, check: SUBMITTED });
  assert.doesNotMatch(administrator, /data-ask=/);
  assert.doesNotMatch(administrator, /data-action="submit"/);
});

test("a newer term on a locked sheet can be marked again", () => {
  const html = draw({ check: { ...SUBMITTED, subjects: [{ ...SUBMITTED.subjects[0], may_submit: true }] } });
  assert.match(html, /A newer term is on it now/);
  assert.match(html, /data-action="submit" data-subject="5"/);
});

test("a repeated year shows both sessions and asks for the other with a reason", () => {
  assert.match(draw(), /2023\/2024 and 2024\/2025\. The sheets use <b>2024\/2025<\/b>/);
  const asking = draw({ asking: "session:7-ss1" });
  assert.match(asking, /<option value="2023\/2024"/);
  assert.match(asking, /name="reason"[^>]*required/);
});

test("a subject's sheet leaves a missing term empty", () => {
  const html = states.sheetView({
    title: CHECK.title, subject: "Mathematics", headings: ["Student name", "SS 1 first term CA"],
    rows: [["Ada Obi", ""]], notes: ["Each term counts equally, whatever it was marked out of."],
  });
  assert.match(html, /<th scope="row">Ada Obi<\/th><td><\/td>/);
  assert.match(html, /Each term counts equally, whatever it was marked out of\./);
});

test("the page opens on the current session, checks on asking, and offers the file", async () => {
  forgetToken();
  const seen = [];
  const root = fakeRoot({ portal: "portal.test" });
  await mount(root, {
    fetchImpl: serve({
      "/ca-ledger/": { body: DOOR },
      "/ca-ledger/check/": { body: CHECK },
      "/ca-ledger/export/": { blob: "file", headers: { "Content-Disposition": 'attachment; filename="waec-cass-ss-2a.csv"' } },
    }, seen),
    makeUrl: () => "blob:1",
  });
  assert.match(root.innerHTML, /<option value="2025\/2026" selected>/);
  assert.doesNotMatch(root.innerHTML, /Readiness check/);

  await root.submit(choice(), { form: "choose" });
  assert.match(root.innerHTML, /Readiness check/);
  await root.click({ "data-action": "export", "data-format": "csv" });

  const sent = seen.find((s) => s.url.includes("export"));
  assert.deepEqual(sent.body, { exam: "waec", session: "2025/2026", class_group_id: 21, jss3_terms: 0, format: "csv", subject_id: null });
  assert.match(root.innerHTML, /href="blob:1" download="waec-cass-ss-2a\.csv"/);
});

test("marking and reopening draw what the server answers", async () => {
  forgetToken();
  const seen = [];
  const root = fakeRoot({});
  await mount(root, {
    fetchImpl: serve({
      "/ca-ledger/": { body: DOOR }, "/ca-ledger/check/": { body: CHECK },
      "/ca-ledger/submitted/": { body: SUBMITTED }, "/ca-ledger/reopen/": { status: 422, body: { detail: "Say why the sheet is being reopened." } },
      "/ca-ledger/session/": { body: { ...CHECK, repeats: [{ ...CHECK.repeats[0], used: "2023/2024", chosen_by: "Mrs Bello", reason: "Ill." }] } },
    }, seen),
  });
  await root.submit(choice(), { form: "choose" });
  await root.click({ "data-action": "submit", "data-subject": "5" });
  assert.match(root.innerHTML, /Submitted on/);
  assert.equal(seen.find((s) => s.url.includes("submitted/")).body.subject_id, 5);

  await root.click({ "data-action": "ask", "data-ask": "reopen:5" });
  assert.match(root.innerHTML, /Why is Mathematics being reopened\?/);
  await root.submit({ reason: " " }, { form: "reopen", id: "5" });
  assert.match(root.innerHTML, /Say why the sheet is being reopened\./);
  assert.match(root.innerHTML, /data-form="reopen"/);

  await root.submit({ reason: "Ill.", use_session: "2023/2024" }, { form: "session", id: "7-ss1" });
  const sent = seen.find((s) => s.url.includes("session/")).body;
  assert.deepEqual([sent.student_membership_id, sent.year, sent.use_session, sent.reason], [7, "ss1", "2023/2024", "Ill."]);
  assert.match(root.innerHTML, /Chosen by Mrs Bello: Ill\./);
});

test("anybody else is told so, and a refused write is a sentence and not a lost page", async () => {
  const root = fakeRoot({});
  await mount(root, { fetchImpl: serve({ "/ca-ledger/": { status: 403, body: { detail: "The CA ledger is for the principal." } } }) });
  assert.match(root.innerHTML, /data-state="not-yours"/);
  assert.match(root.innerHTML, /The CA ledger is for the principal\./);
  assert.deepEqual(answerFrom({ status: 403, body: { detail: "No." } }, { write: true }), { ok: false, note: "No." });
  assert.equal(answerFrom({ status: 401, body: { code: "session_expired" } }).refusal, "expired");
});
