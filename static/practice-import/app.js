/**
 * The practice import page: add files, see the check, import, and undo (`practice/staging.py`).
 *
 * Three steps on one page, in the order a person takes them, after one choice: add new
 * questions, or update questions already in the bank. The server keeps the choice with the
 * waiting files and checks them by it.
 *
 * 1. **Add files.** One drop area and a Choose files button. Each file is checked for its
 *    kind and size here, read into memory at once, and sent (`api.upload`), with a bar of
 *    its own. A CSV, a zip of pictures, or one zip of both; a new file replaces the one it
 *    stands in for, and the rest stay.
 * 2. **Check.** The server's check of the files that are waiting: how many questions are
 *    new and how many are already in the bank, by subject and topic, the pictures, every
 *    row as it will show (or, for an update, each change before and after), and every
 *    problem by row and column with how to fix it. **The maths is checked here**, by
 *    drawing it (`docs/maths.md`): a formula that will not draw is a problem like any
 *    other. Import stays off while there is a problem, the maths is not yet checked, or
 *    there is nothing new.
 * 3. **Import**, all or nothing, then what was made, with a link to it.
 *
 * Under them, the last imports, each with Undo, asked twice, and refused with the reason
 * once a question of it has been put in a practice paper.
 *
 * The renderers are pure functions of the state (`tests/js/practice_import.test.js`).
 */

import { esc } from "../web/html.js";
import { loadMaths, mathsHtml, mathsProblems, mathsReady } from "../web/maths.js";
import { call, csrfToken, kindOf, sha256Hex, sizeProblem, sizeWords, upload, uploadId, zipProblem } from "./api.js";

/** How many problems are listed on the page; the download has them all. */
export const PROBLEMS_SHOWN = 200;
/** How many of the file's rows are drawn at first, and with each Show more. */
export const ROWS_SHOWN = 20;

const plural = (n, one, many = `${one}s`) => `${Number(n).toLocaleString("en-GB")} ${n === 1 ? one : many}`;

const STATE_WORDS = { new: "New", skipped: "Already in the bank", problem: "Has a problem" };

function bar(fraction) {
  const percent = Math.round(Math.max(0, Math.min(1, fraction)) * 100);
  return `<div class="pqi-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${percent}">
    <div class="pqi-bar-fill" style="width:${percent}%"></div></div>`;
}

/** One file on its way up, or refused before it went. */
export function localFileHtml(entry) {
  const head = `<div class="pqi-file-head"><span class="pqi-file-name">${esc(entry.name)}</span>
    <span class="pqi-file-size">${esc(sizeWords(entry.size))}</span></div>`;
  if (entry.status === "refused") {
    return `<li class="pqi-file pqi-file-bad" data-key="${esc(entry.key)}">${head}
      <p class="pqi-error">${esc(entry.detail)}</p>
      <div class="pqi-actions"><button type="button" class="pqi-button" data-dismiss="${esc(entry.key)}">Close</button></div></li>`;
  }
  if (entry.status === "failed") {
    return `<li class="pqi-file pqi-file-bad" data-key="${esc(entry.key)}">${head}${bar(entry.progress)}
      <p class="pqi-error">${esc(entry.detail)} It was tried ${entry.tries} times.</p>
      <div class="pqi-actions">
        <button type="button" class="pqi-button pqi-primary" data-retry="${esc(entry.key)}">Retry</button>
        <button type="button" class="pqi-button" data-dismiss="${esc(entry.key)}">Cancel</button></div></li>`;
  }
  const words = entry.status === "reading" ? "Reading the file"
    : entry.status === "waiting" ? "Waiting to send"
      : entry.status === "checking" ? "Sent. Checking the file"
        : `Sending, ${Math.round(entry.progress * 100)}%`;
  return `<li class="pqi-file" data-key="${esc(entry.key)}">${head}${bar(entry.progress)}
    <p class="pqi-file-status">${esc(words)}</p></li>`;
}

