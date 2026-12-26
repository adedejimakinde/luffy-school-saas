/** `/payroll/staff/`: everybody on the payroll, and one person's record (docs/payroll.md). */

import { REFUSAL, read, sendForm, write } from "../money/api.js";
import { back, count, day, money, note } from "../money/states.js";
import { todayIn } from "../web/dates.js";
import { BASE, changeList, esc, monthText, pill, refusal, said } from "./states.js";

const STAFF = `${BASE}staff/`;
const EMPLOYMENT = [["full_time", "Full time"], ["part_time", "Part time"], ["contract", "Contract"]];

const options = (list, chosen) =>
  list.map(([value, label]) => `<option value="${esc(value)}"${String(value) === String(chosen ?? "") ? " selected" : ""}>${esc(label)}</option>`).join("");
const text = (name, label, value, more = "", hint = "") =>
  `<label class="field">${label} <input name="${name}" value="${esc(value ?? "")}" autocomplete="off" ${more}>${hint ? `<span class="hint">${hint}</span>` : ""}</label>`;
const amount = (name, label, value, hint = "") => text(name, `${label} (₦)`, value, 'inputmode="decimal"', hint);
const date = (name, label, value, more = "") => text(name, label, value, `type="date" ${more}`);

/** A private number: what is kept is shown by its last four and is never sent back. */
const secret = (name, label, kept, more = "", hint = "") =>
  `<div>${text(name, label, "", more, kept ? `Kept: <b>${said(kept)}</b>. Leave this blank to keep it.` : hint)}${kept ? `<label class="tick"><input type="checkbox" name="clear" value="${name}"> Take this number off</label>` : ""}</div>`;

/** This month and the 47 after it, with one already chosen kept in the list. */
export function lastMonths(today, chosen = "") {
  const from = Number(today.slice(0, 4)) * 12 + Number(today.slice(5, 7)) - 1;
  const months = Array.from({ length: 48 }, (_, n) => `${Math.floor((from + n) / 12)}-${String(((from + n) % 12) + 1).padStart(2, "0")}`);
  return (chosen && !months.includes(chosen) ? [chosen, ...months] : months).map((m) => [m, monthText(m)]);
}

export function item(kind, i = {}, today = "2026-01-01") {
  const ends = i.months ? "months" : i.last_month ? "last" : "";
  const label = kind === "allowance" ? "allowance" : "deduction";
  return [
    `<div class="item" data-item="${kind}" data-id="${esc(i.id ?? "")}">`,
    text("item_name", kind === "allowance" ? "Allowance" : "Deduction", i.name, `maxlength="60" placeholder="${kind === "allowance" ? "Responsibility" : "Loan repayment"}"`),
    amount("item_amount", "Each month", i.amount),
    kind === "deduction"
      ? `<label class="field">Ends <select name="item_ends">${options([["", "When it is stopped"], ["months", "After a number of months"], ["last", "After a last month"]], ends)}</select></label>` +
        `<div data-ends="months"${ends === "months" ? "" : " hidden"}>${text("item_months", "How many months in all", i.months, 'inputmode="numeric"')}</div>` +
        `<div data-ends="last"${ends === "last" ? "" : " hidden"}><label class="field">Last month <select name="item_last">${options(lastMonths(today, i.last_month), i.last_month || today.slice(0, 7))}</select></label></div>`
      : "",
    `<button type="button" data-action="drop" aria-label="Take off this ${label}">Take off</button></div>`,
  ].join("");
}

const itemsOf = (s, kind, today) => s.items.filter((i) => i.kind === kind).map((i) => item(kind, i, today)).join("");

const RENT = {
  ready: `${pill("ok", "On file")}`,
  pending: `${pill("warn", "Being prepared")}`,
  failed: `${pill("stop", "Could not be kept")}`,
};

