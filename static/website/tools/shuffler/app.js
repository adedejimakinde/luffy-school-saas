/* The exam paper shuffler's page (docs/website-tools.md): add questions, check them, choose options and download.
   Everything happens in this tab: no fetch, no beacon, no storage, no inline script or style, no eval.
   The Word reader, the sample, the A4 layout (PDF and print) and the Word writer load only when used. */

import { esc } from "../../../web/html.js";
import { LETTERS, PROBLEMS, editQuestion, isError, parseQuestions, problemsOf, questionText } from "./parse.js";

const STEPS = ["add", "check", "options"];
const INSTRUCTIONS = "Answer all questions. Choose the correct option.";
const $ = (id) => document.getElementById(`sp-${id}`);
const root = $("tool");
const fresh = () => ({ qs: [], skipped: [], cut: false, next: 1, papers: null });
/* One object for the whole visit: step 3 wires its buttons once and keeps this very object, so Start again empties it in place. */
const state = fresh();
const at = (q) => state.qs.indexOf(q) + 1;
const byId = (id) => state.qs.find((q) => q.id === +id);
const bad = () => state.qs.filter((q) => problemsOf(q).some(isError));
const pictures = () => state.qs.filter((q) => q.picture);

function show(step) {
  for (const id of STEPS) $(id).hidden = id !== step;
  document.querySelectorAll(".cp-steps li").forEach((li, i) => li.toggleAttribute("aria-current", STEPS[i] === step));
  $(`${step}-title`).focus({ preventScroll: true });
  root.scrollIntoView({ block: "start" });
}

function say(text, kind = "error") {
  const box = $("message");
  box.hidden = !text;
  box.textContent = text || "";
  box.dataset.kind = kind;
}

/* ---- Step 1 ---- */

function useText(text) {
  const { questions, skipped, truncated } = parseQuestions(text);
  if (!questions.length) throw new Error("We could not find any questions in that. Number each question (1. or Q1) and give it options (A. B. C. D.), or paste the questions instead.");
  Object.assign(state, { qs: questions.map((q) => ({ ...q, id: state.next++, keep: false })), skipped, cut: truncated });
  draw();
  show("check");
}

async function readFile(file) {
  const kind = file.name.toLowerCase().split(".").pop();
  if (kind === "doc" || kind === "odt" || kind === "rtf") throw new Error(`This is an old file type (.${kind}). Open it, choose "Save As", pick Word Document (.docx), and upload the new file.`);
  if (kind !== "docx" && kind !== "txt") throw new Error("We can read Word (.docx) and text (.txt) files. You can also paste the questions.");
  if (file.size > 10 * 1024 * 1024) throw new Error("That file is over 10 MB. Save just the questions in a file of their own and try again.");
  if (!file.size) throw new Error("That file is empty.");
  $("status").textContent = "Reading the file...";
  if (kind === "txt") return useText(await file.text());
  const { readDocxLines } = await import(root.dataset.openFile);
  useText((await readDocxLines(await file.arrayBuffer())).lines.join("\n"));
}

async function attempt(work) {
  say("");
  try { await work(); } catch (error) { say(error && error.message ? error.message : "Something went wrong reading that. Try pasting the questions instead."); console.error(error); } finally { $("status").textContent = ""; }
}

/* ---- Step 2: every question, its options and its answer ---- */

function view(q) {
  const codes = problemsOf(q);
  return `<p class="sp-stem">${esc(q.stem) || "<i>(no text)</i>"}</p><ol class="sp-opts" type="A">${q.options.map((o, i) => `<li${q.answer === i ? ' class="sp-right"' : ""}>${esc(o.text) || "<i>(empty)</i>"}${q.answer === i ? '<span class="sr"> (the correct answer)</span>' : ""}</li>`).join("")}</ol>`
    + (codes.length ? `<ul class="sp-flags">${codes.map((c) => `<li data-kind="${PROBLEMS[c][0]}"><b>${isError(c) ? "Fix:" : "Check:"}</b> ${PROBLEMS[c][1]}</li>`).join("")}</ul>` : "")
    + (q.answerNote ? `<p class="cp-hint">The answer in your text was "${esc(q.answerNote)}".</p>` : "");
}

const choices = (q) => `<option value="">Choose the answer</option>${q.options.map((o, i) => `<option value="${i}"${q.answer === i ? " selected" : ""}>${LETTERS[i]}. ${esc(o.text.slice(0, 50))}</option>`).join("")}`;

function badge(q) {
  const codes = problemsOf(q);
  return codes.some(isError) ? ["bad", "Needs fixing"] : codes.length ? ["warn", "Check"] : ["ok", "Looks right"];
}

function card(q) {
  const [kind, label] = badge(q), n = at(q);
  return `<li class="sp-q" id="sp-q-${q.id}" data-state="${kind}"><div class="sp-q-head"><h3>Question ${n}</h3><span class="sp-badge" data-kind="${kind}">${label}</span></div>
    <div class="sp-view">${view(q)}</div>
    <p class="cp-field"><label for="sp-ans-${q.id}">Correct answer for question ${n}</label><select id="sp-ans-${q.id}" data-answer="${q.id}">${choices(q)}</select></p>
    <details><summary>Fix the text of question ${n}</summary><label for="sp-text-${q.id}">The question, then one option on each line</label>
    <textarea id="sp-text-${q.id}" data-text="${q.id}" rows="6" spellcheck="false" autocomplete="off">${esc(questionText(q))}</textarea><p class="cp-hint">Changes are kept when you leave the box.</p></details>
    <p class="cp-actions"><button class="btn btn-outline" type="button" data-remove="${q.id}">Remove question ${n}</button></p></li>`;
}

