/** One payslip, the same for the person it is about and for the office (docs/payroll.md). */

import { money } from "../money/states.js";
import { esc, month, said } from "./states.js";

/** `{}` in a label is the amount the row is about. */
export const labelOf = (row) => esc(row.label).replace("{}", row.of === undefined ? "" : esc(money(row.of)));

export const rows = (list) =>
  list.map((r) => `<tr${r.strong ? ' class="total"' : ""}><td>${labelOf(r)}${r.why ? `<small>${esc(r.why)}</small>` : ""}</td><td class="num">${esc(money(r.kobo))}</td></tr>`).join("");

const table = (title, list, total) =>
  `<section class="card"><h2>${title}</h2><table class="lines"><tbody>${rows(list)}${total ? rows([{ ...total, strong: true }]) : ""}</tbody></table></section>`;

export const TAX_NOTE = "Worked out with the Nigeria Tax Act 2025 bands. Check with your tax adviser.";

export function slip(s, { office = false } = {}) {
  return [
    `<header class="page-head"><div><p class="eyebrow">Payslip</p><h1>${month(s.month)}</h1>`,
    `<p>${esc(s.full_name)}, ${esc(s.job)}, ${esc(s.staff_number)}</p></div></header>`,
    `<section class="card net"><span class="eyebrow">Net pay</span><b class="figure">${esc(money(s.net_kobo))}</b>`,
    `<span class="quiet">${s.account ? `To ${said(s.account)}` : "No bank account on record"}</span>`,
    `<button type="button" class="btn-primary" data-pdf="${esc(s.line_id)}"${office ? " data-office" : ""}>Download PDF</button></section>`,
    table("Earnings", s.earnings, { label: "Gross pay", kobo: s.gross_kobo }),
    table("Deductions", s.deductions, { label: "Total deductions", kobo: s.deducted_kobo }),
    s.untaxed.length ? table("One-time amounts, not taxed", s.untaxed) : "",
    `<details class="card"><summary><b>How PAYE was worked out</b></summary><table class="lines"><tbody>${rows(s.tax)}</tbody></table>`,
    s.exempt ? `<p>No PAYE: pay at or below the minimum wage of ${esc(money(s.minimum_wage_kobo))} a month is exempt.</p>` : "",
    `<p class="quiet">${TAX_NOTE}</p></details>`,
    s.employer_pension_kobo
      ? `<p>The school also pays <b>${esc(money(s.employer_pension_kobo))}</b> (${esc(s.employer_rate)}) into your pension. It is not taken from your pay.</p>`
      : "",
  ].join("");
}
