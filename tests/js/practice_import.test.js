/**
 * The practice import page (`static/practice-import/`, `practice/staging.py`).
 *
 * What is held here is the page's half of the staged import: a file is checked for its
 * kind and size before it is read, a zip's pictures are checked for size from the zip's
 * own directory, each piece is sent from the copy read into memory and retried three
 * times when the network or the server fails, a refusal is not retried, and Import is
 * off while the check lists a problem, a formula that will not draw among them. In update
 * mode each matched question is shown with each changed field now beside the new one.
 */

import { test } from "node:test";
import assert from "node:assert/strict";

import { kindOf, retryable, sizeProblem, upload, uploadId, zipEntries, zipProblem } from "../../static/practice-import/api.js";
import { blockedWords, checkHtml, doneHtml, historyHtml, localFileHtml, mathsCheck, problemsCsv, ROWS_SHOWN } from "../../static/practice-import/app.js";
import { useDrawing } from "../../static/web/maths.js";
import { drawing } from "./katex.js";

const LIMITS = { csv: 2 * 1024 * 1024, zip: 20 * 1024 * 1024, picture: 500 * 1024 };
const URLS = { picture: "/pic/", problems: "/problems.csv" };

/** A zip's central directory and end record, enough for `zipEntries`: names and unpacked sizes. */
function fakeZip(entries) {
  const encoder = new TextEncoder();
  const parts = [];
  let directory = 0;
  for (const { name, size } of entries) {
    const bytes = encoder.encode(name);
    const record = new DataView(new ArrayBuffer(46 + bytes.length));
    record.setUint32(0, 0x02014b50, true);
    record.setUint32(24, size, true);
    record.setUint16(28, bytes.length, true);
    new Uint8Array(record.buffer).set(bytes, 46);
    parts.push(new Uint8Array(record.buffer));
    directory += record.byteLength;
  }
  const end = new DataView(new ArrayBuffer(22));
  end.setUint32(0, 0x06054b50, true);
  end.setUint16(10, entries.length, true);
  end.setUint32(16, 0, true);
  parts.push(new Uint8Array(end.buffer));
  const out = new Uint8Array(directory + 22);
  let at = 0;
  for (const part of parts) {
    out.set(part, at);
    at += part.length;
  }
  return out.buffer;
}

function report(more = {}) {
  return {
    version: 3, files: [], waiting_for_csv: false, rows: 2, new: 2, skipped: 1, pictures: 1, pictures_in_zip: 1,
    topics: [{ subject: "Biology", topic: "Cells", count: 2 }],
    peek: [{ row: 2, state: "new", subject: "Biology", topic: "Cells", stem: "Which <b>part</b>?", options: ["a", "", "c", "d"],
      answer: "B", status: "live", pictures: { stem_image: "cell.png" }, thumbs: ["cell.png"] }],
    problems: [], ready: true, expires_words: "23 Dec 2026, 10:00", ...more,
  };
}

test("a file is checked by its kind and size before it is read", () => {
  assert.equal(kindOf("Questions.CSV"), "csv");
  assert.equal(kindOf("pics.zip"), "zip");
  assert.equal(kindOf("notes.txt"), "");
  assert.match(sizeProblem("notes.txt", 10, LIMITS), /is not a CSV file or a zip/);
  assert.match(sizeProblem("q.csv", LIMITS.csv + 1, LIMITS), /A CSV file may be at most 2 MB/);
  assert.match(sizeProblem("p.zip", LIMITS.zip + 1, LIMITS), /A zip may be at most 20 MB/);
  assert.equal(sizeProblem("empty.csv", 0, LIMITS), "empty.csv is empty.");
  assert.equal(sizeProblem("q.csv", 1000, LIMITS), "");
});

