/**
 * The four money pages (docs/money-reports.md): what each draws, that a name typed at the
 * school cannot run as markup, that no child is named on the overview, and that a refusal
 * is one screen or one sentence.
 */

import { test } from "node:test";
import assert from "node:assert/strict";

import * as api from "../../static/money/api.js";
import { mount as mountOverview, overview } from "../../static/money/app.js";
import { askedFrom, debtorList, mount as mountDebtors } from "../../static/money/debtors-app.js";
import { expenses, form, mount as mountExpenses, monthChoices } from "../../static/money/expenses-app.js";
import { income } from "../../static/money/income-app.js";
import { periodAsked, periodChooser } from "../../static/money/chooser.js";
import { money } from "../../static/money/states.js";
import { forgetToken } from "../../static/web/http.js";
import { fakeRoot } from "./fake_dom.js";

const NASTY = '<img src=x onerror="alert(1)">';
const TERMS = [{ term_id: 2, term: "Second term 2025/2026", is_current: true }, { term_id: 1, term: "First term 2025/2026", is_current: false }];
const SCHOOL = { onSchool: "yes", portal: "app.classnode.co" };

const OVERVIEW = {
  term_id: 2, term: "Second term 2025/2026", days: "12 January 2026 to today", may_record: true,
  received_kobo: 21_000_050, spent_kobo: 4_500_000, owed_kobo: 30_999_950, owing: 3, waiting: 0, waiting_kobo: 0,
  classes: [{ key: "4", name: "JSS 1A", students: 1, owed_kobo: 13_999_950 }],
  left: 1, left_kobo: 12_000_000, unplaced: 1, unplaced_kobo: 5_000_000,
};
const DEBTOR = {
  student_membership_id: 9, student: "Ada Obi", reference: "SM/001", class_name: "JSS 1A", guardian: "Mrs Obi", phone: "+2348031234567",
  brought_forward_kobo: 4_000_000, billed_kobo: 16_000_000, discounts_kobo: 0, paid_kobo: 6_000_050, owed_kobo: 13_999_950,
  last_payment_on: "2026-02-02",
};
const LIST = {
  terms: TERMS, term_id: 2, classes: [{ key: "4", name: "JSS 1A" }], narrowed: false,
  sections: [{ key: "4", title: "JSS 1A", rows: [DEBTOR], totals: { ...DEBTOR } }], totals: { owed_kobo: 13_999_950 },
  working: [{ label: "Billed", kobo: 16_000_000 }, { label: "Total owed", kobo: 13_999_950 }],
};
const EXPENSE = {
  expense_id: 7, status: "counted", description: "Diesel", category: "Diesel and power", salary_month: null, paid_to: "Total",
  method: "Cash", amount_kobo: 1_500_000, spent_on: "2026-02-20", recorded_by: "Bola Bursar", receipt: null,
  may_reverse: true, may_approve: false,
};
const CATEGORIES = [{ category_id: 1, name: "Salaries", is_salaries: true }, { category_id: 2, name: "Transport", is_salaries: false }];
const EXPENSES = {
  terms: TERMS, term_id: 2, rows: [EXPENSE], spent_kobo: 1_500_000, days: "12 January 2026 to today", may_record: true, may_approve: false,
  categories: CATEGORIES, methods: [{ value: "cash", label: "Cash" }, { value: "pos", label: "POS" }], expenses_need_approval: false,
};
const COLUMN = {
  label: "Second term", days: "12 January 2026 to today", payments_kobo: 21_000_050, payments_reversed_kobo: 0, refunds_kobo: 200_000,
  received_kobo: 20_800_050, spent_kobo: 1_500_000, left_kobo: 19_300_050, billed_kobo: 36_000_000, owed_kobo: 30_999_950,
  waiting: 1, waiting_kobo: 6_500_000, unmatched: 0, unmatched_kobo: 0,
};

/** Answers each url from `routes`; every request it was sent is in `.sent`. */
function serve(routes) {
  const sent = [];
  const fetchImpl = async (url, options = {}) => {
    if (url === "/api/csrf/") return { status: 200, json: async () => ({ csrf_token: "t" }) };
    sent.push([options.method || "GET", url, options.body]);
    const value = routes[url.split("?")[0]];
    if (!value) throw new Error(`no stub for ${url}`);
    return { status: value.status || 200, json: async () => value.body };
  };
  return Object.assign(fetchImpl, { sent });
}

