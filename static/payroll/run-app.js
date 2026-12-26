/** `/payroll/run/`: one month, looked over, put right, approved, and its files (docs/payroll.md). */

import { REFUSAL, read, write } from "../money/api.js";
import { back, count, money, note, saveFile } from "../money/states.js";
import { BASE, changeList, esc, month, pill, refusal, said } from "./states.js";
import { TAX_NOTE, labelOf, rows as lines, slip } from "./slip.js";

const naira = (kobo) => esc(money(kobo));
const others = (f) => f.nhf_kobo + f.nhis_kobo + f.deducted_kobo;

function changes(run) {
  if (!run.changes.length) {
    return run.locked ? "" : '<p class="quiet" data-changes>No pay or bank details have changed since the last approved run.</p>';
  }
  const card = `<p>${run.locked ? "Shown to the administrator before this month was approved." : "Check each one with the person it is about before you approve. A changed bank account is the usual way salaries are stolen."}</p>${changeList(run.changes)}`;
  return run.locked
    ? `<details class="card" data-changes><summary><b>Pay and bank details changed before this run (${run.changes.length})</b></summary>${card}</details>`
    : `<section class="card card-action" data-changes><h2>Pay and bank details changed since the last run</h2>${card}</section>`;
}

/** A warning, and for a part month a deduction to take, change or leave. */
function warning(person, w, { may, left }) {
  const help = w.suggested && may && !left.has(person.staff_id)
    ? `<form class="chooser" data-form="part-month" data-staff="${esc(person.staff_id)}" data-name="${esc(w.name)}" data-reason="${esc(w.reason)}">` +
      `<label class="field">Take off (₦) <input name="amount" inputmode="decimal" autocomplete="off" value="${esc(w.suggested)}" required></label>` +
      '<button type="submit" class="btn-primary">Use this deduction</button><button type="button" data-action="leave" ' +
      `data-id="${esc(person.staff_id)}">Leave it</button></form>`
    : "";
  return `<li data-warning="${esc(w.key)}">${said(w.text)}${help}</li>`;
}

function warnings(run, state) {
  const all = run.people.flatMap((p) => p.warnings.map((w) => warning(p, w, { may: run.may_prepare, left: state.left })));
  const out = run.left_out.length
    ? [...all, `<li data-warning="left-out">No pay is set, so not in this run: ${esc(run.left_out.join(", "))}.</li>`]
    : all;
  return out.length ? `<section class="card" data-warnings><h2>Look at these</h2><ul class="changes">${out.join("")}</ul></section>` : "";
}

const working = (p, across) =>
  `<tr class="working"><td class="stack-full" colspan="${across}"><ul class="steps">${p.tax.map((r) => `<li${r.strong ? ' class="total"' : ""}><span>${labelOf(r)}</span><span class="num">${naira(r.kobo)}</span></li>`).join("")}</ul>${p.figures.tax.exempt ? "<p>At or below the minimum wage, so no PAYE.</p>" : ""}<p class="quiet">${TAX_NOTE}</p></td></tr>`;

function people(run, open) {
  // A column for one-time amounts that are not pay, only in a month that has one.
  const untaxed = run.people.some((p) => p.figures.untaxed_kobo);
  const heads = ["Gross", "Pension", "PAYE", "Other", ...(untaxed ? ["Not taxed"] : []), "Net pay"];
  const row = (p) => {
    const f = p.figures;
    return `<tr data-person="${esc(p.staff_id)}"><td class="stack-head"><span>${esc(p.full_name)}<br><small>${esc(p.staff_number)}. ${p.account ? said(p.account) : "No bank account"}</small></span></td>` +
      [f.gross_kobo, f.pension_employee_kobo, f.paye_kobo, others(f), ...(untaxed ? [f.untaxed_kobo] : []), f.net_kobo].map((k, i, all) => `<td class="num" data-label="${heads[i]}">${i === all.length - 1 ? `<b>${naira(k)}</b>` : naira(k)}</td>`).join("") +
      (p.line_id
        ? `<td class="stack-full"><button type="button" data-action="payslip" data-id="${esc(p.line_id)}">Payslip</button></td></tr>`
        : `<td class="stack-full"><button type="button" data-action="working" data-id="${esc(p.staff_id)}" aria-label="How ${esc(p.full_name)}'s PAYE was worked out" aria-expanded="${open === p.staff_id}">Working</button></td></tr>${open === p.staff_id ? working(p, heads.length + 2) : ""}`);
  };
  return [
    '<section class="card" data-people><h2>Staff</h2><div class="table-scroll"><table class="stack"><thead><tr><th>Name</th>',
    heads.map((h) => `<th class="num">${h}</th>`).join(""),
    `<th></th></tr></thead><tbody>${run.people.map(row).join("")}</tbody></table></div>`,
    `<p class="quiet">Other is NHF, NHIS and the deductions set on each record.${untaxed ? " Not taxed is one-time amounts marked as not pay." : ""}</p>`,
    `<p data-tax-note>${TAX_NOTE}</p></section>`,
  ].join("");
}

