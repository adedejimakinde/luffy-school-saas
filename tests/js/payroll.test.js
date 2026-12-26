/**
 * The payroll pages and a member of staff's payslips (docs/payroll.md): what each draws, that a
 * name typed at the school cannot run as markup, that nothing is taken off a part month until
 * somebody chooses, and that approving sends the fingerprint of the figures on the screen.
 */

import { test } from "node:test";
import assert from "node:assert/strict";

import { mount as mountPayroll, overview } from "../../static/payroll/app.js";
import { mount as mountRun, runPage } from "../../static/payroll/run-app.js";
import { labelOf } from "../../static/payroll/slip.js";
import { form, item, lastMonths, record, staffList } from "../../static/payroll/staff-app.js";
import { changeRow } from "../../static/payroll/states.js";
import { htmlFor as mineHtml, mount as mountMine } from "../../static/payslips/app.js";
import { forgetToken } from "../../static/web/http.js";
import { fakeRoot } from "./fake_dom.js";

const NASTY = '<img src=x onerror="alert(1)">';
const SCHOOL = { onSchool: "yes", portal: "app.classnode.co" };

const FIGURES = {
  gross_kobo: 22_000_000, untaxed_kobo: 0, pension_employee_kobo: 1_600_000, paye_kobo: 2_060_000, nhf_kobo: 0, nhis_kobo: 0,
  deducted_kobo: 500_000, net_kobo: 17_840_000, tax: { exempt: false },
};
const TAX = [{ label: "First {} at 0%", of: 80_000_000, kobo: 0 }, { label: "PAYE this month", kobo: 2_060_000, strong: true }];
const PART = { key: "part-month", text: "Musa Bello started on 11 March 2026.", suggested: "70967.74", name: "Part month: 21 of 31 days", reason: "Started on 11 March 2026" };
const CHANGE = {
  staff_id: 3, staff: "Musa Bello", added: false, by: "Ade Admin", at: "3 Mar 2026, 09:10", told: "Not emailed",
  details: [{ label: "Account number", was: "•••• 6789", now: "•••• 8777" }],
};
const RUN = {
  run_id: 7, month: "2026-03-01", locked: false, prepared_by: "Bola Bursar", approved_by: "", approved_at: null, may_run: true, may_prepare: true,
  people: [{ staff_id: 3, line_id: null, full_name: "Musa Bello", staff_number: "SM/01", account: "Wema Bank •••• 8777", figures: FIGURES, tax: TAX, warnings: [PART] }],
  left_out: [], cost_kobo: 24_220_000, changes: [CHANGE], adjustments: [], waiting: [], staff: [{ staff_id: 3, name: "Musa Bello" }], files: [],
  not_in_bank_file: [], mark: "abc",
  totals: { ...FIGURES, staff: 1, pension_employer_kobo: 2_000_000, nsitf_kobo: 220_000, itf_kobo: 0 },
};
const LOCKED = {
  ...RUN, locked: true, approved_by: "Ade Admin", approved_at: "28 Mar 2026, 10:00", people: [{ ...RUN.people[0], line_id: 40, warnings: [] }],
  files: [{ kind: "bank", label: "Bank transfer file", pfa: "" }, { kind: "pension", label: "Pension schedule: Demo & Co", pfa: "Demo & Co" }],
};
const SLIP = {
  line_id: 40, month: "2026-03-01", school: "St Mary's", full_name: "Musa Bello", staff_number: "SM/01", job: "Teacher", account: "Wema Bank •••• 8777",
  earnings: [{ label: "Basic", kobo: 10_000_000 }], deductions: [{ label: "PAYE", kobo: 2_060_000 }], untaxed: [], tax: TAX, exempt: false,
  minimum_wage_kobo: 7_000_000, gross_kobo: 22_000_000, deducted_kobo: 4_160_000, net_kobo: 17_840_000, employer_pension_kobo: 2_000_000, employer_rate: "10%",
};
const STAFF = {
  staff_id: 3, may_edit: true, full_name: "Musa Bello", staff_number: "SM/01", job: "Teacher", employment: "full_time", starts_on: "2024-09-01",
  account_number: "•••• 6789", tax_id: "", rsa_pin: "", nhf_number: "", basic: "100000.00", items: [], changes: [], logins: [], nhf_applies: false,
};
const OVERVIEW = {
  on: true, may_run: true, may_prepare: true, bursar_prepares: false, principal_views: false, staff: 2, months: ["2026-04-01"], trail: [],
  runs: [{ run_id: 7, month: "2026-03-01", locked: true, staff: 2, net_kobo: 24_705_000, approved_by: "Ade Admin", approved_at: "28 Mar 2026, 10:00" }],
  settings: { pension_applies: true, pension_employer_rate: 1250, pension_employee_rate: 800, nhf_applies: false, itf_applies: true, privacy_notice: "Words", notice_is_starter: true },
};

