/** The money overview: received, spent, still owed, and the five classes owing most.
 *  No child is named on it (docs/money-reports.md). */

import { emptyState, esc } from "../web/html.js";
import { REFUSAL, overviewUrl, read } from "./api.js";
import { count, days, money, refusal } from "./states.js";

const card = (key, href, label, kobo, sub) =>
  `<a class="card money-card" href="${href}" data-figure="${key}"><span class="eyebrow">${label}</span>` +
  `<span class="figure">${esc(money(kobo))}</span><span class="quiet">${sub}</span></a>`;

const row = (href, title, sub, kobo) =>
  `<li><a class="list-row money-row" href="${esc(href)}"><span class="list-row-text"><span class="list-row-title">${esc(title)}</span>` +
  `<span class="list-row-sub">${sub}</span></span><span class="list-row-end"><b>${esc(money(kobo))}</b></span></a></li>`;

const students = (n) => `${count(n, "student")} ${Number(n) === 1 ? "owes" : "owe"}`;

export function overview(o = {}) {
  const record = o.may_record ? '<a class="btn btn-primary" href="/money/expenses/?record=1">Record an expense</a>' : "";
  if (!o.term_id) {
    return `<section class="state" data-state="overview"><header class="page-head"><h1>Money</h1></header>${emptyState({
      key: "money", icon: "i-money", title: "No term yet",
      text: "The money reports are for a term. Set one up first.", action: { href: "/setup/", label: "Go to setup" },
    })}</section>`;
  }
  const { classes = [] } = o;
  const others = [
    o.left ? row("/money/debtors/?section=left", "Left the school", students(o.left), o.left_kobo) : "",
    o.unplaced ? row("/money/debtors/?section=none", "Not in a class this term", students(o.unplaced), o.unplaced_kobo) : "",
  ].join("");
  return [
    '<section class="state" data-state="overview">',
    `<header class="page-head"><div><h1>Money</h1><p>${esc(o.term)}, ${days(o.days)}</p></div>${record}</header>`,
    o.waiting
      ? `<a class="card card-action money-card" href="/money/expenses/?waiting=1" data-figure="waiting"><span class="eyebrow">Waiting for approval</span>` +
        `<span class="figure">${esc(money(o.waiting_kobo))}</span><span class="quiet">${count(o.waiting, "expense")}, not counted yet</span></a>`
      : "",
    '<div class="money-cards">',
    card("received", "/money/income/", "Received this term", o.received_kobo, "School fees paid"),
    card("spent", "/money/expenses/", "Spent this term", o.spent_kobo, "Approved expenses"),
    card("owed", "/money/debtors/", "Still owed", o.owed_kobo, students(o.owing)),
    "</div>",
    '<section class="card"><div class="card-head"><h2>Classes owing most</h2><a href="/money/debtors/">All debtors</a></div>',
    classes.length
      ? `<ul class="list-rows" data-classes>${classes.map((c) => row(`/money/debtors/?section=${encodeURIComponent(c.key)}`, c.name, students(c.students), c.owed_kobo)).join("")}</ul>`
      : '<p class="blank">No class owes anything.</p>',
    others ? `<h3>Also owing</h3><ul class="list-rows">${others}</ul>` : "",
    "</section></section>",
  ].join("");
}

export const htmlFor = (state, about = {}) =>
  state.step === "overview" ? overview(state.overview) : refusal(state.step, about);

export async function mount(root, { fetchImpl = fetch } = {}) {
  let state = { step: REFUSAL.WRONG_HOST };
  if (root.dataset.onSchool === "yes") {
    const answer = await read(overviewUrl(), fetchImpl);
    state = answer.ok ? { step: "overview", overview: answer.body } : { step: answer.refusal || REFUSAL.BROKEN };
  }
  root.innerHTML = htmlFor(state, { portal: root.dataset.portal || "" });
  return state;
}

if (typeof document !== "undefined") {
  const root = document.getElementById("money");
  if (root) mount(root);
}