function draw() {
  $("cards").innerHTML = state.qs.map(card).join("");
  summarise();
}

function summarise() {
  const n = state.qs.length, fix = bad().length, look = state.qs.filter((q) => problemsOf(q).length).length - fix;
  $("count").textContent = `${n} question${n === 1 ? "" : "s"} found. ${fix ? `${fix} need${fix === 1 ? "s" : ""} fixing before you go on.` : "Every question has its answer."}${look > 0 ? ` ${look} to look at.` : ""}`;
  const pics = pictures(), left = state.skipped, notes = [];
  if (state.cut) notes.push("Only the first 200 questions were read. Make a second set for the rest.");
  if (pics.length) notes.push(`Pictures are not copied. These questions had a picture in your Word file: ${pics.map(at).join(", ")}. Add each by hand to the printed papers or the Word download.`);
  if (left.length) notes.push(`${left.length} line${left.length === 1 ? "" : "s"} outside any question ${left.length === 1 ? "was" : "were"} left out: ${left.slice(0, 3).map((l) => `"${l.slice(0, 50)}"`).join(", ")}${left.length > 3 ? " and more" : ""}.`);
  $("check-notes").innerHTML = notes.map((t) => `<li>${esc(t)}</li>`).join("");
}

function repaint(q, select) {
  const el = $(`q-${q.id}`), [kind, label] = badge(q);
  el.dataset.state = kind;
  Object.assign(el.querySelector(".sp-badge"), { textContent: label });
  el.querySelector(".sp-badge").dataset.kind = kind;
  el.querySelector(".sp-view").innerHTML = view(q);
  if (select) $(`ans-${q.id}`).innerHTML = choices(q);
  summarise();
}

async function toOptions() {
  const wrong = bad();
  if (wrong.length) {
    say(`Fix ${wrong.length === 1 ? "this question" : "these questions"} first: ${wrong.map(at).join(", ")}. An answer is never guessed.`);
    $(`q-${wrong[0].id}`).scrollIntoView({ block: "center" });
    return $(`ans-${wrong[0].id}`).focus({ preventScroll: true });
  }
  say("");
  $("status").textContent = "Getting the options ready...";
  (await import(root.dataset.options)).start({ state, root, say, show, at });
}

/* ---- Start again, and wiring ---- */

function reset() {
  Object.assign(state, fresh());
  for (const id of ["file", "paste", "school", "subject", "class", "term", "session", "time", "code"]) $(id).value = "";
  $("instructions").value = INSTRUCTIONS;
  document.querySelector('input[name="sp-versions"][value="2"]').checked = true;
  $("shuffle-questions").checked = $("shuffle-options").checked = true;
  for (const id of ["cards", "keep-list", "option-notes", "papers", "sheet-head", "sheet-body", "check-notes"]) $(id).innerHTML = "";
  $("output").hidden = true;
  say("");
  show("add");
}

function wire() {
  const drop = $("drop"), choose = (file) => file && attempt(() => readFile(file));
  $("file").addEventListener("change", (e) => { choose(e.target.files[0])?.finally(() => { e.target.value = ""; }); });
  for (const type of ["dragenter", "dragover"]) drop.addEventListener(type, (e) => { e.preventDefault(); drop.classList.add("is-over"); });
  for (const type of ["dragleave", "dragend"]) drop.addEventListener(type, () => drop.classList.remove("is-over"));
  drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("is-over"); choose(e.dataTransfer.files[0]); });
  $("use-paste").addEventListener("click", () => attempt(() => {
    if (!$("paste").value.trim()) throw new Error("Paste your questions in the box first, or choose a file.");
    useText($("paste").value);
  }));
  $("sample").addEventListener("click", () => attempt(async () => {
    for (const [id, value] of [["subject", "Mathematics"], ["class", "JSS 2"]]) if (!$(id).value.trim()) $(id).value = value;
    useText((await import(root.dataset.sample)).SAMPLE);
  }));
  $("cards").addEventListener("change", ({ target }) => {
    if (target.dataset.answer) Object.assign(byId(target.dataset.answer), { answer: target.value === "" ? null : +target.value, conflict: false, answerNote: "" }) && repaint(byId(target.dataset.answer));
    else if (target.dataset.text) { const q = byId(target.dataset.text); Object.assign(q, editQuestion(q, target.value)); repaint(q, true); }
  });
  $("cards").addEventListener("click", ({ target }) => {
    const id = target.closest("[data-remove]")?.dataset.remove;
    if (!id) return;
    state.qs = state.qs.filter((q) => q.id !== +id);
    if (!state.qs.length) { reset(); return say("All the questions were removed. Add your questions again.", "info"); }
    draw();
    $("check-title").focus();
  });
  $("to-options").addEventListener("click", () => attempt(toOptions));
  $("back-add").addEventListener("click", () => show("add"));
  $("back-check").addEventListener("click", () => { say(""); show("check"); });
  $("restart").addEventListener("click", reset);
}

wire();
root.dataset.ready = "true";
