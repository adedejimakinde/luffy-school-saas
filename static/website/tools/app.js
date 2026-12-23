/* The class position and grade calculator's page (docs/website-tools.md).
   Everything happens in this browser tab: no fetch, no beacon, no storage. The readers and writers
   for Excel, Word and PDF load only when they are asked for. */

import { esc } from "../../web/html.js";
import { SCALES, buildResults, copyText, describeScale, fileName, format, tableOf } from "./calc.js";
import { parseCsv, parsePaste } from "./parse.js";
import { ROLES, findTable, guessMode, guessRoles, guessScale, previewKinds } from "./table.js";

const MAX_BYTES = 10 * 1024 * 1024;
const SAMPLE = [
  ["Name", "CA 1 (20)", "CA 2 (20)", "Exam (60)"],
  ["Damilola Ojo", "19", "18", "57"], ["Ngozi Eze", "17", "16", "56"], ["Chinedu Okafor", "18", "17", "54"], ["Zainab Bello", "20", "15", "54"],
  ["Emeka Nwosu", "15", "14", "40"], ["Funke Balogun", "16", "15", "ABS"], ["Ibrahim Musa", "12", "", "33"], ["Tunde Alabi", "14", "12", "46"],
  ["Kemi Ajayi", "18", "17", "50"], ["Amina Yusuf", "13", "11", "35"], ["Seun Adebayo", "16", "13", "45"], ["Blessing Udo", "10", "9", "21"],
];

const $ = (id) => document.getElementById(`cp-${id}`);
const root = $("tool");
let state;
const fresh = () => ({ sheets: [], sheet: 0, table: null, roles: [], name: "", pdf: false, results: null });

function show(step) {
  for (const id of ["add", "check", "results"]) $(id).hidden = id !== step;
  document.querySelectorAll(".cp-steps li").forEach((li, i) => li.toggleAttribute("aria-current", ["add", "check", "results"][i] === step));
  const heading = $(`${step}-title`);
  heading.focus({ preventScroll: true });
  root.scrollIntoView({ block: "start" });
}

function say(text, kind = "error") {
  const box = $("message");
  box.hidden = !text;
  box.textContent = text || "";
  box.dataset.kind = kind;
}

const busy = (text) => { $("status").textContent = text || ""; };

/* ---- Step 1: getting rows in ---- */

function useRows(rows, { sheet = "", pdf = false } = {}) {
  const table = findTable(rows);
  if (!table.rows.length || table.headers.length < 2) throw new Error("We could not find a table of scores in that. It needs a column of names and at least one column of numbers. You can paste the scores instead.");
  Object.assign(state, { table, roles: guessRoles(table), pdf });
  const scale = guessScale(state.name, sheet, table.headers, table.titles);
  const mode = guessMode(table, state.roles);
  drawCheck(mode, scale);
  show("check");
}

function chooseSheet(index) {
  state.sheet = index;
  const sheet = state.sheets[index];
  const select = $("sheet");
  $("sheet-row").hidden = state.sheets.length < 2;
  select.innerHTML = state.sheets.map((s, i) => `<option value="${i}"${i === index ? " selected" : ""}>${esc(s.name)}</option>`).join("");
  useRows(sheet.rows, { sheet: sheet.name });
}

async function readFile(file) {
  const name = file.name.toLowerCase();
  const kind = name.split(".").pop();
  if (kind === "xls" || kind === "doc" || kind === "odt" || kind === "ods") throw new Error(`This is an old file type (.${kind}). Open it, choose "Save As", pick ${kind === "xls" || kind === "ods" ? "Excel Workbook (.xlsx)" : "Word Document (.docx)"}, and upload the new file.`);
  if (!["xlsx", "csv", "docx", "pdf", "txt", "tsv"].includes(kind)) throw new Error("We can read Excel (.xlsx), CSV, Word (.docx) and PDF files. You can also paste the scores.");
  if (file.size > MAX_BYTES) throw new Error("That file is over 10 MB. Save just the scores sheet on its own and try again.");
  if (!file.size) throw new Error("That file is empty.");
  state.name = file.name;
  busy("Reading the file...");
  if (kind === "xlsx") {
    const { readXlsx } = await import(root.dataset.openFile);
    state.sheets = await readXlsx(await file.arrayBuffer());
    const start = Math.max(0, state.sheets.findIndex((s) => findTable(s.rows).rows.length > 0));
    return chooseSheet(start);
  }
  state.sheets = [];
  $("sheet-row").hidden = true;
  if (kind === "docx") {
    const { readDocx } = await import(root.dataset.openFile);
    const doc = await readDocx(await file.arrayBuffer());
    return useRows(doc.rows || parsePaste(doc.lines.join("\n")));
  }
  if (kind === "pdf") {
    busy("Reading the PDF. This can take a few seconds...");
    const { readPdf } = await import(root.dataset.openPdf);
    return useRows(await readPdf(await file.arrayBuffer(), { lib: root.dataset.pdfjs, worker: root.dataset.pdfjsWorker }), { pdf: true });
  }
  const text = await file.text();
  return useRows(kind === "csv" ? parseCsv(text) : parsePaste(text));
}