test("a zip's pictures are checked for size from the zip's own directory", () => {
  const zip = fakeZip([{ name: "cell.png", size: 1000 }, { name: "big.jpg", size: 600 * 1024 }, { name: "questions.csv", size: 900 * 1024 }]);
  assert.deepEqual(zipEntries(zip).map((e) => e.name), ["cell.png", "big.jpg", "questions.csv"]);
  const problem = zipProblem("pics.zip", zip, LIMITS);
  assert.match(problem, /each picture may be at most 500 KB: big\.jpg \(600 KB\)/);
  assert.doesNotMatch(problem, /questions\.csv/, "the CSV in a zip of both is not a picture");
  assert.equal(zipProblem("pics.zip", fakeZip([{ name: "cell.png", size: 1000 }]), LIMITS), "");
  assert.equal(zipEntries(new ArrayBuffer(10)), null, "not a zip: the server says why");
});

test("an upload id is made even where randomUUID is not offered", () => {
  const id = uploadId({ getRandomValues: (bytes) => bytes.fill(7) });
  assert.match(id, /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
});

function answering(statuses) {
  const sent = [];
  const fetchImpl = async (url, init) => {
    sent.push({ index: Number(init.headers["X-Chunk-Index"]), bytes: init.body.byteLength, headers: init.headers });
    const status = statuses.length ? statuses.shift() : 200;
    if (status === "network") throw new TypeError("Failed to fetch");
    return { status, json: async () => (status === 200 ? { finished: true, report: { version: 1 } } : { detail: `Refused ${status}` }) };
  };
  return { sent, fetchImpl };
}

test("each piece is sent from the copy in memory, and a failed piece is retried three times", async () => {
  const buffer = new Uint8Array(25).buffer;
  const { sent, fetchImpl } = answering([200, "network", 503, 200, 200]);
  const progress = [];
  const result = await upload({
    buffer, name: "q s.csv", id: "id-1", url: "/up/", token: "t", chunk: 10, digest: "abc",
    fetchImpl, sleep: async () => {}, onProgress: (f) => progress.push(f),
  });
  assert.equal(result.ok, true);
  assert.deepEqual(sent.map((s) => s.index), [0, 1, 1, 1, 2]);
  assert.deepEqual(sent.map((s) => s.bytes), [10, 10, 10, 10, 5]);
  assert.equal(sent[0].headers["X-File-Name"], "q%20s.csv");
  assert.equal(sent[0].headers["X-Chunk-Count"], "3");
  assert.equal(sent[0].headers["X-File-Sha256"], undefined);
  assert.equal(sent[4].headers["X-File-Sha256"], "abc", "the digest goes with the last piece");
  assert.deepEqual(progress, [0.4, 0.8, 1]);
});

test("after three retries the upload stops where it was, to carry on from that piece", async () => {
  const { sent, fetchImpl } = answering([200, 502, 502, 502, 502]);
  const result = await upload({ buffer: new Uint8Array(25).buffer, name: "q.csv", id: "x", url: "/up/", token: "t", chunk: 10, fetchImpl, sleep: async () => {} });
  assert.deepEqual(result, { ok: false, next: 1, status: 502, detail: "Refused 502", retry: true });
  assert.equal(sent.length, 5, "the first piece, then the second four times");
  const again = answering([]);
  const resumed = await upload({ buffer: new Uint8Array(25).buffer, name: "q.csv", id: "x", url: "/up/", token: "t", chunk: 10, from: 1, fetchImpl: again.fetchImpl, sleep: async () => {} });
  assert.equal(resumed.ok, true);
  assert.deepEqual(again.sent.map((s) => s.index), [1, 2]);
});

test("a refusal is not retried", async () => {
  const { sent, fetchImpl } = answering([413]);
  const result = await upload({ buffer: new Uint8Array(5).buffer, name: "q.csv", id: "x", url: "/up/", token: "t", chunk: 10, fetchImpl, sleep: async () => {} });
  assert.equal(result.retry, false);
  assert.equal(sent.length, 1);
  assert.equal(retryable(0), true);
  assert.equal(retryable(429), true);
  assert.equal(retryable(403), false);
});

test("the check shows the counts, the topics and the first rows, escaped, with thumbnails", () => {
  const html = checkHtml(report(), URLS);
  assert.match(html, /<dt>New questions<\/dt><dd>2<\/dd>/);
  assert.match(html, /<dt>Skipped, already in the bank<\/dt><dd>1<\/dd>/);
  assert.match(html, /Import 2 questions/);
  assert.doesNotMatch(html, /data-confirm\s+disabled/);
  assert.match(html, /Which &lt;b&gt;part&lt;\/b&gt;\?/);
  assert.match(html, /src="\/pic\/\?name=cell\.png&amp;v=3"/);
  assert.match(html, /<td>Biology<\/td><td>Cells<\/td><td class="pqi-number">2<\/td>/);
});

test("the check waits while a chosen file is still on its way", () => {
  const html = checkHtml(report(), URLS, { pending: 1 });
  assert.match(html, /Sending 1 more file\. The check is shown when every file is in\./);
  assert.doesNotMatch(html, /data-confirm/);
});

test("import is off while a problem is listed, and each problem says where and how to fix it", () => {
  const problems = [{ row: 24, column: "stem_image_alt", reason: "218 characters, the limit is 200", fix: "Shorten it to 200 characters or fewer.", text: "" }];
  const html = checkHtml(report({ problems, ready: false }), URLS);
  assert.match(html, /data-confirm\s+disabled/);
  assert.match(html, /<strong>Row 24, stem_image_alt:<\/strong> 218 characters, the limit is 200/);
  assert.match(html, /How to fix: Shorten it to 200 characters or fewer\./);
  assert.match(html, /Download problem list \(CSV\)/);
  assert.equal(blockedWords(report({ problems, ready: false })), "Import is off until every problem is fixed.");
  assert.match(blockedWords(report({ new: 0, ready: false })), /already in the bank/);
  assert.match(blockedWords(report({ waiting_for_csv: true, ready: false })), /Add the CSV file/);
});

test("a failed upload offers Retry, and a refused one only Close", () => {
  const failed = localFileHtml({ key: "f1", name: "q.csv", size: 2048, status: "failed", progress: 0.5, detail: "The connection dropped.", tries: 4 });
  assert.match(failed, /data-retry="f1"/);
  assert.match(failed, /It was tried 4 times\./);
  const refused = localFileHtml({ key: "f2", name: "big.zip", size: 1, status: "refused", progress: 0, detail: "Too big." });
  assert.doesNotMatch(refused, /data-retry/);
  assert.match(localFileHtml({ key: "f3", name: "q.csv", size: 1, status: "sending", progress: 0.45 }), /Sending, 45%/);
});

test("the success screen counts what was made and links to it", () => {
  const html = doneHtml({ created: 1, skipped: 2, pictures: 3, files: ["a.csv"], link: "/admin/q/?source_import=4" });
  assert.match(html, /Imported 1 question</);
  assert.match(html, /2 questions skipped, already in the bank/);
  assert.match(html, /3 pictures saved/);
  assert.match(html, /href="\/admin\/q\/\?source_import=4"/);
});

test("undo is asked twice, and refused with its reason once a question was served", () => {
  const item = { id: 7, when: "22 Dec 2026, 10:00", by: "Ada", files: ["a.csv"], created: 3, skipped: 0, pictures: 0, left: 3, undone: false, can_undo: true, why_not: "" };
  assert.match(historyHtml([item]), /data-undo="7"/);
  const asking = historyHtml([item], { asking: 7 });
  assert.match(asking, /Undo this import\?/);
  assert.match(asking, /data-undo-yes="7"/);
  assert.match(asking, /data-undo-no="7"/);
  const served = historyHtml([{ ...item, can_undo: false, why_not: "1 of its questions has been put in a practice paper." }]);
  assert.match(served, /disabled>Undo this import/);
  assert.match(served, /has been put in a practice paper/);
  assert.equal(historyHtml([]), "<p>No imports yet.</p>");
});

function updating(more = {}) {
  return report({
    mode: "update", new: 0, unchanged: 1, pictures: 1,
    updates: [{ row: 3, id: 9, subject: "Biology", stem: "Which <b>part</b>?", parts: [
      { field: "stem_image", label: "Stem picture", old: "abc123", old_alt: "A cell", new: "cell 2.png", new_alt: "A cell", thumb: true },
      { field: "option_a_image", label: "Option A picture", old: "def456", old_alt: "Old words", new: "", new_alt: "New words", thumb: false },
      { field: "option_b_image", label: "Option B picture", old: "", old_alt: "", new: "b.png", new_alt: "A membrane", thumb: true },
    ] }],
    ...more,
  });
}

const UPDATE_URLS = { ...URLS, current: "/picture/KEY/" };

test("an update shows each matched question's picture now beside the new one", () => {
  const html = checkHtml(updating(), UPDATE_URLS);
  assert.match(html, /<strong>Row 3<\/strong>, Biology/);
  assert.match(html, /Which &lt;b&gt;part&lt;\/b&gt;\?/);
  assert.match(html, /<figcaption>Now<\/figcaption><img class="pqi-side-picture" src="\/picture\/abc123\/"/);
  assert.match(html, /<figcaption>New: cell 2\.png<\/figcaption><img class="pqi-side-picture" src="\/pic\/\?name=cell%202\.png&amp;v=3"/);
  assert.match(html, /New: same picture, new description<\/figcaption><img class="pqi-side-picture" src="\/picture\/def456\/"/);
  assert.match(html, /<figcaption>Now<\/figcaption><p class="pqi-none">No picture<\/p>/);
  assert.match(html, /<dt>Questions to update<\/dt><dd>1<\/dd>/);
  assert.match(html, /Update 1 question</);
  assert.match(html, /Every question is updated, or none is\./);
  assert.doesNotMatch(html, /data-confirm\s+disabled/);
  assert.doesNotMatch(html, /New questions/);
});

test("update is off while a problem is listed, or when no row changes anything", () => {
  const problems = [{ row: 4, column: "stem", reason: "matches no question in Biology", fix: "", text: "" }];
  assert.match(checkHtml(updating({ problems, ready: false }), UPDATE_URLS), /data-confirm\s+disabled/);
  assert.equal(blockedWords(updating({ problems })), "Update is off until every problem is fixed.");
  assert.match(blockedWords(updating({ updates: [] })), /nothing to update/);
});

test("an update's success screen and its history say what changed, and how undo puts it back", () => {
  const done = doneHtml({ kind: "update", updated: 2, pictures: 1, files: ["p.zip"], link: "/admin/q/?id__in=1,2" });
  assert.match(done, /Updated 2 questions</);
  assert.match(done, /1 new picture saved/);
  assert.doesNotMatch(doneHtml({ kind: "update", updated: 1, pictures: 0, files: ["q.csv"], link: "/" }), /picture/);
  const item = { id: 8, kind: "update", when: "22 Dec 2026, 10:00", by: "Ada", files: ["p.csv"], created: 0, updated: 2, skipped: 0,
    pictures: 1, left: 2, undone: false, can_undo: true, why_not: "" };
  assert.match(historyHtml([item]), /Updated 2 questions, 1 new picture saved\./);
  const asking = historyHtml([item], { asking: 8 });
  assert.match(asking, /This puts back what it changed on 2 questions\./);
  assert.doesNotMatch(asking, /deletes/);
});

// -- maths (docs/maths.md) -------------------------------------------------------------

const mathsRows = (maths, more = {}) => report({
  peek: [{ row: 2, state: "new", subject: "Physics", topic: "Motion", stem: "Find \\(\\frac{1}{2}mv^2\\)", options: ["\\(x^2\\)", "$5", "c", "d"],
    explanation: "\\[E = \\frac{1}{2}mv^2\\]", answer: "A", status: "draft", pictures: {}, thumbs: [] }],
  maths, ...more,
});

test("the rows are drawn as they will show, and import waits for the maths to be checked", () => {
  const maths = [{ row: 2, column: "stem", text: "Find \\(\\frac{1}{2}mv^2\\)" }];
  useDrawing(null);
  const waiting = checkHtml(mathsRows(maths), URLS);
  assert.match(waiting, /data-confirm\s+disabled/);
  assert.match(waiting, /Checking the maths\./);
  assert.match(checkHtml(mathsRows(maths), URLS, { mathsFailed: true }), /The maths could not be checked/);
  useDrawing(drawing());
  const drawn = checkHtml(mathsRows(maths), URLS);
  assert.doesNotMatch(drawn, /data-confirm\s+disabled/);
  assert.match(drawn, /class="katex"/);
  assert.match(drawn, /class="maths maths-display"/, "the explanation is shown");
  assert.match(drawn, /<td>\$5<\/td>/, "a $ is a $");
});

test("a formula that will not draw is a problem by row and column, and Import stays off", () => {
  useDrawing(drawing());
  const maths = [
    { row: 4, column: "option_b", text: "\\(\\frac{1}{\\)" },
    { row: 3, column: "stem", text: "Cost \\(x^2" },
  ];
  const checked = mathsCheck(mathsRows(maths));
  assert.deepEqual(checked.problems.map((p) => [p.row, p.column]), [[4, "option_b"], [3, "stem"]]);
  assert.match(checked.problems[1].reason, /with no \\\) after it/);
  const html = checkHtml(mathsRows(maths, { problems: [{ row: null, column: "", reason: "A zip problem.", fix: "" }], ready: false }), URLS);
  assert.match(html, /data-confirm\s+disabled/);
  assert.match(html, /<dt>Problems<\/dt><dd>3<\/dd>/);
  assert.ok(html.indexOf("A zip problem.") < html.indexOf("Row 3, stem") && html.indexOf("Row 3, stem") < html.indexOf("Row 4, option_b"));
  const csv = decodeURIComponent(problemsCsv(checked.problems).split(",").slice(1).join(","));
  assert.match(csv, /"row","column","problem","how to fix it"/);
  assert.match(csv, /"4","option_b",/);
  assert.match(html, /href="data:text\/csv/, "the server's list has no maths problems, so the page makes it");
});

test("a long file's rows are drawn a screenful at a time", () => {
  useDrawing(drawing());
  const row = report().peek[0];
  const many = report({ peek: Array.from({ length: ROWS_SHOWN + 5 }, (_, i) => ({ ...row, row: i + 2 })) });
  const first = checkHtml(many, URLS);
  assert.equal(first.match(/class="pqi-row-new"/g).length, ROWS_SHOWN);
  assert.match(first, /5 more rows\. <button type="button" class="pqi-button" data-more>Show 5 more/);
  assert.equal(checkHtml(many, URLS, { rows: ROWS_SHOWN * 2 }).match(/class="pqi-row-new"/g).length, ROWS_SHOWN + 5);
});

test("an update shows changed words now beside the new ones, drawn, the right answer marked", () => {
  useDrawing(drawing());
  const html = checkHtml(updating({ updates: [{ row: 2, id: 9, subject: "Physics", stem: "Old \\(x^2\\)", parts: [
    { field: "stem", label: "Question", text: true, old: "Old \\(x^2\\)", new: "New \\(x^3\\) <i>", right: false },
    { field: "option_b", label: "Option B", text: true, old: "4", new: "\\(\\sqrt{16}\\)", right: true },
  ] }] }), UPDATE_URLS);
  assert.match(html, /<h4>Question<\/h4>/);
  assert.match(html, /<h4>Option B \(the right answer\)<\/h4>/);
  assert.match(html, /<figcaption>Now<\/figcaption>\s*<div class="pqi-words">4<\/div>/);
  assert.match(html, /class="katex"/);
  assert.match(html, /&lt;i&gt;/);
});