/** One file the server holds for the import. */
export function stagedFileHtml(file) {
  return `<li class="pqi-file pqi-file-done">
    <div class="pqi-file-head"><span class="pqi-file-name">${esc(file.name)}</span>
    <span class="pqi-file-size">${esc(file.size_words)}</span></div>
    <p class="pqi-file-status">Uploaded. ${esc(file.role_words)}, used for the ${esc(file.used_for)}.</p>
    <div class="pqi-actions"><button type="button" class="pqi-button" data-remove="${file.id}">Remove</button></div></li>`;
}

export function filesHtml(locals, report) {
  const staged = report ? report.files.map(stagedFileHtml) : [];
  return [...staged, ...locals.map(localFileHtml)].join("");
}

function thumb(urls, report, name) {
  const src = `${urls.picture}?name=${encodeURIComponent(name)}&v=${report.version}`;
  return `<img class="pqi-thumb" src="${esc(src)}" alt="${esc(name)}" loading="lazy" width="80" height="80">`;
}

/** A question's words as a candidate will see them. */
const words = (text) => mathsHtml(text, { lines: true });

function peekHtml(report, urls, shown_rows) {
  if (!report.peek.length) return "";
  const rows = report.peek.slice(0, shown_rows).map((row) => {
    const shown = new Set(row.thumbs.map((n) => n.toLowerCase()));
    const pictures = Object.values(row.pictures).map((name) => (shown.has(name.toLowerCase())
      ? thumb(urls, report, name)
      : `<span class="pqi-missing">${esc(name)}</span>`)).join("");
    return `<tr class="pqi-row-${esc(row.state)}">
      <td>${row.row}</td><td>${esc(STATE_WORDS[row.state] || row.state)}</td><td class="pqi-stem">${words(row.stem)}</td>
      <td class="pqi-pictures">${pictures}</td><td>${esc(row.subject)}</td><td>${esc(row.topic)}</td>
      ${row.options.map((o) => `<td>${words(o)}</td>`).join("")}
      <td>${esc(row.answer)}</td><td class="pqi-stem">${words(row.explanation || "")}</td><td>${esc(row.status)}</td></tr>`;
  }).join("");
  const left = report.peek.length - Math.min(shown_rows, report.peek.length);
  const more = left
    ? `<p>${esc(plural(left, "more row"))}. <button type="button" class="pqi-button" data-more>Show ${Math.min(left, ROWS_SHOWN)} more</button></p>`
    : "";
  return `<h3>The rows of the file, as they will show</h3>
    <div class="pqi-scroll" tabindex="0" role="region" aria-label="The rows of the file">
    <table class="pqi-table"><thead><tr><th scope="col">Row</th><th scope="col">Will be</th><th scope="col">Question</th>
    <th scope="col">Pictures</th><th scope="col">Subject</th><th scope="col">Topic</th><th scope="col">A</th><th scope="col">B</th>
    <th scope="col">C</th><th scope="col">D</th><th scope="col">Answer</th><th scope="col">Explanation</th><th scope="col">Status</th></tr></thead>
    <tbody>${rows}</tbody></table></div>${more}`;
}

function topicsHtml(report) {
  if (!report.topics.length) return "";
  const rows = report.topics.map((t) => `<tr><td>${esc(t.subject)}</td><td>${esc(t.topic)}</td><td class="pqi-number">${t.count}</td></tr>`).join("");
  return `<h3>New questions by subject and topic</h3>
    <div class="pqi-scroll" tabindex="0" role="region" aria-label="New questions by subject and topic">
    <table class="pqi-table pqi-topics"><thead><tr><th scope="col">Subject</th><th scope="col">Topic</th>
    <th scope="col" class="pqi-number">Questions</th></tr></thead><tbody>${rows}</tbody></table></div>`;
}

/**
 * The maths in the cells the check names (`report.maths`): every formula that will show as
 * typed, as a problem by row and column. `waiting` until KaTeX is in to draw them with, and
 * `failed` when it could not be fetched, so nothing is imported unchecked.
 */
export function mathsCheck(report, { failed = false } = {}) {
  const cells = (report && report.maths) || [];
  const problems = cells.flatMap((cell) => mathsProblems(cell.text).map((found) => ({
    row: cell.row,
    column: cell.column,
    reason: `${found.source} will show as typed: ${found.why}`,
    fix: "Correct the formula, then add the file again.",
  })));
  const unchecked = cells.length > 0 && !mathsReady();
  return { problems, waiting: unchecked && !failed, failed: unchecked && failed };
}