export const rentState = (s) =>
  s.rent_document
    ? `<p>${RENT[s.rent_document] || ""} ${esc(s.rent_problem)} ${s.rent_document === "ready" ? `<a href="${STAFF}${esc(s.staff_id)}/rent-document/" target="_blank" rel="noopener">Open it</a>` : ""}</p>`
    : "<p>No document is on file.</p>";

export function form(s, { today = "2026-01-01", adding = false } = {}) {
  const locked = s.may_edit ? "" : " disabled";
  return [
    `<form class="record" data-form="staff"><fieldset class="card"${locked}><legend>Who they are</legend>`,
    text("full_name", "Full name", s.full_name, 'maxlength="255" required'),
    '<div class="pair">',
    text("staff_number", "Staff number", s.staff_number, 'maxlength="32" required'),
    text("job", "Role", s.job, 'maxlength="80" required placeholder="Teacher"'),
    `<label class="field">Employment <select name="employment">${options(EMPLOYMENT, s.employment)}</select></label>`,
    date("starts_on", "Start date", s.starts_on, "required"),
    date("ends_on", "End date, if they are leaving", s.ends_on),
    s.may_edit
      ? `<label class="field">Their Classnode login <select name="user_id">${options([["", "No login"], ...s.logins.map((l) => [l.user_id, l.name])], s.user_id)}</select><span class="hint">Lets them see their payslips, and be told when their pay or bank details change.</span></label>`
      : "",
    `</div></fieldset><fieldset class="card"${locked}><legend>Pay each month</legend><div class="pair">`,
    amount("basic", "Basic", s.basic), amount("housing", "Housing", s.housing), amount("transport", "Transport", s.transport),
    "</div>",
    '<p class="quiet">Pension is worked out on these three. Any other allowance is taxed and has no pension on it.</p>',
    `<div data-items="allowance">${itemsOf(s, "allowance", today)}</div><button type="button" data-action="add" data-kind="allowance">Add an allowance</button>`,
    "<h3>Taken off each month</h3>",
    `<div data-items="deduction">${itemsOf(s, "deduction", today)}</div><button type="button" data-action="add" data-kind="deduction">Add a deduction</button>`,
    '<div class="pair">', amount("nhis", "Health insurance (NHIS), if any", s.nhis), "</div>",
    s.nhf_applies || s.nhf_opted_in ? `<label class="tick"><input type="checkbox" name="nhf_opted_in"${s.nhf_opted_in ? " checked" : ""}> Pays into the National Housing Fund (2.5% of basic)</label>` : "",
    `</fieldset><fieldset class="card"${locked}><legend>Bank</legend><div class="pair">`,
    text("bank_name", "Bank", s.bank_name, 'maxlength="80"'), text("account_name", "Account name", s.account_name, 'maxlength="255"'),
    secret("account_number", "Account number", s.account_number, 'inputmode="numeric" maxlength="14"', "10 digits"),
    `</div></fieldset><fieldset class="card"${locked}><legend>Tax, pension and housing fund numbers</legend><div class="pair">`,
    secret("tax_id", "Tax ID or NIN", s.tax_id, 'maxlength="24"'),
    text("pfa", "Pension fund administrator", s.pfa, 'maxlength="120"'),
    secret("rsa_pin", "RSA PIN", s.rsa_pin, 'maxlength="20"', "PEN and 12 digits"),
    secret("nhf_number", "NHF number, if they have one", s.nhf_number, 'maxlength="24"'),
    `</div></fieldset><fieldset class="card"${locked}><legend>Rent relief</legend>`,
    '<p class="quiet">20% of a year\'s rent, up to ₦500,000, comes off pay before tax. It counts only once the rent document is on file here, or somebody has seen it.</p><div class="pair">',
    amount("rent_year", "Rent for the year", s.rent_year),
    text("rent_seen_by", "Rent document seen by", s.rent_seen_by, 'maxlength="255"'),
    date("rent_seen_on", "Seen on", s.rent_seen_on, `max="${esc(today)}"`),
    "</div></fieldset>",
    '<p class="problem" role="alert" data-problem hidden></p>',
    s.may_edit
      ? `<div class="actions"><button type="submit" class="btn-primary">${adding ? "Add to the payroll" : "Save"}</button><a class="btn" href="/payroll/staff/">Cancel</a></div>`
      : "",
    "</form>",
  ].join("");
}