async function attempt(work) {
  say("");
  try {
    await work();
  } catch (error) {
    say(error && error.message ? error.message : "Something went wrong reading that. Try pasting the scores instead.");
    console.error(error);
  } finally {
    busy("");
  }
}

/* ---- Step 2: checking the columns ---- */

function drawBody() {
  const kinds = previewKinds(state.table, state.roles);
  $("preview-body").innerHTML = state.table.rows.slice(0, 8).map((row, r) => `<tr>${row.map((cell, c) => {
    const kind = kinds[r][c];
    if (kind === "invalid") return `<td class="cp-bad">${esc(cell)}<span class="sr"> (not a number)</span></td>`;
    if (kind === "missing") return `<td class="cp-gap">${esc(cell) || "blank"}<span class="sr"> (missing, shown as Incomplete)</span></td>`;
    return `<td>${esc(cell)}</td>`;
  }).join("")}</tr>`).join("");
  const bad = state.table.rows.reduce((n, row) => n + row.filter((cell, c) => state.roles[c] === "score" && previewKinds({ rows: [row] }, state.roles)[0][c] === "invalid").length, 0);
  $("legend").textContent = bad ? `${bad} score${bad === 1 ? " is" : "s are"} not a number (marked in red). Fix them in your file, or they count as missing.` : "";
}

function drawCheck(mode, scale) {
  const { headers, rows } = state.table;
  $("preview-head").innerHTML = `<tr>${headers.map((h, c) => `<th scope="col"><select id="cp-role-${c}" data-col="${c}" aria-label="What is the column ${esc(h)}?">${ROLES.map(([id, label]) => `<option value="${id}"${state.roles[c] === id ? " selected" : ""}>${label}</option>`).join("")}</select></th>`).join("")}</tr>`
    + `<tr class="cp-heads">${headers.map((h) => `<th scope="col">${esc(h)}</th>`).join("")}</tr>`;
  drawBody();
  $("rows-note").textContent = `Showing the first ${Math.min(8, rows.length)} of ${rows.length} rows.`;
  $("pdf-note").hidden = !state.pdf;
  document.querySelector(`input[name="cp-mode"][value="${mode}"]`).checked = true;
  document.querySelector(`input[name="cp-scale"][value="${scale}"]`).checked = true;
}

function setRole(column, role) {
  if (role === "name" || role === "admission") state.roles.forEach((r, c) => { if (c !== column && r === role) { state.roles[c] = "ignore"; $(`role-${c}`).value = "ignore"; } });
  state.roles[column] = role;
  drawBody();
}

function options() {
  return {
    mode: document.querySelector('input[name="cp-mode"]:checked').value,
    scale: document.querySelector('input[name="cp-scale"]:checked').value,
    ties: document.querySelector('input[name="cp-ties"]:checked').value,
    className: $("class").value.trim(),
  };
}

/* ---- Step 3: results ---- */

const today = () => new Date().toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });

function drawResults() {
  const { className, ...choice } = options();
  const results = buildResults(state.table, state.roles, choice);
  state.results = results;
  state.className = className;
  const { head, rows, numeric } = tableOf(results);
  const { summary } = results;
  const tile = (label, value) => `<div><dt>${label}</dt><dd>${value}</dd></div>`;
  const avg = summary.classAverage == null ? "-" : format(summary.classAverage, 2);
  $("summary").innerHTML = tile("Students", summary.count) + tile("Top total", summary.top == null ? "-" : format(summary.top, 4)) + tile("Class average", avg)
    + (summary.incomplete ? tile("Incomplete", summary.incomplete) : tile("Shared positions", summary.sharedPositions));
  const unreadable = results.students.reduce((n, s) => n + s.unreadable, 0);
  const notes = [...results.notes, ...(summary.incomplete ? [`${summary.incomplete} student${summary.incomplete === 1 ? " has" : "s have"} a blank, ABS or unreadable score. They are listed last with no position. A missing score is never counted as zero.${unreadable ? ` ${unreadable} score${unreadable === 1 ? " was" : "s were"} text and could not be read.` : ""}`] : [])];
  $("notes").innerHTML = notes.map((n) => `<li>${esc(n)}</li>`).join("");
  $("sheet-title").textContent = className || "Class results";
  $("date").textContent = today();
  $("ties").textContent = `After a tie: ${document.querySelector('input[name="cp-ties"]:checked').parentElement.textContent.trim()}`;
  $("table-head").innerHTML = `<tr>${head.map((h, i) => `<th scope="col"${numeric[i] ? ' class="num"' : ""}>${esc(h)}</th>`).join("")}</tr>`;
  $("table-body").innerHTML = rows.map(({ cells }, r) => `<tr${results.students[r].incomplete ? ' class="cp-incomplete"' : ""}>${cells.map((c, i) => `<${i === 1 ? 'th scope="row"' : "td"}${numeric[i] ? ' class="num"' : ""}>${esc(c)}</${i === 1 ? "th" : "td"}>`).join("")}</tr>`).join("");
  const scaled = results.scale !== "none";
  $("scale").hidden = !scaled;
  if (scaled) $("scale-line").textContent = `${SCALES[results.scale].label}. ${describeScale(results.scale)}.`;
  show("results");
}