/** Every problem, the server's and the maths', the file's own first and then by row. */
const allProblems = (report, maths) => [...report.problems, ...maths.problems].sort((a, b) => (a.row || 0) - (b.row || 0));

/** A CSV cell a spreadsheet shows as text, never runs as a formula. */
function cell(value) {
  const text = String(value ?? "");
  const safe = /^[=+\-@\t\r]/.test(text) ? `'${text}` : text;
  return `"${safe.replace(/"/g, '""')}"`;
}

/** The problem list as a CSV file in the address, for a list the server does not have whole. */
export function problemsCsv(problems) {
  const lines = [["row", "column", "problem", "how to fix it"], ...problems.map((p) => [p.row || "", p.column, p.reason, p.fix])];
  return `data:text/csv;charset=utf-8,${encodeURIComponent(`\ufeff${lines.map((l) => l.map(cell).join(",")).join("\r\n")}\r\n`)}`;
}

function problemsHtml(problems, urls, { maths }) {
  if (!problems.length) return "";
  const download = maths ? problemsCsv(problems) : urls.problems;
  const items = problems.slice(0, PROBLEMS_SHOWN).map((p) => {
    const where = p.row ? `Row ${p.row}${p.column ? `, ${p.column}` : ""}` : "";
    return `<li>${where ? `<strong>${esc(where)}:</strong> ${esc(p.reason)}` : esc(p.reason)}
      ${p.fix ? `<span class="pqi-fix">How to fix: ${esc(p.fix)}</span>` : ""}</li>`;
  }).join("");
  const more = problems.length > PROBLEMS_SHOWN
    ? `<p>The first ${PROBLEMS_SHOWN} are listed here. The download has all ${problems.length.toLocaleString("en-GB")}.</p>` : "";
  return `<div class="pqi-problems" role="alert">
    <h3>${esc(plural(problems.length, "problem"))} to fix before importing</h3>
    <p>Nothing is changed or cut for you. Fix each one in your file, then add the file again: the other files stay.</p>
    <p><a class="pqi-button" href="${esc(download)}" download="problems.csv">Download problem list (CSV)</a></p>
    ${more}<ol class="pqi-problem-list">${items}</ol></div>`;
}

/** One side of the comparison: a picture, or that there is none, with its description. */
function side(title, src, alt) {
  const picture = src
    ? `<img class="pqi-side-picture" src="${esc(src)}" alt="${esc(alt)}" loading="lazy">`
    : `<p class="pqi-none">No picture</p>`;
  return `<figure class="pqi-side"><figcaption>${esc(title)}</figcaption>${picture}
    ${alt ? `<p class="pqi-alt">${esc(alt)}</p>` : ""}</figure>`;
}

function textSide(title, text) {
  return `<figure class="pqi-side"><figcaption>${esc(title)}</figcaption>
    ${text ? `<div class="pqi-words">${words(text)}</div>` : `<p class="pqi-none">Blank</p>`}</figure>`;
}

function partHtml(part, report, urls) {
  if (part.text) {
    return `<h4>${esc(part.label)}${part.right ? " (the right answer)" : ""}</h4>
    <div class="pqi-compare">${textSide("Now", part.old)}${textSide("New", part.new)}</div>`;
  }
  const current = part.old ? urls.current.replace("KEY", encodeURIComponent(part.old)) : "";
  let becomes = current;
  if (part.new) becomes = part.thumb ? `${urls.picture}?name=${encodeURIComponent(part.new)}&v=${report.version}` : "";
  const title = part.new ? `New: ${part.new}` : "New: same picture, new description";
  return `<h4>${esc(part.label)}</h4>
    <div class="pqi-compare">${side("Now", current, part.old_alt)}${side(title, becomes, part.new_alt)}</div>`;
}

/** Every matched question with what changes on it: now on the left, new on the right. */
function updatesHtml(report, urls) {
  if (!report.updates.length) return "";
  const items = report.updates.map((u) => `<li class="pqi-update">
    <p class="pqi-update-where"><strong>Row ${u.row}</strong>, ${esc(u.subject)}</p>
    <div class="pqi-update-stem">${words(u.stem)}</div>
    ${u.parts.map((part) => partHtml(part, report, urls)).join("")}</li>`).join("");
  return `<h3>What will change</h3><ol class="pqi-updates">${items}</ol>`;
}