/** Answers each url from `routes`; every request it was sent is in `.sent`. */
function serve(routes) {
  const sent = [];
  const fetchImpl = async (url, options = {}) => {
    if (url === "/api/csrf/") return { status: 200, json: async () => ({ csrf_token: "t" }) };
    sent.push({ url, method: options.method || "GET", body: options.body ? JSON.parse(options.body) : null });
    const answer = routes[`${options.method || "GET"} ${url}`] || routes[url] || [404, { detail: "No such page." }];
    const [status, body] = typeof answer === "function" ? answer() : answer;
    return { status, json: async () => body, headers: { get: () => null } };
  };
  return Object.assign(fetchImpl, { sent });
}

test("switched off, the page says what payroll does and does not do, with one button", () => {
  const html = overview({ on: false, may_run: true });
  assert.match(html, /It never pays anybody, never holds your money and never files a return/);
  assert.match(html, /data-switch="payroll_on"/);
  assert.doesNotMatch(overview({ on: false, may_run: false }), /data-switch/);
});

test("the front page: the month to start, the months, and the settings for the administrator alone", () => {
  const html = overview(OVERVIEW);
  assert.match(html, /April 2026/);
  assert.match(html, /Approved and locked/);
  assert.match(html, /₦247,050\.00/);
  assert.match(html, /name="pension_employer_rate"[^>]*value="12\.5"/);
  assert.match(html, /Have this checked/);
  assert.match(html, /The Pension Reform Act sets a minimum number of staff/);
  assert.doesNotMatch(overview({ ...OVERVIEW, settings: null }), /data-settings/);
  assert.match(overview({ ...OVERVIEW, staff: 0 }), /Add your staff first/);
});

test("the approval screen lists each change with who, when and whether they were told", () => {
  const html = runPage({ run: RUN, left: new Set() });
  assert.match(html, /Pay and bank details changed since the last run/);
  assert.match(html, /••••&nbsp;6789 is now <b>••••&nbsp;8777<\/b>/);
  assert.match(html, /Ade Admin, 3\u00a0Mar\u00a02026, 09:10/);
  assert.match(html, /Not emailed/);
  assert.match(changeRow({ ...CHANGE, details: [{ label: "Loan", was: "₦5.00", now: "Taken off" }] }), /Loan: <b>taken off<\/b>, was ₦5\.00/);
  assert.match(runPage({ run: { ...RUN, changes: [] }, left: new Set() }), /No pay or bank details have changed/);
});

test("the tax label is on the screen, and a band's amount goes into its words", () => {
  assert.match(runPage({ run: RUN, left: new Set() }), /Worked out with the Nigeria Tax Act 2025 bands\. Check with your tax adviser\./);
  assert.equal(labelOf(TAX[0]), "First ₦800,000.00 at 0%");
  assert.match(runPage({ run: RUN, left: new Set(), open: 3 }), /First ₦800,000\.00 at 0%/);
});

test("a part month shows a deduction to use, change or leave, and only to somebody who prepares", () => {
  assert.match(runPage({ run: RUN, left: new Set() }), /value="70967\.74"/);
  assert.doesNotMatch(runPage({ run: RUN, left: new Set([3]) }), /Use this deduction/);
  const reader = runPage({ run: { ...RUN, may_run: false, may_prepare: false, staff: [] }, left: new Set() });
  assert.match(reader, /started on 11\u00a0March\u00a02026/);
  assert.doesNotMatch(reader, /Use this deduction|data-action="ask"|data-action="discard"|data-form="adjust"/);
});

test("a bursar prepares and is told who approves; a locked month offers files and no approval", () => {
  const bursar = runPage({ run: { ...RUN, may_run: false }, left: new Set() });
  assert.match(bursar, /Only an administrator can approve it/);
  assert.doesNotMatch(bursar, /data-action="ask"/);
  const locked = runPage({ run: LOCKED, left: new Set() });
  assert.match(locked, /data-file="\/api\/payroll\/runs\/7\/files\/pension\/" data-pfa="Demo &amp; Co"/);
  assert.match(locked, /This month is locked and cannot be changed/);
  assert.doesNotMatch(locked, /data-action="(ask|discard)"/);
});

test("approving asks first, then sends the mark of the figures shown; figures that moved are read again", async () => {
  forgetToken();
  const serving = serve({
    "GET /api/payroll/runs/7/": [200, RUN],
    "POST /api/payroll/runs/7/approve/": [409, { detail: "Something has changed since you opened this page." }],
  });
  const root = fakeRoot(SCHOOL);
  await mountRun(root, { fetchImpl: serving, search: "?id=7" });
  assert.equal(serving.sent.length, 1);
  await root.click({ "data-action": "ask" });
  assert.match(root.innerHTML, /Approve and lock\?/);
  assert.equal(serving.sent.length, 1, "asking sends nothing");
  await root.click({ "data-action": "approve" });
  assert.deepEqual(serving.sent.map((s) => [s.method, s.body]), [["GET", null], ["POST", { mark: "abc" }], ["GET", null]]);
  assert.match(root.innerHTML, /Something has changed since you opened this page/);
});

