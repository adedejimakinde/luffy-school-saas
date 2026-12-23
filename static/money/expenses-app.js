/** Expenses: record one with its receipt, see them, reverse and approve (docs/money-reports.md). */

import { todayIn } from "../web/dates.js";
import { esc } from "../web/html.js";
import {
  REFUSAL, approveUrl, categoryUrl, expensesUrl, fileUrl, read, receiptUrl, reverseUrl, sendExpense, settingsUrl, write,
} from "./api.js";
import { options, periodAsked, periodChooser } from "./chooser.js";
import { back, count, day, days, files, money, note, refusal, saveFile } from "./states.js";

const MONTHS = "January February March April May June July August September October November December".split(" ");
/** A photo is drawn this wide before it is sent, so it goes up in seconds on a slow line. */
const PHOTO_SIDE = 1800;

export const newKey = () =>
  globalThis.crypto && crypto.randomUUID
    ? crypto.randomUUID()
    : "xxxxxxxx-xxxx-4xxx-8xxx-xxxxxxxxxxxx".replace(/x/g, () => Math.floor(Math.random() * 16).toString(16));

/** This month, then the eleven before it. */
export function monthChoices(today) {
  const [year, month] = today.split("-").map(Number);
  return Array.from({ length: 12 }, (_, back_) => {
    const at = year * 12 + (month - 1) - back_;
    const [y, m] = [Math.floor(at / 12), at % 12];
    return [`${y}-${String(m + 1).padStart(2, "0")}`, `${MONTHS[m]} ${y}`];
  });
}

export function form({ categories = [], methods = [], today, key, expenses_need_approval: approval = false }) {
  const salaries = categories.filter((c) => c.is_salaries).map((c) => c.category_id);
  return [
    `<form class="card expense-form" data-form="expense" data-salaries="${esc(salaries.join(" "))}">`,
    "<h2>Record an expense</h2>",
    `<input type="hidden" name="form_key" value="${esc(key)}">`,
    '<label class="field">Amount (₦) <input name="amount" inputmode="decimal" autocomplete="off" placeholder="15,000" required></label>',
    `<label class="field">Category <select name="category_id" required>${options([["", "Choose one"], ...categories.map((c) => [c.category_id, c.name])], "")}</select></label>`,
    `<div data-salary hidden><label class="field">Month paid <select name="salary_month">${options(monthChoices(today), today.slice(0, 7))}</select></label>`,
    '<p class="quiet">Enter one total for everybody for the month, with no staff names.</p></div>',
    '<label class="field">What was it for? <input name="description" maxlength="255" required></label>',
    '<label class="field">Paid to <input name="paid_to" maxlength="255" required></label>',
    `<fieldset class="how"><legend>How was it paid?</legend>${methods.map((m, i) => `<label class="tick"><input type="radio" name="method" value="${esc(m.value)}"${i ? "" : " checked"}> ${esc(m.label)}</label>`).join("")}</fieldset>`,
    `<label class="field">Date <input type="date" name="spent_on" data-dates="recent" value="${esc(today)}" max="${esc(today)}" required></label>`,
    '<label class="field">Receipt, if you have one <span class="hint">A photo or a PDF</span><input type="file" name="receipt" accept="image/*,application/pdf"></label>',
    approval ? '<p class="quiet">This will wait for the proprietor to approve it before it counts.</p>' : "",
    '<p class="problem" role="alert" data-problem hidden></p>',
    '<div class="actions"><button type="submit" class="btn-primary">Save expense</button><button type="button" data-action="close">Cancel</button></div>',
    "</form>",
  ].join("");
}

const PILLS = {
  waiting: ["pill-warn", "Waiting for approval"],
  reversed: ["pill-stop", "Reversed"],
  reversal: ["pill-stop", "Reversal"],
};

function receipt(e) {
  if (!e.receipt) return "";
  if (e.receipt.state === "ready") {
    return `<a href="${receiptUrl(e.expense_id)}" target="_blank" rel="noopener">${e.receipt.is_pdf ? "Receipt (PDF)" : "Receipt photo"}</a>`;
  }
  return `<span class="quiet">${e.receipt.state === "pending" ? "Receipt being prepared" : `Receipt could not be kept. ${esc(e.receipt.problem)}`}</span>`;
}