/** Why Import (or Update) is off, or "" when it is on. */
export function blockedWords(report, maths = mathsCheck(report)) {
  const updating = report.mode === "update";
  if (report.waiting_for_csv) return "Add the CSV file of questions to check it.";
  if (report.problems.length || maths.problems.length) return `${updating ? "Update" : "Import"} is off until every problem is fixed.`;
  if (maths.waiting) return "Checking the maths.";
  if (maths.failed) return "The maths could not be checked: what draws it did not load. Check your connection, then reload the page.";
  if (updating) {
    return report.updates.length ? "" : "There is nothing to update: no row changes anything.";
  }
  if (!report.new) return "There is nothing new to import: every question in the file is already in the bank.";
  return "";
}

function countsHtml(counts) {
  return `<dl class="pqi-counts">${counts
    .map(([name, n]) => `<div><dt>${esc(name)}</dt><dd>${n.toLocaleString("en-GB")}</dd></div>`).join("")}</dl>`;
}

/** The check of the waiting files, and the Import or Update button. */
export function checkHtml(report, urls, { busy = false, pending = 0, rows = ROWS_SHOWN, mathsFailed = false } = {}) {
  if (!report) return "";
  if (pending) {
    return `<h2 id="pqi-check-title">2. Check</h2>
      <p>Sending ${esc(plural(pending, "more file"))}. The check is shown when every file is in.</p>`;
  }
  const maths = mathsCheck(report, { failed: mathsFailed });
  const problems = allProblems(report, maths);
  const blocked = blockedWords(report, maths);
  const updating = report.mode === "update";
  const ready = report.ready && !maths.problems.length && !maths.waiting && !maths.failed;
  let counts;
  if (report.waiting_for_csv) {
    counts = `<p>${report.pictures_in_zip
      ? `The zip is in, with ${esc(plural(report.pictures_in_zip, "picture"))}. Now add the CSV file of questions.`
      : "Add the CSV file of questions."}</p>`;
  } else {
    counts = countsHtml([
      ...(updating
        ? [["Questions to update", report.updates.length], ["Rows that change nothing", report.unchanged], ["New pictures", report.pictures]]
        : [["New questions", report.new], ["Skipped, already in the bank", report.skipped], ["Pictures", report.pictures]]),
      ["Rows in the file", report.rows], ["Problems", problems.length],
    ]);
  }
  let label = busy ? "Importing" : `Import ${plural(report.new, "question")}`;
  if (updating) label = busy ? "Updating" : `Update ${plural(report.updates.length, "question")}`;
  const promise = updating ? "Every question is updated, or none is." : "Every row is saved, or none is.";
  return `<h2 id="pqi-check-title">2. Check</h2>${counts}
    ${problemsHtml(problems, urls, { maths: maths.problems.length > 0 })}
    ${updating ? updatesHtml(report, urls) : `${topicsHtml(report)}${peekHtml(report, urls, rows)}`}
    <div class="pqi-confirm">
      <button type="button" class="pqi-button pqi-primary pqi-large" data-confirm
        ${ready && !busy ? "" : "disabled"} aria-describedby="pqi-blocked">${esc(label)}</button>
      <p id="pqi-blocked" class="pqi-blocked">${esc(blocked || promise)}</p>
      <button type="button" class="pqi-button" data-clear>Start again</button>
    </div>
    <p>The files wait here until ${esc(report.expires_words)}, then they are removed.</p>`;
}