test("the staff form shows a private number masked and never as a value, and is shut to a reader", () => {
  const html = form(STAFF, { today: "2026-03-28" });
  assert.match(html, /Kept: <b>••••&nbsp;6789<\/b>\. Leave this blank to keep it\./);
  assert.match(html, /name="account_number" value=""/);
  assert.match(html, /name="clear" value="account_number"/);
  const reader = record({ staff: { ...STAFF, may_edit: false }, today: "2026-03-28" });
  assert.match(reader, /<fieldset class="card" disabled>/);
  assert.doesNotMatch(reader, /type="submit"/);
  assert.match(reader, /Only an administrator can add staff or change pay and bank details/);
});

test("a deduction ends when stopped, after months or after a last month", () => {
  assert.match(item("deduction", { months: 6 }), /<option value="months" selected>/);
  assert.match(item("deduction", { last_month: "2026-05" }), /<div data-ends="last">/);
  assert.doesNotMatch(item("allowance", {}), /item_ends/);
  assert.deepEqual(lastMonths("2026-12-28").slice(0, 2), [["2026-12", "December 2026"], ["2027-01", "January 2027"]]);
  assert.equal(lastMonths("2026-12-28", "2026-05")[0][0], "2026-05", "one already past stays in the list");
});

test("nothing typed at the school runs as markup", () => {
  const person = { ...RUN.people[0], full_name: NASTY, staff_number: NASTY, account: NASTY, warnings: [{ ...PART, text: NASTY, name: NASTY, reason: NASTY }] };
  const adjustment = { adjustment_id: 1, staff_id: 3, staff: NASTY, name: NASTY, kobo: 1, taxable: true, reason: NASTY, by: NASTY };
  const change = { ...CHANGE, staff: NASTY, by: NASTY, details: [{ label: NASTY, was: NASTY, now: NASTY }] };
  const pages = [
    runPage({ run: { ...RUN, people: [person], left_out: [NASTY], changes: [change], adjustments: [adjustment], staff: [{ staff_id: 3, name: NASTY }], prepared_by: NASTY }, left: new Set() }),
    runPage({ run: { ...LOCKED, not_in_bank_file: [NASTY], files: [{ kind: "pension", label: NASTY, pfa: NASTY }] }, left: new Set() }),
    record({ staff: { ...STAFF, full_name: NASTY, job: NASTY, bank_name: NASTY, items: [{ id: 1, kind: "deduction", name: NASTY, amount: NASTY }], logins: [{ user_id: 1, name: NASTY }], changes: [change] }, today: "2026-03-28" }),
    staffList({ list: { may_run: true, rows: [{ staff_id: 1, full_name: NASTY, staff_number: NASTY, job: NASTY, employment: NASTY, account: NASTY, pay_kobo: 1, ends_on: null, left: false }] } }),
    overview({ ...OVERVIEW, trail: [{ at: NASTY, who: NASTY, summary: NASTY }], settings: { ...OVERVIEW.settings, privacy_notice: NASTY } }),
    mineHtml({ step: "list", mine: { rows: [], changes: [change], notice: NASTY, show_notice: true } }),
    mineHtml({ step: "slip", slip: { ...SLIP, full_name: NASTY, job: NASTY, account: NASTY, earnings: [{ label: NASTY, kobo: 1, why: NASTY }], untaxed: [{ label: NASTY, kobo: 1, why: NASTY }] } }),
  ];
  for (const html of pages) assert.doesNotMatch(html, /<img/);
});

test("my payslips: the notice until it is read, then one tap to a payslip with its tax working", async () => {
  forgetToken();
  const serving = serve({
    "/api/payroll/mine/": [200, { rows: [{ line_id: 40, month: "2026-03-01", net_kobo: 17_840_000 }], notice: "What we keep", show_notice: true, changes: [{ ...CHANGE, told: "" }] }],
    "/api/payroll/mine/notice-read/": [200, { detail: "Thank you." }],
    "/api/payroll/mine/40/": [200, SLIP],
  });
  const root = fakeRoot(SCHOOL);
  let where = "";
  let move = null;
  await mountMine(root, { fetchImpl: serving, where: () => where, onMove: (show) => { move = show; } });
  assert.match(root.innerHTML, /data-notice/);
  assert.match(root.innerHTML, /If you did not expect one of these, tell the school office/);
  await root.click({ "data-action": "read" });
  assert.doesNotMatch(root.innerHTML, /data-notice/);
  where = "40";
  await move();
  assert.match(root.innerHTML, /How PAYE was worked out/);
  assert.match(root.innerHTML, /₦178,400\.00/);
  assert.match(root.innerHTML, /The school also pays <b>₦20,000\.00<\/b> \(10%\) into your pension/);
});

test("a refusal is one screen, and off a school's host nothing is asked", async () => {
  for (const mount of [mountPayroll, mountRun, mountMine]) {
    const root = fakeRoot(SCHOOL);
    await mount(root, { fetchImpl: serve({}) });
    assert.match(root.innerHTML, /This is not something you can open/);
    const serving = serve({});
    const portal = fakeRoot({ onSchool: "", portal: "app.classnode.co" });
    await mount(portal, { fetchImpl: serving });
    assert.match(portal.innerHTML, /on your school's own web address/i);
    assert.equal(serving.sent.length, 0);
  }
});
