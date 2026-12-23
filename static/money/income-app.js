/** Income and expenses for a term or any two dates (docs/money-reports.md). */

import { emptyState, esc } from "../web/html.js";
import { REFUSAL, fileUrl, incomeUrl, read } from "./api.js";
import { periodAsked, periodChooser } from "./chooser.js";
import { back, count, days, files, money, note, refusal, saveFile } from "./states.js";

/** One column of figures fits beside its words on a phone; two are stacked. */
const stacked = (before) => (before ? "stack " : "");

function table(now, before, categories) {
  const cell = (value, label) => `<td class="num" data-label="${esc(label)}">${esc(money(value))}</td>`;
  const row = (title, read_, total = false) =>
    `<tr${total ? ' class="total"' : ""}><td class="stack-head">${title}</td>${cell(read_(now), now.label)}${before ? cell(read_(before), before.label) : ""}</tr>`;
  const head = (title) => `<tr class="part"><td class="stack-head" colspan="${before ? 3 : 2}"><h2>${title}</h2></td></tr>`;
  const lines = [
    head("Money in"),
    row("Fee payments received", (c) => c.payments_kobo),
    now.payments_reversed_kobo || (before && before.payments_reversed_kobo)
      ? row("Less payments reversed", (c) => -c.payments_reversed_kobo) : "",
    now.refunds_kobo || (before && before.refunds_kobo) ? row("Less refunds given", (c) => -c.refunds_kobo) : "",
    row("School fees received", (c) => c.received_kobo, true),
    head("Money out"),
    ...categories.map((k) => {
      const kobo = (c) => (c === now ? k.now_kobo : k.previous_kobo);
      return row(esc(k.name), kobo);
    }),
    row("Total money out", (c) => c.spent_kobo, true),
    row("Money in minus money out", (c) => c.left_kobo, true),
  ];
  return (
    `<table class="${stacked(before)}money-table"><thead><tr><th></th><th class="num">${esc(now.label)}</th>${before ? `<th class="num">${esc(before.label)}</th>` : ""}</tr></thead>` +
    `<tbody>${lines.join("")}</tbody></table>`
  );
}

const billed = (now, before) => {
  const cell = (c, name) => `<td class="num" data-label="${esc(c.label)}">${esc(money(c[name]))}</td>`;
  const row = (title, name) => `<tr><td class="stack-head">${title}</td>${cell(now, name)}${before ? cell(before, name) : ""}</tr>`;
  return `<table class="${stacked(before)}money-table" data-billed><tbody>${row("Total billed", "billed_kobo")}${row("Total still owed", "owed_kobo")}</tbody></table>`;
};

export function income({ report = {}, asked = {}, dates = false, note: said = "", problem = "" } = {}) {
  const { terms = [], term_id: termId, now, previous = null, categories = [], label = "" } = report;
  if (!now) {
    return `<section class="state" data-state="income">${back()}<h1>Income and expenses</h1>${emptyState({
      key: "money", icon: "i-money", title: "No term yet", text: "This report is for a term. Set one up first.",
      action: { href: "/setup/", label: "Go to setup" },
    })}</section>`;
  }
  const uncounted = [
    now.waiting ? `${count(now.waiting, "expense")} waiting for approval, ${esc(money(now.waiting_kobo))}. <a href="/money/expenses/?waiting=1">See them</a>` : "",
    now.unmatched ? `${count(now.unmatched, "bank payment")} not yet matched to a student, ${esc(money(now.unmatched_kobo))}. <a href="/fees/">Match them in Fees</a>` : "",
  ].filter(Boolean);
  return [
    `<section class="state" data-state="income">${back()}<h1>Income and expenses</h1>`,
    periodChooser({ terms, termId, asked, dates }),
    note({ note: said, problem }),
    `<p class="quiet">${days(now.days)}. The holiday after a term counts in that term.</p>`,
    `<p class="standing"><b>${esc(label)}</b></p>`,
    table(now, previous, categories),
    uncounted.length ? `<div class="msg" data-uncounted><span class="label label-warn">Not counted yet</span><p>${uncounted.join("<br>")}</p></div>` : "",
    '<h2>Fees billed and still owed</h2><p class="quiet">Not part of the figures above.</p>',
    billed(now, previous),
    files([[fileUrl("income"), "Download this report (CSV)"], [fileUrl("payments"), "Download payments (CSV)"], [fileUrl("expenses"), "Download expenses (CSV)"]]),
    "</section>",
  ].join("");
}

export const htmlFor = (state, about = {}) => (state.step === "income" ? income(state) : refusal(state.step, about));

export async function mount(root, { fetchImpl = fetch } = {}) {
  let state = { step: REFUSAL.WRONG_HOST };
  const draw = () => {
    root.innerHTML = htmlFor(state, { portal: root.dataset.portal || "" });
  };
  const show = async (asked) => {
    const answer = await read(incomeUrl(asked), fetchImpl);
    if (answer.ok) state = { step: "income", report: answer.body, asked };
    else if (answer.sentence && state.report) state = { ...state, asked, problem: answer.sentence, note: "" };
    else state = { step: answer.refusal || REFUSAL.BROKEN };
    draw();
  };
  if (root.dataset.onSchool !== "yes") {
    draw();
    return state;
  }
  await show({});
  const period = async (event) => {
    const chosen = periodAsked(event);
    if (!chosen) return;
    if (chosen.dates) {
      state = { ...state, dates: true };
      draw();
    } else await show(chosen.asked);
  };
  root.addEventListener("change", period);
  root.addEventListener("submit", period);
  root.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-file]");
    if (!button) return;
    const asked = state.asked.start ? state.asked : { term_id: state.report.term_id };
    const result = await saveFile(button, asked, { fetchImpl });
    state = result.step ? result : { ...state, note: "", problem: "", ...result };
    draw();
  });
  return state;
}

if (typeof document !== "undefined") {
  const root = document.getElementById("money");
  if (root) {
    import("../web/dates.js").then((dates) => dates.enhanceDates(root), () => {});
    import("../web/picker.js").then((picker) => picker.enhanceSelects(root), () => {});
    mount(root);
  }
}