/** What one import made or changed. */
export function doneHtml(imported) {
  if (!imported) return "";
  if (imported.kind === "update") {
    return `<h2 id="pqi-done-title" tabindex="-1">3. Updated ${esc(plural(imported.updated, "question"))}</h2>
    <ul class="pqi-done-list">
      <li>${esc(plural(imported.updated, "question"))} updated</li>
      ${imported.pictures ? `<li>${esc(plural(imported.pictures, "new picture"))} saved</li>` : ""}
      <li>From ${esc(imported.files.join(", "))}</li></ul>
    <div class="pqi-actions">
      <a class="pqi-button pqi-primary pqi-large" href="${esc(imported.link)}">See the updated questions</a>
      <button type="button" class="pqi-button pqi-large" data-again>Import more</button></div>`;
  }
  return `<h2 id="pqi-done-title" tabindex="-1">3. Imported ${esc(plural(imported.created, "question"))}</h2>
    <ul class="pqi-done-list">
      <li>${esc(plural(imported.created, "question"))} created</li>
      <li>${esc(plural(imported.skipped, "question"))} skipped, already in the bank</li>
      <li>${esc(plural(imported.pictures, "picture"))} saved</li>
      <li>From ${esc(imported.files.join(", "))}</li></ul>
    <div class="pqi-actions">
      <a class="pqi-button pqi-primary pqi-large" href="${esc(imported.link)}">See the imported questions</a>
      <button type="button" class="pqi-button pqi-large" data-again>Import more questions</button></div>`;
}

/** The last imports, each with Undo or the reason it cannot be undone. */
export function historyHtml(history, { asking = null, busy = null } = {}) {
  if (!history.length) return "<p>No imports yet.</p>";
  return `<ol class="pqi-history">${history.map((h) => {
    const updating = h.kind === "update";
    const does = updating
      ? `This puts back what it changed on ${plural(h.left, "question")}.`
      : `This deletes the ${plural(h.left, "question")} it created that are still in the bank, and their pictures. It cannot be reversed.`;
    const made = updating
      ? `Updated ${plural(h.updated, "question")}${h.pictures ? `, ${plural(h.pictures, "new picture")} saved` : ""}.`
      : `${plural(h.created, "question")} created, ${plural(h.skipped, "question")} skipped, ${plural(h.pictures, "picture")} saved.`;
    let action;
    if (h.undone || !h.can_undo) {
      action = `<p class="pqi-why">${esc(h.why_not)}</p>
        <button type="button" class="pqi-button" disabled>Undo this import</button>`;
    } else if (asking === h.id) {
      action = `<div class="pqi-ask" role="group" aria-labelledby="pqi-ask-${h.id}">
        <p id="pqi-ask-${h.id}"><strong>Undo this import?</strong> ${esc(does)}</p>
        <div class="pqi-actions">
          <button type="button" class="pqi-button pqi-danger" data-undo-yes="${h.id}" ${busy === h.id ? "disabled" : ""}>
            ${busy === h.id ? "Undoing" : "Yes, undo the import"}</button>
          <button type="button" class="pqi-button" data-undo-no="${h.id}">Keep it</button></div></div>`;
    } else {
      action = `<button type="button" class="pqi-button" data-undo="${h.id}">Undo this import</button>`;
    }
    return `<li class="pqi-history-item">
      <p class="pqi-history-when"><strong>${esc(h.when)}</strong>, by ${esc(h.by)}</p>
      <p>${esc(h.files.join(", "))}</p>
      <p>${esc(made)}</p>${action}</li>`;
  }).join("")}</ol>`;
}

// -- the page ------------------------------------------------------------------------------

