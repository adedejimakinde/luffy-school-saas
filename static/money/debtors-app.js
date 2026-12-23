/** The debtor list: a class to a section, highest first (docs/money-reports.md). */

import { emptyState, esc } from "../web/html.js";
import { REFUSAL, debtorFileUrl, debtorsUrl, read } from "./api.js";
import { options, termOptions } from "./chooser.js";
import { back, count, day, files, money, note, refusal, saveFile } from "./states.js";

const SUMS = [
  ["brought_forward_kobo", "Brought forward"],
  ["billed_kobo", "Billed this term"],
  ["discounts_kobo", "Discounts"],
  ["paid_kobo", "Paid this term"],
  ["owed_kobo", "Total owed"],
];

/** On a phone these lines are left out when they are nothing, so a debtor is a short card. */
const QUIET = new Set(["brought_forward_kobo", "discounts_kobo"]);

const phone = (value) => (value ? `<a href="tel:${esc(String(value).replace(/[^\d+]/g, ""))}">${esc(value)}</a>` : "");

function debtorRow(d) {
  const under = [d.reference, d.class_name].filter(Boolean).map(esc).join(", ");
  return (
    `<tr data-student="${esc(d.student_membership_id)}"><td class="stack-head"><span>${esc(d.student)}${under ? `<small class="under">${under}</small>` : ""}</span></td>` +
    `<td data-label="Guardian"><span>${esc(d.guardian) || "Not recorded"}${d.phone ? `<br>${phone(d.phone)}` : ""}</span></td>` +
    SUMS.map(([name, label]) => `<td class="num${QUIET.has(name) && !d[name] ? " stack-hide" : ""}" data-label="${label}">${name === "owed_kobo" ? `<b>${esc(money(d[name]))}</b>` : esc(money(d[name]))}</td>`).join("") +
    `<td data-label="Last payment">${day(d.last_payment_on) || "None"}</td></tr>`
  );
}

/** The class name is on each row only where the section is not a class: who left, from where. */
function section(s) {
  const rows = s.rows.map((d) => (s.key === "left" ? d : { ...d, class_name: "" }));
  return [
    `<section class="debtors" data-section="${esc(s.key)}">`,
    `<div class="card-head"><h2>${esc(s.title)}</h2><p><b>${esc(money(s.totals.owed_kobo))}</b> <span class="quiet">${count(s.rows.length, "student")}</span></p></div>`,
    '<div class="table-scroll"><table class="stack"><thead><tr><th>Student</th><th>Guardian</th>',
    SUMS.map(([, label]) => `<th class="num">${label}</th>`).join(""),
    `<th>Last payment</th></tr></thead><tbody>${rows.map(debtorRow).join("")}</tbody></table></div></section>`,
  ].join("");
}

const working = (lines) =>
  lines.length
    ? '<details class="card working"><summary><b>How the total is made</b></summary><p class="quiet">For every student with a fee record: those who owe and those who do not.</p>' +
      `<table><tbody>${lines.map((l, i) => `<tr${i === lines.length - 1 ? ' class="total"' : ""}><td>${esc(l.label)}</td><td class="num">${esc(money(l.kobo))}</td></tr>`).join("")}</tbody></table></details>`
    : "";

export function debtorList({ list = {}, asked = {}, note: said = "", problem = "" } = {}) {
  const { terms = [], term_id: termId, classes = [], sections = [], totals = null, working: lines = [], narrowed = false } = list;
  if (termId == null) {
    return `<section class="state" data-state="debtors">${back()}<h1>Debtor list</h1>${emptyState({
      key: "money", icon: "i-money", title: "No term yet", text: "The debtor list is for a term. Set one up first.",
      action: { href: "/setup/", label: "Go to setup" },
    })}</section>`;
  }
  const places = [["", "The whole school"], ...classes.map((c) => [c.key, c.name]), ["left", "Left the school"], ["none", "Not in a class this term"]];
  const owing = sections.reduce((n, s) => n + s.rows.length, 0);
  return [
    `<section class="state" data-state="debtors">${back()}<h1>Debtor list</h1>`,
    '<form class="chooser" data-form="filters">',
    `<label class="field">Term <select name="term_id">${termOptions(terms, termId)}</select></label>`,
    `<label class="field">Class <select name="section">${options(places, asked.section || "")}</select></label>`,
    `<label class="field">Owing at least (₦) <input name="least" inputmode="decimal" value="${esc(asked.least)}" autocomplete="off"></label>`,
    `<label class="tick"><input type="checkbox" name="earlier_only"${asked.earlier_only ? " checked" : ""}> Owes from earlier terms only</label>`,
    '<button type="submit">Show</button></form>',
    note({ note: said, problem }),
    sections.length
      ? `<p class="standing" data-total><b class="figure">${esc(money(totals.owed_kobo))}</b> owed by ${count(owing, "student")}${narrowed ? " shown" : " in the whole school"}</p>` +
        files([[debtorFileUrl("pdf"), "Print (PDF)"], [debtorFileUrl("csv"), "Download CSV"]]) +
        sections.map(section).join("")
      : `<p class="blank">Nobody owes${narrowed ? " under these filters" : " anything this term"}.</p>`,
    working(lines),
    "</section>",
  ].join("");
}

export const htmlFor = (state, about = {}) =>
  state.step === "debtors" ? debtorList(state) : refusal(state.step, about);

export function askedFrom(search = "") {
  const params = new URLSearchParams(search);
  const term = params.get("term_id");
  return {
    term_id: term ? Number(term) : null,
    section: params.get("section") || "",
    least: params.get("least") || "",
    earlier_only: params.get("earlier_only") === "true",
  };
}

export async function mount(root, { fetchImpl = fetch, search = "" } = {}) {
  let state = { step: REFUSAL.WRONG_HOST };
  const draw = () => {
    root.innerHTML = htmlFor(state, { portal: root.dataset.portal || "" });
  };
  const show = async (asked) => {
    const answer = await read(debtorsUrl(asked), fetchImpl);
    if (answer.ok) state = { step: "debtors", list: answer.body, asked };
    else if (answer.sentence && state.list) state = { ...state, asked, problem: answer.sentence, note: "" };
    else state = { step: answer.refusal || REFUSAL.BROKEN };
    draw();
  };
  if (root.dataset.onSchool !== "yes") {
    draw();
    return state;
  }
  await show(askedFrom(search));
  const typed = (form) => {
    const data = new FormData(form);
    return {
      term_id: Number(data.get("term_id")), section: data.get("section") || "",
      least: String(data.get("least") || "").trim(), earlier_only: data.get("earlier_only") !== null,
    };
  };
  root.addEventListener("submit", async (event) => {
    event.preventDefault();
    await show(typed(event.target));
  });
  root.addEventListener("change", async (event) => {
    if (event.target.form && event.target.name !== "least") await show(typed(event.target.form));
  });
  root.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-file]");
    if (!button) return;
    const { term_id: termId } = state.list;
    const result = await saveFile(button, { ...state.asked, term_id: termId }, { fetchImpl });
    state = result.step ? result : { ...state, note: "", problem: "", ...result };
    draw();
  });
  return state;
}

if (typeof document !== "undefined") {
  const root = document.getElementById("money");
  if (root) {
    import("../web/picker.js").then((picker) => picker.enhanceSelects(root), () => {});
    mount(root, { search: window.location.search });
  }
}