export function record(state) {
  const { staff: s, adding, today } = state;
  return [
    `<section class="state" data-state="record">${back("/payroll/staff/", "Staff records")}`,
    `<header class="page-head"><h1>${adding ? "Add a member of staff" : esc(s.full_name)}</h1></header>`,
    note(state),
    s.may_edit ? "" : "<p>Only an administrator can add staff or change pay and bank details.</p>",
    form(s, { today, adding }),
    !adding && s.may_edit
      ? `<form class="card" data-form="rent"><h2>Rent document</h2><div data-rent>${rentState(s)}</div>` +
        '<label class="field">Add or replace it <span class="hint">A photo or a PDF. Only an administrator can open it.</span><input type="file" name="document" accept="image/*,application/pdf" required></label>' +
        '<p class="problem" role="alert" data-problem hidden></p><button type="submit">Keep this document</button></form>'
      : "",
    s.changes.length ? `<details class="card"><summary><b>Changes to pay and bank details</b></summary>${changeList(s.changes, { named: false })}</details>` : "",
    "</section>",
  ].join("");
}

export function staffList(state) {
  const { rows, may_run: may } = state.list;
  const row = (s) => [
    `<li><a class="list-row" href="?id=${esc(s.staff_id)}" data-staff="${esc(s.staff_id)}"><span class="list-row-text"><span class="list-row-title">${esc(s.full_name)}</span>`,
    `<span class="list-row-sub">${esc(s.staff_number)}, ${esc(s.job)}, ${esc(s.employment)}. ${s.account ? said(s.account) : "No bank account"}${s.ends_on ? `. ${s.left ? "Left" : "Leaving"} ${day(s.ends_on)}` : ""}</span></span>`,
    `<b class="list-row-end">${esc(money(s.pay_kobo))}</b></a></li>`,
  ].join("");
  const [here, left] = [rows.filter((s) => !s.left), rows.filter((s) => s.left)];
  return [
    `<section class="state" data-state="staff">${back("/payroll/", "Payroll")}<header class="page-head"><div><h1>Staff records</h1><p>${count(here.length, "person", "people")} on the payroll. Pay is for a month, before deductions.</p></div>`,
    may ? '<a class="btn btn-primary" href="?new=1">Add a member of staff</a>' : "",
    "</header>",
    here.length ? `<ul class="card list-rows">${here.map(row).join("")}</ul>` : '<p class="blank">Nobody is on the payroll yet.</p>',
    left.length ? `<details class="card"><summary><b>Left (${esc(left.length)})</b></summary><ul class="list-rows">${left.map(row).join("")}</ul></details>` : "",
    "</section>",
  ].join("");
}

export function htmlFor(state, about = {}) {
  if (state.step === "staff") return staffList(state);
  return state.step === "record" ? record(state) : refusal(state.step, about);
}

const FIELDS = "full_name staff_number job employment starts_on ends_on user_id bank_name account_name account_number tax_id pfa rsa_pin nhf_number basic housing transport nhis rent_year rent_seen_by rent_seen_on".split(" ");

/** The form as the API takes it. */
export function typedIn(sheet) {
  const typed = new FormData(sheet);
  const out = Object.fromEntries(FIELDS.map((name) => [name, typed.get(name) || ""]));
  out.nhf_opted_in = typed.get("nhf_opted_in") !== null;
  out.clear = typed.getAll("clear");
  out.items = [...sheet.querySelectorAll("[data-item]")].map((row) => {
    const value = (name) => row.querySelector(`[name="${name}"]`)?.value || "";
    const ends = value("item_ends");
    return {
      id: Number(row.dataset.id) || null, kind: row.dataset.item, name: value("item_name"), amount: value("item_amount"),
      months: ends === "months" ? value("item_months") || "0" : "", last_month: ends === "last" ? value("item_last") : "",
    };
  });
  return out;
}