function totals(run) {
  const t = run.totals;
  const list = [
    { label: "Gross pay", kobo: t.gross_kobo },
    ...(t.untaxed_kobo ? [{ label: "One-time amounts not taxed", kobo: t.untaxed_kobo }] : []),
    { label: "Staff pension", kobo: -t.pension_employee_kobo }, { label: "PAYE", kobo: -t.paye_kobo },
    ...(t.nhf_kobo ? [{ label: "NHF", kobo: -t.nhf_kobo }] : []), ...(t.nhis_kobo ? [{ label: "NHIS", kobo: -t.nhis_kobo }] : []),
    ...(t.deducted_kobo ? [{ label: "Other deductions", kobo: -t.deducted_kobo }] : []),
    { label: `Net pay to ${t.staff} staff`, kobo: t.net_kobo, strong: true },
  ];
  const school = [
    { label: "Employer pension", kobo: t.pension_employer_kobo }, { label: "NSITF, 1% of payroll", kobo: t.nsitf_kobo },
    ...(t.itf_kobo ? [{ label: "ITF, 1% of payroll", kobo: t.itf_kobo }] : []),
    { label: "Total cost to the school", kobo: run.cost_kobo, strong: true },
  ];
  return `<div class="two"><section class="card" data-totals><h2>Totals</h2><table class="lines"><tbody>${lines(list)}</tbody></table></section>` +
    `<section class="card" data-charges><h2>The school also pays</h2><table class="lines"><tbody>${lines(school)}</tbody></table><p class="quiet">None of this is taken from staff.</p></section></div>`;
}

const adjustmentRow = (a, off) =>
  `<li data-adjustment="${esc(a.adjustment_id)}"><b>${esc(a.staff)}</b>, ${esc(a.name)}: ${naira(a.kobo)}${a.taxable ? "" : ", not taxed"}<p class="quiet">${esc(a.reason)} (${esc(a.by)})</p>` +
  `${off ? `<button type="button" data-action="take-off" data-id="${esc(a.adjustment_id)}">Take off</button>` : ""}</li>`;

function adjustments(run) {
  const waiting = run.locked ? run.waiting : run.adjustments;
  const used = run.locked && run.adjustments.length
    ? `<section class="card"><h2>Adjustments in this run</h2><ul class="changes">${run.adjustments.map((a) => adjustmentRow(a, false)).join("")}</ul></section>`
    : "";
  if (!run.may_prepare) {
    return used + (!run.locked && waiting.length ? `<section class="card"><h2>Adjustments</h2><ul class="changes">${waiting.map((a) => adjustmentRow(a, false)).join("")}</ul></section>` : "");
  }
  return [
    used,
    `<section class="card" data-adjustments><h2>${run.locked ? "Put something right in the next run" : "Adjustments"}</h2>`,
    run.locked ? "<p>This month is locked and cannot be changed. Add an adjustment, and it goes into the next run with its reason.</p>" : "",
    waiting.length ? `<ul class="changes">${waiting.map((a) => adjustmentRow(a, true)).join("")}</ul>` : "",
    '<details data-adjust><summary><b>Add an adjustment</b></summary><form class="record" data-form="adjust"><div class="pair">',
    `<label class="field">For <select name="staff_id" required><option value="">Choose one</option>${run.staff.map((s) => `<option value="${esc(s.staff_id)}">${esc(s.name)}</option>`).join("")}</select></label>`,
    '<label class="field">Name, as on the payslip <input name="name" maxlength="60" autocomplete="off" placeholder="Arrears for February" required></label>',
    '<label class="field">Add or take off <select name="way"><option value="">Add to their pay</option><option value="off">Take off their pay</option></select></label>',
    '<label class="field">Amount (₦) <input name="amount" inputmode="decimal" autocomplete="off" required></label></div>',
    '<label class="field">Why <input name="reason" maxlength="255" autocomplete="off" required></label>',
    '<label class="tick"><input type="checkbox" name="taxable" checked> It is pay, so it is taxed</label>',
    '<p class="quiet">Untick it only for money that is not pay, such as paying back a cost. It is counted once in the tax for the year, and has no pension on it.</p>',
    '<button type="submit" class="btn-primary">Add it</button></form></details></section>',
  ].join("");
}

