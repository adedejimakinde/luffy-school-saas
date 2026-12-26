/** `/payroll/`: switch it on, start a month, see the months, and choose how it works (docs/payroll.md). */

import { REFUSAL, read, write } from "../money/api.js";
import { count, money, note } from "../money/states.js";
import { BASE, esc, month, monthText, pill, refusal, said } from "./states.js";

const tick = (name, label, on, hint = "") =>
  `<label class="tick"><input type="checkbox" name="${name}"${on ? " checked" : ""}> ${label}</label>${hint ? `<p class="quiet">${hint}</p>` : ""}`;
const rate = (hundredths) => String(hundredths / 100);

export function switchOn({ may_run: may }) {
  return [
    '<section class="state" data-state="off"><header class="page-head"><h1>Payroll</h1></header><section class="card">',
    "<h2>Payroll is off</h2>",
    "<p>Keep your staff's pay in one place, work out PAYE and pension each month, give each person a payslip, and take the files your bank, the state revenue service and the pension funds ask for.</p>",
    "<p>Classnode works the figures out. It never pays anybody, never holds your money and never files a return: you do those with the files.</p>",
    "<p>Only you see salaries, unless you let the bursar prepare payroll or the principal view it.</p>",
    may ? '<button type="button" class="btn-primary" data-switch="payroll_on" data-on="yes">Switch payroll on</button>' : "",
    "</section></section>",
  ].join("");
}

function start({ months, staff }) {
  if (!months.length) return "";
  if (!staff) {
    return '<section class="empty-card" data-empty="staff"><h2>Add your staff first</h2><p>Each person\'s pay and bank details are entered once and used every month.</p>' +
      '<a class="btn btn-primary" href="/payroll/staff/?new=1">Add a member of staff</a></section>';
  }
  return '<form class="card chooser" data-form="start"><label class="field">Month to pay <select name="month">' +
    `${months.map((m) => `<option value="${esc(m)}">${monthText(m)}</option>`).join("")}</select></label>` +
    '<button type="submit" class="btn-primary">Start the draft</button></form>';
}

const runRow = (r) => [
  `<li><a class="list-row" href="/payroll/run/?id=${esc(r.run_id)}" data-run="${esc(r.run_id)}"><span class="list-row-text">`,
  `<span class="list-row-title">${month(r.month)} ${r.locked ? pill("ok", "Approved and locked") : pill("warn", "Draft")}</span>`,
  `<span class="list-row-sub">${r.locked ? `${count(r.staff, "member", "members")} of staff. Approved by ${esc(r.approved_by)}, ${said(r.approved_at)}` : "Look at it, then approve it"}</span></span>`,
  `<b class="list-row-end">${r.locked ? esc(money(r.net_kobo)) : ""}</b></a></li>`,
].join("");

function settings(o) {
  const s = o.settings;
  if (!s) return "";
  return [
    '<details class="card" data-settings><summary><b>Settings</b></summary>',
    '<form data-form="who"><fieldset><legend>Who else can see payroll</legend>',
    tick("payroll_bursar_prepares", "Bursar can prepare payroll", o.bursar_prepares,
      "The bursar then sees every salary, can start a month, add adjustments and take the files. Only an administrator adds staff, changes pay or bank details, and approves."),
    tick("payroll_principal_views", "Principal can view payroll", o.principal_views, "The principal then sees every salary, and can change nothing."),
    "</fieldset></form>",
    '<form data-form="rates"><fieldset><legend>Pension, housing fund and training fund</legend>',
    tick("pension_applies", "Pension applies", s.pension_applies,
      "The Pension Reform Act sets a minimum number of staff before an employer must join. Ask your adviser before you switch this off."),
    '<div class="pair">',
    `<label class="field">School pays (%) <input name="pension_employer_rate" inputmode="decimal" autocomplete="off" value="${rate(s.pension_employer_rate)}"><span class="hint">10 at least</span></label>`,
    `<label class="field">Staff pay (%) <input name="pension_employee_rate" inputmode="decimal" autocomplete="off" value="${rate(s.pension_employee_rate)}"><span class="hint">8 at least</span></label></div>`,
    '<p class="quiet">Both are on basic, housing and transport added together.</p>',
    tick("nhf_applies", "NHF applies", s.nhf_applies, "2.5% of basic, for each member of staff who has joined the National Housing Fund."),
    tick("itf_applies", "ITF applies", s.itf_applies, "1% of the payroll, paid by the school when it has 5 or more staff. It is on the summary and taken from nobody."),
    '<button type="submit">Save these</button></fieldset></form>',
    `<form data-form="notice"><fieldset><legend>Staff privacy notice</legend>${s.notice_is_starter ? `<p>${pill("warn", "Have this checked")} These are starter words. Ask whoever advises your school on data protection to check them.</p>` : ""}`,
    `<label class="field">Shown to each member of staff with their first payslip <textarea name="privacy_notice" rows="10" maxlength="6000" required>${esc(s.privacy_notice)}</textarea></label>`,
    '<button type="submit">Save the notice</button></fieldset></form>',
    '<p><button type="button" data-switch="payroll_on" data-on="">Switch payroll off</button></p><p class="quiet">Nothing is deleted. Staff stop seeing their payslips until it is on again.</p>',
    "</details>",
  ].join("");
}