function expenseRow(e, reversing) {
  const pill = PILLS[e.status];
  const month = e.salary_month ? `${MONTHS[Number(e.salary_month.slice(5, 7)) - 1]} ${e.salary_month.slice(0, 4)}` : "";
  const why = [
    e.status === "reversal" ? `Reverses number ${esc(e.reverses)}: ${esc(e.reason)}` : "",
    e.status === "reversed" ? `Reversed by ${esc(e.reversed_by)}: ${esc(e.reversed_reason)}` : "",
    e.approved_by ? `Approved by ${esc(e.approved_by)}` : "",
  ].filter(Boolean);
  const buttons = [
    e.may_approve ? `<button type="button" class="btn-primary" data-action="approve" data-id="${esc(e.expense_id)}">Approve</button>` : "",
    e.may_reverse && reversing !== e.expense_id ? `<button type="button" data-action="reverse" data-id="${esc(e.expense_id)}">Reverse</button>` : "",
  ].join("");
  return [
    `<li class="card expense" data-expense="${esc(e.expense_id)}" data-status="${esc(e.status)}">`,
    `<div class="card-head"><h3>${esc(e.description)}</h3><b class="figure">${esc(money(e.amount_kobo))}</b></div>`,
    pill ? `<p><span class="pill ${pill[0]}">${pill[1]}</span></p>` : "",
    `<p>${esc(e.category)}${month ? `, ${esc(month)}` : ""}. Paid to ${esc(e.paid_to)}, ${esc(e.method)}. ${day(e.spent_on)}.</p>`,
    `<p class="quiet">Number ${esc(e.expense_id)}. Recorded by ${esc(e.recorded_by)}.${why.length ? ` ${why.join(". ")}.` : ""}</p>`,
    e.receipt ? `<p>${receipt(e)}</p>` : "",
    reversing === e.expense_id
      ? `<form data-form="reverse" data-id="${esc(e.expense_id)}"><label class="field">Why is it being reversed? <input name="reason" maxlength="255" required></label>` +
        '<p class="quiet">Both lines stay on record, with your name. Then record it again correctly.</p>' +
        '<div class="actions"><button type="submit" class="btn-primary">Reverse this expense</button><button type="button" data-action="keep">Keep it</button></div></form>'
      : "",
    buttons ? `<div class="actions">${buttons}</div>` : "",
    "</li>",
  ].join("");
}

function choices({ categories = [], may_record: record, may_approve: approve, expenses_need_approval: approval }) {
  if (!record) return "";
  return [
    '<details class="card choices"><summary><b>Categories and approval</b></summary>',
    approve
      ? `<form data-form="approval"><label class="tick"><input type="checkbox" name="needed"${approval ? " checked" : ""}> Expenses need the proprietor's approval</label>` +
        '<p class="quiet">An expense then waits until an administrator who did not record it approves it. Leave this off if your school has one administrator.</p></form>'
      : `<p>Expenses ${approval ? "need" : "do not need"} the proprietor's approval. An administrator can change that.</p>`,
    ...categories.map((c) =>
      `<form class="chooser" data-form="category" data-id="${esc(c.category_id)}"><label class="field">Category <input name="name" value="${esc(c.name)}" maxlength="60" required></label><button type="submit">Rename</button></form>`),
    '<form class="chooser" data-form="category"><label class="field">New category <input name="name" maxlength="60" required></label><button type="submit">Add</button></form>',
    "</details>",
  ].join("");
}

export function expenses({ list = {}, asked = {}, waiting = false, dates = false, recording = false, reversing = null, key = "", today = "", note: said = "", problem = "" } = {}) {
  const { terms = [], term_id: termId, rows = [], spent_kobo: spent = 0, days: when = "", may_record: record = false } = list;
  return [
    `<section class="state" data-state="expenses">${back()}<header class="page-head"><h1>${waiting ? "Expenses waiting for approval" : "Expenses"}</h1>`,
    record && !recording ? '<button type="button" class="btn-primary" data-action="record">Record an expense</button>' : "",
    "</header>",
    recording ? form({ ...list, today, key }) : "",
    note({ note: said, problem }),
    waiting
      ? '<p><a href="/money/expenses/">All expenses</a></p>'
      : periodChooser({ terms, termId, asked, dates }) +
        `<p class="standing" data-total><b class="figure">${esc(money(spent))}</b> spent${when ? `, ${days(when)}` : ""}</p>`,
    rows.length
      ? `<ul class="expenses">${rows.map((e) => expenseRow(e, reversing)).join("")}</ul>`
      : `<p class="blank">${waiting ? "Nothing is waiting." : "No expense is recorded here yet."}</p>`,
    waiting || !rows.length ? "" : `<p class="quiet">${count(rows.length, "line")}.</p>${files([[fileUrl("expenses"), "Download CSV"]])}`,
    choices(list),
    "</section>",
  ].join("");
}

export const htmlFor = (state, about = {}) => (state.step === "expenses" ? expenses(state) : refusal(state.step, about));