test("the overview shows the three figures, links each to its report, and names no child", async () => {
  const root = fakeRoot(SCHOOL);
  await mountOverview(root, { fetchImpl: serve({ "/api/money/overview/": { body: OVERVIEW } }) });
  for (const [figure, amount, href] of [
    ["received", "₦210,000.50", "/money/income/"], ["spent", "₦45,000", "/money/expenses/"], ["owed", "₦309,999.50", "/money/debtors/"],
  ]) {
    assert.match(root.innerHTML, new RegExp(`href="${href}" data-figure="${figure}".*?${amount.replace(".", "\\.")}`));
  }
  assert.match(root.innerHTML, /href="\/money\/debtors\/\?section=4"/);
  assert.match(root.innerHTML, /JSS 1A<\/span><span class="list-row-sub">1 student owes/);
  assert.match(root.innerHTML, /href="\/money\/debtors\/\?section=left"/);
  // Even if the server ever sent a name, the overview has nowhere to put one.
  assert.doesNotMatch(overview({ ...OVERVIEW, classes: [{ ...OVERVIEW.classes[0], student: "Ada Obi" }] }), /Ada/);
});

test("only somebody who may record is offered the button", () => {
  assert.match(overview(OVERVIEW), /Record an expense/);
  assert.doesNotMatch(overview({ ...OVERVIEW, may_record: false }), /Record an expense/);
  assert.doesNotMatch(expenses({ list: { ...EXPENSES, may_record: false, rows: [{ ...EXPENSE, may_reverse: false }] } }), /data-action|<form class="card/);
});

test("the debtor list shows every column, the total and how it is made", () => {
  const drawn = debtorList({ list: LIST, asked: {} });
  for (const text of ["Ada Obi", "Mrs Obi", "₦40,000", "₦160,000", "₦60,000.50", "₦139,999.50", "How the total is made"]) {
    assert.ok(drawn.includes(text), text);
  }
  assert.match(drawn, /href="tel:\+2348031234567"/);
  assert.match(drawn, /in the whole school/);
  assert.match(debtorList({ list: { ...LIST, narrowed: true, working: [] }, asked: {} }), /1 student shown/);
  assert.match(debtorList({ list: { ...LIST, sections: [], narrowed: true }, asked: {} }), /Nobody owes under these filters/);
});

test("nothing typed at the school runs as markup", () => {
  const drawn = [
    debtorList({ list: { ...LIST, sections: [{ ...LIST.sections[0], title: NASTY, rows: [{ ...DEBTOR, student: NASTY, guardian: NASTY, phone: NASTY }] }] }, asked: { least: NASTY } }),
    expenses({
      list: { ...EXPENSES, categories: [{ category_id: 1, name: NASTY }], rows: [{ ...EXPENSE, description: NASTY, paid_to: NASTY, category: NASTY, status: "reversal", reverses: 6, reason: NASTY }] },
      note: NASTY, recording: true, key: "k", today: "2026-02-20",
    }),
    income({ report: { terms: TERMS, term_id: 2, now: COLUMN, categories: [{ name: NASTY, now_kobo: 1, previous_kobo: 0 }], label: "x" }, problem: NASTY }),
    overview({ ...OVERVIEW, classes: [{ key: "4", name: NASTY, students: 1, owed_kobo: 1 }] }),
  ];
  for (const html of drawn) {
    assert.ok(!html.includes("<img"), html.slice(0, 200));
    assert.ok(html.includes("&lt;img"));
  }
});

test("a link to one class is what the debtor page asks for first", async () => {
  assert.deepEqual(askedFrom("?section=left&earlier_only=true"), { term_id: null, section: "left", least: "", earlier_only: true });
  const fetchImpl = serve({ "/api/money/debtors/": { body: LIST } });
  await mountDebtors(fakeRoot(SCHOOL), { fetchImpl, search: "?section=4" });
  assert.deepEqual(fetchImpl.sent[0].slice(0, 2), ["GET", "/api/money/debtors/?section=4"]);
});

test("the form asks for everything an expense records, and salaries for a month", () => {
  const drawn = form({ ...EXPENSES, today: "2026-02-20", key: "abc" });
  for (const name of ["amount", "category_id", "salary_month", "description", "paid_to", "method", "spent_on", "receipt", "form_key"]) {
    assert.match(drawn, new RegExp(`name="${name}"`));
  }
  assert.match(drawn, /accept="image\/\*,application\/pdf"/);
  assert.match(drawn, /data-salaries="1"/);
  assert.doesNotMatch(drawn, /wait for the proprietor/);
  assert.match(form({ ...EXPENSES, expenses_need_approval: true, today: "2026-02-20", key: "k" }), /wait for the proprietor/);
  assert.deepEqual(monthChoices("2026-02-20").slice(0, 3), [["2026-02", "February 2026"], ["2026-01", "January 2026"], ["2025-12", "December 2025"]]);
});

test("a reversal says what it undoes, and its original offers no second one", () => {
  const drawn = expenses({ list: { ...EXPENSES, rows: [
    { ...EXPENSE, expense_id: 8, status: "reversal", reverses: 7, reason: "Keyed twice", amount_kobo: -1_500_000, may_reverse: false },
    { ...EXPENSE, status: "reversed", reversed_by: "Bola Bursar", reversed_reason: "Keyed twice", may_reverse: false },
  ] } });
  assert.match(drawn, /-₦15,000/);
  assert.match(drawn, /Reverses number 7: Keyed twice/);
  assert.match(drawn, /Reversed by Bola Bursar: Keyed twice/);
  assert.doesNotMatch(drawn, /data-action="reverse"/);
});

test("reversing asks for a reason first and writes nothing until it is given", async () => {
  const fetchImpl = serve({ "/api/money/expenses/": { body: EXPENSES } });
  const root = fakeRoot(SCHOOL);
  await mountExpenses(root, { fetchImpl, today: "2026-02-20" });
  await root.click({ "data-action": "reverse", "data-id": "7" });
  assert.match(root.innerHTML, /name="reason" maxlength="255" required/);
  assert.ok(fetchImpl.sent.every(([method]) => method === "GET"));
});

test("approving posts once, and a refusal shows the server's sentence in place", async () => {
  forgetToken();
  const detail = "You recorded this expense, so another administrator has to approve it.";
  const waiting = { ...EXPENSES, rows: [{ ...EXPENSE, status: "waiting", may_approve: true }] };
  const fetchImpl = serve({ "/api/money/expenses/": { body: waiting }, "/api/money/expenses/7/approve/": { status: 403, body: { detail } } });
  const root = fakeRoot(SCHOOL);
  await mountExpenses(root, { fetchImpl, search: "?waiting=1", today: "2026-02-20" });
  assert.equal(fetchImpl.sent[0][1], "/api/money/expenses/?waiting=true");
  await root.click({ "data-action": "approve", "data-id": "7" });
  assert.equal(fetchImpl.sent.filter(([method]) => method === "POST").length, 1);
  assert.ok(root.innerHTML.includes(detail));
  assert.match(root.innerHTML, /data-expense="7"/);
});

test("the income report carries its label, what is not counted, and the previous term when there is one", () => {
  const label = "This report counts money actually received and spent, not fees still owed.";
  const report = { terms: TERMS, term_id: 2, now: COLUMN, categories: [{ name: "Transport", now_kobo: 1_500_000, previous_kobo: 900_000 }], label };
  const alone = income({ report });
  assert.ok(alone.includes(label));
  assert.match(alone, /1 expense waiting for approval, ₦65,000/);
  assert.match(alone, /₦193,000\.50/);
  assert.match(alone, /Less refunds given.*?-₦2,000/);
  assert.doesNotMatch(alone, /First term<\/th>/);
  const both = income({ report: { ...report, previous: { ...COLUMN, label: "First term", spent_kobo: 900_000 } } });
  assert.match(both, /First term<\/th>/);
  assert.match(both, /₦9,000/);
});

test("the chooser offers the terms, or two dates once asked for", () => {
  assert.doesNotMatch(periodChooser({ terms: TERMS, termId: 2 }), /name="start"/);
  assert.match(periodChooser({ terms: TERMS, termId: 2, dates: true }), /name="start"/);
  assert.deepEqual(periodAsked({ type: "change", target: { dataset: { period: "" }, value: "1" } }), { asked: { term_id: 1 } });
  assert.deepEqual(periodAsked({ type: "change", target: { dataset: { period: "" }, value: "dates" } }), { dates: true });
  assert.equal(periodAsked({ type: "change", target: { dataset: {}, value: "x" } }), null);
});

test("a refusal is one screen that says which, and the portal is asked nothing", async () => {
  for (const [status, body, said] of [
    [404, {}, /not something you can open/], [401, { code: "session_expired" }, /session has ended/], [500, {}, /not working/],
  ]) {
    const root = fakeRoot(SCHOOL);
    await mountOverview(root, { fetchImpl: serve({ "/api/money/overview/": { status, body } }) });
    assert.match(root.innerHTML, said);
  }
  const fetchImpl = serve({});
  const root = fakeRoot({ onSchool: "no" });
  await mountOverview(root, { fetchImpl });
  assert.equal(fetchImpl.sent.length, 0);
  assert.match(root.innerHTML, /school's own web address/);
});

test("amounts below nothing carry their sign, and only what is set is asked for", () => {
  assert.equal(money(-1_500_050), "-₦15,000.50");
  assert.equal(api.query({ term_id: 2, section: "", least: null, earlier_only: false }), "?term_id=2");
  assert.equal(api.query({}), "");
});