export function overview(o, told = {}) {
  if (!o.on) return switchOn(o);
  const { runs = [], trail = [] } = o;
  return [
    '<section class="state" data-state="payroll"><header class="page-head"><h1>Payroll</h1>',
    `<a class="btn" href="/payroll/staff/">Staff records (${esc(o.staff)})</a></header>`,
    note(told),
    o.may_prepare ? start(o) : "",
    runs.length
      ? `<section class="card"><h2>Months</h2><ul class="list-rows">${runs.map(runRow).join("")}</ul></section>`
      : o.staff ? '<p class="blank">No month has been run yet.</p>' : "",
    settings(o),
    trail.length
      ? `<details class="card" data-trail><summary><b>Who opened or changed payroll</b></summary><ul class="changes">${trail.map((t) => `<li>${said(t.summary)}<p class="quiet">${esc(t.who)}, ${said(t.at)}</p></li>`).join("")}</ul></details>`
      : "",
    "</section>",
  ].join("");
}

export const htmlFor = (state, about = {}) =>
  state.step === "payroll" ? overview(state.overview, state) : refusal(state.step, about);

export async function mount(root, { fetchImpl = fetch, go = () => {} } = {}) {
  let state = { step: REFUSAL.WRONG_HOST };
  const draw = () => {
    const open = root.querySelector("[data-settings]")?.open;
    root.innerHTML = htmlFor(state, { portal: root.dataset.portal || "" });
    if (open && root.querySelector("[data-settings]")) root.querySelector("[data-settings]").open = true;
  };
  const show = async (more = {}) => {
    const answer = await read(`${BASE}overview/`, fetchImpl);
    state = answer.ok ? { step: "payroll", overview: answer.body, ...more } : { step: answer.refusal || REFUSAL.BROKEN };
    draw();
  };
  const act = async (path, payload, done) => {
    const answer = await write(`${BASE}${path}`, payload, fetchImpl);
    if (answer.ok) return typeof done === "function" ? done(answer.body) : show({ note: done });
    state = answer.refusal ? { step: answer.refusal } : { ...state, problem: answer.sentence, note: "" };
    draw();
    return root.querySelector('[role="alert"]')?.scrollIntoView({ block: "center" });
  };
  const flip = (name, on, done) => act("switch/", { name, on }, done);
  if (root.dataset.onSchool !== "yes") {
    draw();
    return state;
  }
  await show();
  root.addEventListener("submit", (event) => {
    event.preventDefault();
    const typed = new FormData(event.target);
    const what = event.target.dataset.form;
    if (what === "start") return act("runs/", { month: typed.get("month") }, (run) => go(`/payroll/run/?id=${run.run_id}`));
    if (what === "notice") return act("settings/", { privacy_notice: typed.get("privacy_notice") }, "The privacy notice is saved.");
    if (what === "rates") {
      const on = (name) => typed.get(name) !== null;
      return act("settings/", {
        pension_applies: on("pension_applies"), nhf_applies: on("nhf_applies"), itf_applies: on("itf_applies"),
        pension_employer_rate: typed.get("pension_employer_rate"), pension_employee_rate: typed.get("pension_employee_rate"),
      }, "Saved. The next draft uses these.");
    }
    return null;
  });
  root.addEventListener("change", ({ target }) =>
    target.form?.dataset.form === "who"
      ? flip(target.name, target.checked, target.name === "payroll_bursar_prepares"
        ? `The bursar can ${target.checked ? "now" : "no longer"} prepare payroll.`
        : `The principal can ${target.checked ? "now" : "no longer"} view payroll.`)
      : null);
  root.addEventListener("click", (event) => {
    const button = event.target.closest("[data-switch]");
    if (!button) return null;
    button.disabled = true;
    const on = button.dataset.on === "yes";
    return flip(button.dataset.switch, on, on ? "Payroll is on. Add your staff, then start a month." : "");
  });
  return state;
}

if (typeof document !== "undefined") {
  const root = document.getElementById("payroll");
  if (root) {
    import("../web/picker.js").then((picker) => picker.enhanceSelects(root), () => {});
    mount(root, { go: (url) => window.location.assign(url) });
  }
}