/** A photo made smaller on the phone; the file itself when that is not possible or no smaller. */
export async function lighter(file) {
  if (!file || !/^image\//.test(file.type) || typeof createImageBitmap === "undefined") return file;
  try {
    const picture = await createImageBitmap(file, { imageOrientation: "from-image" });
    const scale = Math.min(1, PHOTO_SIDE / Math.max(picture.width, picture.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(picture.width * scale);
    canvas.height = Math.round(picture.height * scale);
    canvas.getContext("2d").drawImage(picture, 0, 0, canvas.width, canvas.height);
    const made = await new Promise((done) => canvas.toBlob(done, "image/jpeg", 0.85));
    return made && made.size < file.size ? new File([made], "receipt.jpg", { type: "image/jpeg" }) : file;
  } catch {
    return file;
  }
}

export async function mount(root, { fetchImpl = fetch, search = "", today = todayIn("Africa/Lagos") } = {}) {
  const params = new URLSearchParams(search);
  const waiting = params.get("waiting") === "1";
  let state = { step: REFUSAL.WRONG_HOST };
  const draw = () => {
    root.innerHTML = htmlFor(state, { portal: root.dataset.portal || "" });
  };
  const show = async (asked, more = {}) => {
    const answer = await read(expensesUrl(waiting ? { waiting: true } : asked), fetchImpl);
    if (answer.ok) state = { step: "expenses", list: answer.body, asked, waiting, today, ...more };
    else if (answer.sentence && state.list) state = { ...state, asked, problem: answer.sentence, note: "" };
    else state = { step: answer.refusal || REFUSAL.BROKEN };
    draw();
  };
  /** Do one thing, then read the list again; a sentence shows in place. */
  const act = async (url, payload, said) => {
    const answer = await write(url, payload, fetchImpl);
    if (answer.ok) return show(state.asked, { note: said });
    state = answer.refusal ? { step: answer.refusal } : { ...state, problem: answer.sentence, note: "" };
    return draw();
  };
  if (root.dataset.onSchool !== "yes") {
    draw();
    return state;
  }
  const recording = () => ({ recording: true, key: newKey() });
  await show({}, params.get("record") === "1" ? recording() : {});

  const save = async (sheet) => {
    const [button, said] = [sheet.querySelector('[type="submit"]'), sheet.querySelector("[data-problem]")];
    button.disabled = true;
    said.hidden = true;
    const data = new FormData(sheet);
    const file = data.get("receipt");
    data.delete("receipt");
    if (file && file.size) data.append("receipt", await lighter(file));
    const answer = await sendExpense(data, fetchImpl);
    if (answer.ok) {
      const kept = answer.body.status === "waiting" ? " It counts once it is approved." : "";
      return show(state.asked, { note: `Recorded ${money(answer.body.amount_kobo)} for ${answer.body.description}.${kept}` });
    }
    if (answer.refusal) {
      state = { step: answer.refusal };
      return draw();
    }
    // The form is left as it was typed, receipt and key included, so pressing Save again is safe.
    button.disabled = false;
    said.textContent = answer.sentence;
    said.hidden = false;
    return said.scrollIntoView({ block: "center" });
  };

  root.addEventListener("submit", async (event) => {
    const chosen = periodAsked(event);
    if (chosen) return show(chosen.asked);
    event.preventDefault();
    const sheet = event.target;
    const { form: what, id } = sheet.dataset;
    if (what === "expense") return save(sheet);
    const typed = new FormData(sheet);
    if (what === "reverse") return act(reverseUrl(id), { reason: typed.get("reason") }, "The expense is reversed. Both lines stay on record.");
    if (what === "category") return act(categoryUrl(id), { name: typed.get("name") }, id ? "The category is renamed." : "The category is added.");
    return null;
  });
  root.addEventListener("change", async (event) => {
    const chosen = periodAsked(event);
    if (chosen && chosen.dates) {
      state = { ...state, dates: true, recording: false };
      return draw();
    }
    if (chosen) return show(chosen.asked);
    const { target } = event;
    if (target.name === "category_id") {
      target.form.querySelector("[data-salary]").hidden = !target.form.dataset.salaries.split(" ").includes(target.value);
    } else if (target.name === "needed") {
      return act(settingsUrl(), { expenses_need_approval: target.checked },
        target.checked ? "New expenses now wait for approval." : "New expenses no longer need approval. Any already waiting still do.");
    }
    return null;
  });
  root.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-action], [data-file]");
    if (!button) return null;
    const { action, id, file } = button.dataset;
    if (file) {
      const asked = state.asked.start ? state.asked : { term_id: state.list.term_id };
      const result = await saveFile(button, asked, { fetchImpl });
      state = result.step ? result : { ...state, note: "", problem: "", ...result };
    } else if (action === "record") state = { ...state, ...recording(), reversing: null, note: "", problem: "" };
    else if (action === "close") state = { ...state, recording: false };
    else if (action === "reverse") state = { ...state, reversing: Number(id), note: "", problem: "" };
    else if (action === "keep") state = { ...state, reversing: null };
    else if (action === "approve") {
      button.disabled = true;
      return act(approveUrl(id), {}, "The expense is approved and now counts.");
    }
    return draw();
  });
  return state;
}

if (typeof document !== "undefined") {
  const root = document.getElementById("money");
  if (root) {
    import("../web/dates.js").then((dates) => dates.enhanceDates(root), () => {});
    import("../web/picker.js").then((picker) => picker.enhanceSelects(root), () => {});
    mount(root, { search: window.location.search });
  }
}