export async function mount(root, { fetchImpl = fetch, search = "", today = todayIn("Africa/Lagos"), moved = () => {} } = {}) {
  const asked = new URLSearchParams(search);
  const adding = asked.get("new") === "1";
  let id = asked.get("id");
  let state = { step: REFUSAL.WRONG_HOST };
  const draw = () => {
    root.innerHTML = htmlFor(state, { portal: root.dataset.portal || "" });
  };
  if (root.dataset.onSchool !== "yes") {
    draw();
    return state;
  }
  const first = await read(adding ? `${STAFF}new/` : id ? `${STAFF}${encodeURIComponent(id)}/` : STAFF, fetchImpl);
  if (!first.ok) state = { step: first.refusal || REFUSAL.NOT_YOURS };
  else state = adding || id ? { step: "record", staff: first.body, adding, today } : { step: "staff", list: first.body };
  draw();

  /** Refused: the form is left as it was typed. */
  const refused = (sheet, answer) => {
    if (answer.refusal) {
      state = { step: answer.refusal };
      return draw();
    }
    const problem = sheet.querySelector("[data-problem]");
    problem.textContent = answer.sentence;
    problem.hidden = false;
    return problem.scrollIntoView({ block: "center" });
  };

  root.addEventListener("submit", async (event) => {
    event.preventDefault();
    const sheet = event.target;
    const button = sheet.querySelector('[type="submit"]');
    button.disabled = true;
    if (sheet.dataset.form === "rent") {
      const answer = await sendForm(`${STAFF}${encodeURIComponent(id)}/rent-document/`, new FormData(sheet),
        "That did not go through. Check your connection and try again.", fetchImpl);
      button.disabled = false;
      if (!answer.ok) return refused(sheet, answer);
      sheet.querySelector("[data-problem]").hidden = true;
      // Only this card is drawn again: the record above it may have something typed and not saved.
      sheet.querySelector("[data-rent]").innerHTML = rentState(answer.body);
      return sheet.reset();
    }
    const answer = await write(id ? `${STAFF}${encodeURIComponent(id)}/` : STAFF, typedIn(sheet), fetchImpl);
    button.disabled = false;
    if (!answer.ok) return refused(sheet, answer);
    const wasNew = !id;
    id = String(answer.body.staff_id);
    if (wasNew) moved(`/payroll/staff/?id=${id}`);
    state = { step: "record", staff: answer.body, today, note: wasNew ? "Added to the payroll." : "Saved." };
    draw();
    return root.scrollIntoView?.();
  });
  root.addEventListener("change", ({ target }) => {
    if (target.name !== "item_ends") return;
    target.closest("[data-item]").querySelectorAll("[data-ends]").forEach((part) => {
      part.hidden = part.dataset.ends !== target.value;
    });
  });
  root.addEventListener("click", (event) => {
    const button = event.target.closest("[data-action]");
    if (!button) return;
    const { action, kind } = button.dataset;
    if (action === "drop") button.closest("[data-item]").remove();
    if (action === "add") {
      const list = root.querySelector(`[data-items="${kind}"]`);
      list.insertAdjacentHTML("beforeend", item(kind, {}, today));
      list.lastElementChild.querySelector("input").focus();
    }
  });
  return state;
}

if (typeof document !== "undefined") {
  const root = document.getElementById("payroll");
  if (root) {
    import("../web/dates.js").then((dates) => dates.enhanceDates(root), () => {});
    import("../web/picker.js").then((picker) => picker.enhanceSelects(root), () => {});
    mount(root, { search: window.location.search, moved: (url) => window.history.replaceState(null, "", url) });
  }
}