function files(run) {
  if (!run.files.length) return "";
  return [
    '<section class="card" data-files><h2>Files</h2><p>Send these to your bank, the state revenue service and the pension funds. They hold full account and ID numbers, so keep them safe. Each one taken is recorded.</p>',
    `<p class="actions">${run.files.map((f) => `<button type="button" data-file="${BASE}runs/${esc(run.run_id)}/files/${esc(f.kind)}/" data-pfa="${esc(f.pfa)}">${esc(f.label)}</button>`).join("")}</p>`,
    run.not_in_bank_file.length ? `<p data-not-in-bank>${pill("warn", "Not in the bank file")} ${esc(run.not_in_bank_file.join(", "))}. Pay them another way.</p>` : "",
    "</section>",
  ].join("");
}

function approval(run, confirming) {
  if (run.locked) return "";
  if (!run.may_run) return `<p>${run.may_prepare ? "Only an administrator can approve it." : ""}</p>${run.may_prepare ? discard : ""}`;
  if (!confirming) return `<div class="actions"><button type="button" class="btn-primary" data-action="ask">Approve ${month(run.month)}</button>${discard}</div>`;
  return [
    '<section class="card card-action" data-confirm><h2>Approve and lock?</h2>',
    `<p><b>${naira(run.totals.net_kobo)}</b> net to ${count(run.totals.staff, "person", "people")}. Each of them can then see their payslip, and ${month(run.month)} can never be changed. A mistake is put right in the next run.</p>`,
    '<div class="actions"><button type="button" class="btn-primary" data-action="approve">Approve and lock</button><button type="button" data-action="not-yet">Not yet</button></div></section>',
  ].join("");
}
const discard = '<button type="button" data-action="discard">Discard this draft</button>';

export function runPage(state) {
  const { run } = state;
  return [
    `<section class="state" data-state="run">${back("/payroll/", "Payroll")}<header class="page-head"><div><h1>Payroll for ${month(run.month)}</h1>`,
    `<p>${run.locked ? `Approved by ${esc(run.approved_by)}, ${said(run.approved_at)}` : `Prepared by ${esc(run.prepared_by)}`}</p></div>${run.locked ? pill("ok", "Approved and locked") : pill("warn", "Draft")}</header>`,
    note(state),
    files(run), changes(run), warnings(run, state),
    run.people.length ? people(run, state.open) + totals(run) : '<p class="blank">There is nobody to pay in this month.</p>',
    adjustments(run),
    run.people.length || !run.may_prepare ? approval(run, state.confirming) : discard,
    "</section>",
  ].join("");
}

export function htmlFor(state, about = {}) {
  if (state.step === "run") return runPage(state);
  if (state.step === "slip") {
    return `<section class="state" data-state="payslip"><p class="back"><button type="button" data-action="back">Back to the run</button></p>${note(state)}${slip(state.slip, { office: true })}</section>`;
  }
  return refusal(state.step, about);
}

