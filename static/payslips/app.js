/** `/payslips/`: a member of staff's own payslips, on a phone first (docs/payroll.md). */

import { REFUSAL, read, write } from "../money/api.js";
import { money, note, saveFile } from "../money/states.js";
import { BASE, changeList, esc, month, refusal } from "../payroll/states.js";
import { slip } from "../payroll/slip.js";

const MINE = `${BASE}mine/`;

export function list({ mine, note: said, problem }) {
  const { rows = [], changes = [], notice = "", show_notice: unread } = mine;
  return [
    '<section class="state" data-state="payslips"><header class="page-head"><h1>Your payslips</h1></header>',
    note({ note: said, problem }),
    unread
      ? `<section class="card notice" data-notice><h2>How the school uses your pay record</h2><p>${esc(notice)}</p>` +
        '<button type="button" class="btn-primary" data-action="read">I have read this</button></section>'
      : "",
    rows.length
      ? `<ul class="card list-rows">${rows.map((r) =>
        `<li><a class="list-row" href="#${esc(r.line_id)}"><span class="list-row-text"><span class="list-row-title">${month(r.month)}</span></span>` +
        `<b class="list-row-end">${esc(money(r.net_kobo))}</b></a></li>`).join("")}</ul>`
      : '<p class="blank">You have no payslip here yet. Each one appears when the school approves the month\'s payroll.</p>',
    changes.length
      ? '<details class="card" open><summary><b>Changes to your pay and bank details</b></summary>' +
        "<p>If you did not expect one of these, tell the school office before the next salary is paid.</p>" +
        `${changeList(changes, { named: false })}</details>`
      : "",
    rows.length && !unread && notice ? `<details class="card notice"><summary><b>How the school uses your pay record</b></summary><p>${esc(notice)}</p></details>` : "",
    "</section>",
  ].join("");
}

export function htmlFor(state, about = {}) {
  if (state.step === "list") return list(state);
  if (state.step === "slip") {
    return `<section class="state" data-state="payslip"><p class="back"><a class="btn" href="#">All your payslips</a></p>${note(state)}${slip(state.slip)}</section>`;
  }
  return refusal(state.step, { ...about, mine: true });
}

export async function mount(root, { fetchImpl = fetch, where = () => "", onMove = () => {} } = {}) {
  let state = { step: REFUSAL.WRONG_HOST };
  let mine = null;
  const draw = () => {
    root.innerHTML = htmlFor(state, { portal: root.dataset.portal || "" });
  };
  const show = async () => {
    const id = where();
    const answer = await read(id ? `${MINE}${encodeURIComponent(id)}/` : MINE, fetchImpl);
    if (!answer.ok) state = { step: answer.refusal || REFUSAL.BROKEN };
    else if (id) state = { step: "slip", slip: answer.body };
    else state = { step: "list", mine: (mine = answer.body) };
    draw();
  };
  if (root.dataset.onSchool !== "yes") {
    draw();
    return state;
  }
  await show();
  onMove(show);
  root.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-action], [data-pdf]");
    if (!button) return null;
    if (button.dataset.pdf) {
      button.dataset.file = `${MINE}${button.dataset.pdf}/pdf/`;
      const result = await saveFile(button, {}, { fetchImpl });
      state = result.step ? result : { step: "slip", slip: state.slip, ...result };
      return draw();
    }
    button.disabled = true;
    const answer = await write(`${MINE}notice-read/`, {}, fetchImpl);
    state = answer.ok
      ? { step: "list", mine: (mine = { ...mine, show_notice: false }) }
      : answer.refusal ? { step: answer.refusal } : { step: "list", mine, problem: answer.sentence };
    return draw();
  });
  return state;
}

if (typeof document !== "undefined") {
  const root = document.getElementById("payroll");
  if (root) {
    mount(root, {
      where: () => window.location.hash.slice(1),
      onMove: (show) => window.addEventListener("hashchange", async () => {
        await show();
        window.scrollTo(0, 0);
      }),
    });
  }
}