export function mount(root, { fetchImpl = fetch, doc = globalThis.document } = {}) {
  const setup = JSON.parse(root.dataset.setup);
  const { urls, limits, chunk } = setup;
  const token = csrfToken(doc);
  const $ = (selector) => root.querySelector(selector);
  const page = {
    mode: "add", locals: [], report: null, history: [], imported: null, asking: null, undoing: null, busy: false, sending: false,
    rows: ROWS_SHOWN, mathsFailed: false, mathsAsked: false,
  };
  let keys = 0;

  const announce = (words) => {
    $("[data-announce]").textContent = words;
  };

  function draw() {
    $("[data-files]").innerHTML = filesHtml(page.locals, page.report);
    root.querySelectorAll("[data-mode]").forEach((radio) => {
      radio.checked = radio.value === page.mode;
      radio.disabled = page.busy;
    });
    const check = $("[data-check]");
    check.hidden = !page.report || Boolean(page.imported);
    const pending = page.locals.filter((e) => ["reading", "waiting", "sending", "checking"].includes(e.status)).length;
    checkMaths();
    check.innerHTML = checkHtml(page.report, urls, {
      busy: page.busy, pending, rows: page.rows, mathsFailed: page.mathsFailed,
    });
    const done = $("[data-done]");
    done.hidden = !page.imported;
    done.innerHTML = doneHtml(page.imported);
    $("[data-add]").hidden = Boolean(page.imported);
    $("[data-modes]").hidden = Boolean(page.imported);
    $("[data-history]").innerHTML = historyHtml(page.history, { asking: page.asking, busy: page.undoing });
  }

  /** Fetch what draws the maths, once, when the check has some; then draw the check again. */
  function checkMaths() {
    if (!page.report?.maths?.length || mathsReady() || page.mathsAsked) return;
    page.mathsAsked = true;
    loadMaths({ doc }).then((loaded) => {
      page.mathsFailed = !loaded;
      page.mathsAsked = !loaded;
      draw();
    });
  }

  function take(body) {
    if (!body) return;
    if ("mode" in body) page.mode = body.mode;
    if ("report" in body) {
      if (body.report?.version !== page.report?.version) {
        page.rows = ROWS_SHOWN;
        page.mathsFailed = page.mathsAsked = false;
      }
      page.report = body.report;
    }
    if ("history" in body) page.history = body.history;
  }

  async function refresh(fresh = false) {
    const { status, body } = await call(`${urls.state}${fresh ? "?fresh=1" : ""}`, { fetchImpl });
    if (status === 200) take(body);
    else announce((body && body.detail) || "The page could not load what is waiting. Reload it.");
    draw();
  }

  async function sendNext() {
    if (page.sending) return;
    const entry = page.locals.find((e) => e.status === "waiting");
    if (!entry) return;
    page.sending = true;
    entry.status = "sending";
    draw();
    const result = await upload({
      buffer: entry.buffer, name: entry.name, id: entry.id, url: urls.upload, token, chunk,
      from: entry.next, digest: entry.digest, fetchImpl,
      onProgress: (fraction) => {
        entry.progress = fraction;
        if (fraction >= 1) entry.status = "checking";
        draw();
      },
    });
    page.sending = false;
    if (result.ok) {
      page.locals = page.locals.filter((e) => e !== entry);
      take(result.body);
      announce(`${entry.name} is uploaded and checked.`);
    } else {
      entry.next = result.next;
      entry.detail = result.detail;
      entry.tries = 4;
      entry.status = result.status === 413 || result.status === 415 ? "refused" : "failed";
      if (!result.retry) {
        entry.restart = true;
        entry.tries = 1;
      }
      announce(`${entry.name}: ${result.detail}`);
    }
    draw();
    sendNext();
  }

  async function add(file) {
    keys += 1;
    const entry = { key: `f${keys}`, name: file.name, size: file.size, progress: 0, next: 0, tries: 0, status: "reading", detail: "" };
    page.locals.push(entry);
    page.imported = null;
    const wrong = sizeProblem(file.name, file.size, limits);
    if (wrong) {
      Object.assign(entry, { status: "refused", detail: wrong });
      draw();
      return;
    }
    draw();
    try {
      // Read now, while the file is as it was chosen; only this copy is ever sent.
      entry.buffer = await file.arrayBuffer();
    } catch {
      Object.assign(entry, { status: "refused", detail: `${file.name} could not be read from your device. Choose it again.` });
      draw();
      return;
    }
    const zipWrong = kindOf(file.name) === "zip" ? zipProblem(file.name, entry.buffer, limits) : "";
    if (zipWrong) {
      Object.assign(entry, { status: "refused", detail: zipWrong, buffer: null });
      draw();
      return;
    }
    entry.digest = await sha256Hex(entry.buffer);
    entry.id = uploadId();
    entry.status = "waiting";
    draw();
    sendNext();
  }

  function addAll(files) {
    // Taken from the list at once: each file is read as soon as it is chosen.
    Array.from(files || []).forEach((file) => add(file));
  }

  async function post(url, body) {
    return call(url, { method: "POST", body: body === undefined ? {} : body, token, fetchImpl });
  }

  root.addEventListener("change", async (event) => {
    const radio = event.target.closest("[data-mode]");
    if (!radio) return;
    page.mode = radio.value;
    page.imported = null;
    // The check shown is of the other choice: it is put away until the new one is in.
    page.report = null;
    draw();
    const { status, body } = await post(urls.mode, { mode: radio.value });
    if (status === 200) {
      take(body);
      draw();
    } else {
      announce((body && body.detail) || "The choice could not be saved. Try again.");
      await refresh();
    }
  });

  const input = $("[data-input]");
  input.addEventListener("change", () => {
    addAll(input.files);
    input.value = "";
  });
  $("[data-choose]").addEventListener("click", () => input.click());

  const drop = $("[data-drop]");
  ["dragenter", "dragover"].forEach((type) => drop.addEventListener(type, (event) => {
    event.preventDefault();
    drop.classList.add("pqi-drop-over");
  }));
  ["dragleave", "drop"].forEach((type) => drop.addEventListener(type, () => drop.classList.remove("pqi-drop-over")));
  drop.addEventListener("drop", (event) => {
    event.preventDefault();
    addAll(event.dataTransfer && event.dataTransfer.files);
  });
  // A file dropped beside the area is not opened in place of the page.
  ["dragover", "drop"].forEach((type) => doc.defaultView && doc.defaultView.addEventListener(type, (event) => {
    if (!drop.contains(event.target)) event.preventDefault();
  }));

  root.addEventListener("click", async (event) => {
    const button = event.target.closest("button, a");
    if (!button || !root.contains(button)) return;
    const data = button.dataset;
    if (data.retry) {
      const entry = page.locals.find((e) => e.key === data.retry);
      if (entry) {
        if (entry.restart) Object.assign(entry, { id: uploadId(), next: 0, progress: 0, restart: false });
        entry.status = "waiting";
        draw();
        sendNext();
      }
    } else if (data.dismiss) {
      page.locals = page.locals.filter((e) => e.key !== data.dismiss);
      draw();
    } else if (data.remove) {
      const { status, body } = await post(urls.remove.replace("/0/", `/${data.remove}/`));
      if (status === 200) take(body);
      else announce((body && body.detail) || "The file could not be removed. Try again.");
      draw();
    } else if (data.clear !== undefined) {
      const { status, body } = await post(urls.clear);
      if (status === 200) take(body);
      page.locals = page.locals.filter((e) => e.status === "sending" || e.status === "waiting");
      draw();
    } else if (data.more !== undefined) {
      page.rows += ROWS_SHOWN;
      draw();
      $("[data-more]")?.focus();
    } else if (data.confirm !== undefined && page.report && !page.busy && !blockedWords(page.report)) {
      page.busy = true;
      draw();
      const { status, body } = await post(urls.confirm, { version: page.report.version });
      page.busy = false;
      if (status === 200) {
        page.imported = body.imported;
        take(body);
        draw();
        const title = $("#pqi-done-title");
        if (title) title.focus();
        announce(body.imported.kind === "update"
          ? `Updated ${plural(body.imported.updated, "question")}.`
          : `Imported ${plural(body.imported.created, "question")}.`);
        return;
      }
      await refresh(true);
      announce((body && body.detail) || "Nothing was saved. Try again.");
    } else if (data.again !== undefined) {
      page.imported = null;
      draw();
    } else if (data.undo) {
      page.asking = Number(data.undo);
      draw();
    } else if (data.undoNo) {
      page.asking = null;
      draw();
    } else if (data.undoYes) {
      const id = Number(data.undoYes);
      page.undoing = id;
      draw();
      const { status, body } = await post(urls.undo.replace("/0/", `/${id}/`));
      page.undoing = null;
      page.asking = null;
      if (status === 200) {
        take(body);
        announce(body.undone.kind === "update"
          ? `The update is undone: ${plural(body.undone.removed, "question")} put back as they were.`
          : `The import is undone: ${plural(body.undone.removed, "question")} removed.`);
      } else {
        announce((body && body.detail) || "The import could not be undone. Try again.");
        await refresh();
      }
      draw();
    }
  });

  draw();
  // Checked again at each visit: the questions may have changed since the last one.
  refresh(true);
  return page;
}

const root = globalThis.document && globalThis.document.getElementById("pq-import");
if (root) mount(root);