function reset() {
  state = fresh();
  $("file").value = "";
  $("paste").value = "";
  $("class").value = "";
  document.querySelector('input[name="cp-ties"][value="skipped"]').checked = true;
  for (const id of ["preview-head", "preview-body", "table-head", "table-body", "summary", "notes"]) $(id).innerHTML = "";
  say("");
  show("add");
}

/* ---- Buttons ---- */

function save(bytes, extension, type) {
  const url = URL.createObjectURL(new Blob([bytes], { type }));
  const link = Object.assign(document.createElement("a"), { href: url, download: fileName(state.className, extension) });
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}

async function copy() {
  const text = copyText(state.results);
  let done = false;
  try { await navigator.clipboard.writeText(text); done = true; } catch { /* fall back below */ }
  if (!done) {
    const box = Object.assign(document.createElement("textarea"), { value: text });
    box.setAttribute("readonly", "");
    box.style.cssText = "position:fixed;top:0;left:0;opacity:0";
    document.body.append(box);
    box.select();
    try { done = document.execCommand("copy"); } catch { done = false; }
    box.remove();
  }
  if (!done) return say("Could not copy here. Select the table and copy it by hand.");
  const button = $("copy");
  button.textContent = "Copied";
  busy("Copied");
  setTimeout(() => { button.textContent = "Copy results"; busy(""); }, 2000);
}

async function downloadPdf() {
  const button = $("pdf");
  button.disabled = true;
  button.textContent = "Making the PDF...";
  try {
    const { buildPdf } = await import(root.dataset.downloadPdf);
    const { head, rows, numeric } = tableOf(state.results);
    save(buildPdf({ title: state.className || "Class results", date: today(), ties: $("ties").textContent, head, rows: rows.map((r) => r.cells), numeric, credit: $("credit").textContent }), "pdf", "application/pdf");
  } finally {
    button.disabled = false;
    button.textContent = "Download PDF";
  }
}

function wire() {
  const drop = $("drop");
  $("file").addEventListener("change", (e) => {
    const file = e.target.files[0];
    // Cleared once read, so choosing the same file again (after fixing it) still counts as a change.
    if (file) attempt(() => readFile(file)).finally(() => { e.target.value = ""; });
  });
  for (const type of ["dragenter", "dragover"]) drop.addEventListener(type, (e) => { e.preventDefault(); drop.classList.add("is-over"); });
  for (const type of ["dragleave", "dragend"]) drop.addEventListener(type, () => drop.classList.remove("is-over"));
  drop.addEventListener("drop", (e) => {
    e.preventDefault();
    drop.classList.remove("is-over");
    const file = e.dataTransfer.files[0];
    if (file) attempt(() => readFile(file));
  });
  $("use-paste").addEventListener("click", () => attempt(() => {
    const rows = parsePaste($("paste").value);
    if (!rows.length) throw new Error("Paste your scores in the box first: names with their scores, from Excel, Google Sheets or WhatsApp.");
    state.name = "";
    state.sheets = [];
    $("sheet-row").hidden = true;
    useRows(rows);
  }));
  $("sample").addEventListener("click", () => attempt(() => {
    state.name = "";
    state.sheets = [];
    $("sheet-row").hidden = true;
    $("class").value = "JSS 2A";
    useRows(SAMPLE);
  }));
  $("sheet").addEventListener("change", (e) => attempt(() => chooseSheet(+e.target.value)));
  $("preview-head").addEventListener("change", (e) => { if (e.target.dataset.col) setRole(+e.target.dataset.col, e.target.value); });
  $("show-results").addEventListener("click", () => attempt(() => {
    if (!state.roles.includes("name")) throw new Error("Choose which column has the student names, using the box above it.");
    if (!state.roles.includes("score") && !state.roles.includes("total")) throw new Error("Choose at least one Score column to add up, or a Total given column.");
    drawResults();
  }));
  $("back").addEventListener("click", () => show("add"));
  $("change").addEventListener("click", () => show("check"));
  $("restart").addEventListener("click", reset);
  $("excel").addEventListener("click", () => attempt(async () => {
    const { buildXlsx } = await import(root.dataset.downloadXlsx);
    const { head, rows } = tableOf(state.results);
    save(buildXlsx({ sheet: state.className || "Results", rows: [head, ...rows.map((r) => r.values)] }), "xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet");
  }));
  $("pdf").addEventListener("click", () => attempt(downloadPdf));
  $("copy").addEventListener("click", () => attempt(copy));
  $("print").addEventListener("click", () => window.print());
}

state = fresh();
wire();
root.dataset.ready = "true";