export async function mount(root, { fetchImpl = fetch, search = "", go = () => {} } = {}) {
  const id = encodeURIComponent(new URLSearchParams(search).get("id") || "0");
  const url = `${BASE}runs/${id}/`;
  const left = new Set();
  let state = { step: REFUSAL.WRONG_HOST };
  const draw = () => {
    root.innerHTML = htmlFor(state, { portal: root.dataset.portal || "" });
  };
  const show = async (more = {}) => {
    const answer = await read(url, fetchImpl);
    state = answer.ok ? { step: "run", run: answer.body, left, ...more } : { step: answer.refusal || REFUSAL.BROKEN };
    draw();
  };
  const top = () => root.querySelector('[role="alert"], [role="status"]')?.scrollIntoView({ block: "center" });
  /** Do one thing, then read the run again. A sentence shows in place, over the figures as they are now. */
  const act = async (path, payload, done) => {
    const answer = await write(`${BASE}${path}`, payload, fetchImpl);
    if (answer.ok && typeof done === "function") return done();
    if (answer.refusal) {
      state = { step: answer.refusal };
      return draw();
    }
    await show(answer.ok ? { note: done } : { problem: answer.sentence });
    return top();
  };
  if (root.dataset.onSchool !== "yes") {
    draw();
    return state;
  }
  await show();

  root.addEventListener("submit", async (event) => {
    event.preventDefault();
    const sheet = event.target;
    const typed = new FormData(sheet);
    const { form: what, staff, name, reason } = sheet.dataset;
    if (what === "part-month") {
      return act("adjustments/", {
        staff_id: Number(staff), name, reason, amount: typed.get("amount"), takes_away: true, part_month: state.run.month.slice(0, 7),
      }, "The deduction for the part month is in this run.");
    }
    if (what !== "adjust") return null;
    const answer = await write(`${BASE}adjustments/`, {
      staff_id: Number(typed.get("staff_id")) || null, name: typed.get("name"), amount: typed.get("amount"),
      takes_away: typed.get("way") === "off", reason: typed.get("reason"), taxable: typed.get("taxable") !== null,
    }, fetchImpl);
    if (answer.sentence) {
      // What was typed stays.
      sheet.querySelector("[data-problem]")?.remove();
      return sheet.insertAdjacentHTML("beforeend", `<p class="problem" role="alert" data-problem>${esc(answer.sentence)}</p>`);
    }
    if (answer.refusal) {
      state = { step: answer.refusal };
      return draw();
    }
    await show({ note: state.run.locked ? "The adjustment is waiting for the next run." : "The adjustment is in this run." });
    return top();
  });
  root.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-action], [data-file], [data-pdf]");
    if (!button) return null;
    const { action, id: about, pdf } = button.dataset;
    if (button.dataset.file || pdf) {
      if (pdf) button.dataset.file = `${BASE}payslips/${pdf}/pdf/`;
      const result = await saveFile(button, pdf ? {} : { pfa: button.dataset.pfa }, { fetchImpl });
      state = result.step ? result : { ...state, note: "", problem: "", ...result };
      draw();
      return top();
    }
    if (action === "payslip") {
      const answer = await read(`${BASE}payslips/${encodeURIComponent(about)}/`, fetchImpl);
      state = answer.ok ? { step: "slip", slip: answer.body, run: state.run, left } : { step: answer.refusal || REFUSAL.BROKEN };
    } else if (action === "back") state = { step: "run", run: state.run, left };
    else if (action === "working") state = { ...state, open: state.open === Number(about) ? null : Number(about) };
    else if (action === "leave") left.add(Number(about));
    else if (action === "ask") state = { ...state, confirming: true, note: "", problem: "" };
    else if (action === "not-yet") state = { ...state, confirming: false };
    else {
      button.disabled = true;
      if (action === "take-off") return act(`adjustments/${encodeURIComponent(about)}/remove/`, {}, "The adjustment is taken off.");
      if (action === "discard") return act(`runs/${id}/discard/`, {}, () => go("/payroll/"));
      return act(`runs/${id}/approve/`, { mark: state.run.mark }, "Approved and locked. Staff can see their payslips, and the files are ready.");
    }
    return draw();
  });
  return state;
}

if (typeof document !== "undefined") {
  const root = document.getElementById("payroll");
  if (root) {
    import("../web/picker.js").then((picker) => picker.enhanceSelects(root), () => {});
    mount(root, { search: window.location.search, go: (url) => window.location.assign(url) });
  }
}
