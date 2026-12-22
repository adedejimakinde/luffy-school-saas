/**
 * Choose the questions, `/tests/choose/#<test id>`: at random from the whole bank, by topic,
 * or by hand. (docs/cbt.md, "Tests"; the server's rules are `cbt/choosing.py`.)
 *
 * Pure: the screen and the running count as functions of what the school sent and of the
 * page's working copy (`draftOf()`), which the teacher changes until they save it. Only the
 * test's own teacher and the principal are ever sent a choice, so a question here is
 * theirs to read.
 */

import { esc } from "../web/html.js";
import { mathsHtml } from "../web/maths.js";

const LETTERS = "ABCDE";
const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
const note = (n) => (n ? `<p class="note" role="alert">${esc(n)}</p>` : "");
const done = (text) => (text ? `<p class="done" role="status">${esc(text)}</p>` : "");

/** The page's working copy of the school's answer: what the teacher is changing. */
export function draftOf(choice) {
  const counts = {};
  for (const c of choice.topic_counts || []) counts[c.topic] = c.count;
  return {
    selection: choice.selection,
    rest_from: choice.rest_from,
    picked: (choice.picked || []).map((p) => ({ ...p })),
    counts,
  };
}

/** Does this way draw from topics: by topic, or by hand with the rest from topics? */
export const usesTopics = (draft) => draft.selection === "topics" || (draft.selection === "hand" && draft.rest_from === "topics");

const counted = (draft) => (usesTopics(draft) ? Object.values(draft.counts).reduce((sum, n) => sum + (Number(n) || 0), 0) : 0);

/** What the page sends: only what the chosen way uses. */
export function choiceFrom(draft) {
  const hand = draft.selection === "hand";
  return {
    selection: draft.selection,
    rest_from: hand ? draft.rest_from : "bank",
    picked: hand ? draft.picked.map((p) => ({ id: p.id, version: p.version })) : [],
    topic_counts: usesTopics(draft)
      ? Object.entries(draft.counts)
          .filter(([, n]) => Number(n) > 0)
          .map(([topic, count]) => ({ topic, count: Number(count) }))
      : [],
  };
}

/** The running count, in a sentence. */
export function tally(draft, count) {
  if (draft.selection === "random") return `${plural(count, "question")} at random from the whole bank.`;
  const topics = counted(draft);
  if (draft.selection === "topics") {
    const gap = count - topics;
    return `${topics} of ${count} chosen from topics.${gap > 0 ? ` ${gap} more to choose.` : gap < 0 ? ` ${-gap} too many.` : ""}`;
  }
  const ticked = draft.picked.length;
  if (ticked > count) return `${ticked} ticked: ${ticked - count} more than this test has.`;
  if (draft.rest_from === "topics") return `${ticked} ticked and ${topics} from topics: ${ticked + topics} of ${count}.`;
  const rest = count - ticked;
  return rest ? `${ticked} of ${count} ticked, ${rest} more at random from the bank.` : `All ${count} ticked.`;
}

/** A question ticked and then tick or untick it. Pure: a new working copy. */
export function ticked(draft, question, on) {
  const others = draft.picked.filter((p) => p.id !== question.id);
  if (!on) return { ...draft, picked: others };
  const pick = { id: question.id, version: question.version, current_version: question.version, stem: question.stem, topic: question.topic, marks: question.marks, retired: false, edited: false };
  return { ...draft, picked: [...others, pick] };
}

/** Keep a ticked question's new version, after it was edited. */
export function keepNew(draft, id) {
  return { ...draft, picked: draft.picked.map((p) => (p.id === id ? { ...p, version: p.current_version, edited: false } : p)) };
}

function way(draft, value, label, hint) {
  return (
    `<label class="choice"><input type="radio" name="selection" value="${value}" data-action="selection"${draft.selection === value ? " checked" : ""}> ` +
    `<span>${label}<span class="hint">${hint}</span></span></label>`
  );
}

/** One number box per topic, "No topic" included; a counted topic with nothing left in use still shows, at 0 in use. */
function topicCounts(topics, counts, legend) {
  const rows = [...topics];
  for (const topic of Object.keys(counts)) {
    if (!rows.some((t) => t.topic === topic)) rows.push({ topic, label: topic || "No topic", in_use: 0 });
  }
  if (!rows.length) return '<p class="blank">The bank has no question in use.</p>';
  return [
    `<fieldset class="topic-counts"><legend>${legend}</legend>`,
    rows
      .map(
        (t, i) =>
          `<div class="topic-count"><label for="topic-${i}">${esc(t.label)} <span class="hint">${plural(t.in_use, "question")} in use</span></label>` +
          `<input id="topic-${i}" type="number" min="0" max="${esc(t.in_use)}" inputmode="numeric" value="${esc(counts[t.topic] || 0)}" data-action="topic-count" data-topic="${esc(t.topic)}"></div>`,
      )
      .join(""),
    "</fieldset>",
  ].join("");
}

/** The ticked questions: any retired or edited since named first, then the rest, folded. */
export function tickedBlock(draft) {
  if (!draft.picked.length) return '<p class="hint">No question ticked yet.</p>';
  const row = (p) => {
    const said = p.retired ? "Retired since you ticked it." : p.edited ? "Edited since you ticked it." : "";
    return [
      `<li data-picked="${esc(p.id)}"><span class="stem">${mathsHtml(p.stem, { lines: true })}</span>`,
      said ? ` <span class="note">${said}</span>` : "",
      '<span class="row-actions">',
      p.edited && !p.retired ? `<button type="button" class="again" data-action="keep-new" data-id="${esc(p.id)}">Keep the new version</button>` : "",
      `<button type="button" class="again" data-action="untick" data-id="${esc(p.id)}">Untick</button>`,
      "</span></li>",
    ].join("");
  };
  const flagged = draft.picked.filter((p) => p.retired || p.edited);
  const fine = draft.picked.filter((p) => !p.retired && !p.edited);
  return [
    flagged.length ? `<ol class="ticked flagged">${flagged.map(row).join("")}</ol>` : "",
    fine.length ? `<details><summary>The ${plural(fine.length, "question")} ticked</summary><ol class="ticked">${fine.map(row).join("")}</ol></details>` : "",
  ].join("");
}

function find(topics, { text = "", topic = "*" } = {}) {
  return [
    '<form data-form="find" class="find" role="search">',
    '<label for="find-text">Search the questions</label>',
    `<input id="find-text" name="text" type="search" maxlength="100" value="${esc(text)}">`,
    '<label for="find-topic">Topic</label>',
    `<select id="find-topic" name="topic"><option value="*">Every topic</option>${topics
      .map((t) => `<option value="=${esc(t.topic)}"${topic === `=${t.topic}` ? " selected" : ""}>${esc(t.label)} (${esc(t.in_use)})</option>`)
      .join("")}</select>`,
    '<div class="actions"><button type="submit">Search</button></div>',
    "</form>",
  ].join("");
}

function bankRow(q, on) {
  const topic = q.topic ? esc(q.topic) : "No topic";
  // The answer by its words, and by its picture's description when it has one.
  const alt = (q.option_image_alts || [])[q.correct_index] || "";
  const words = q.options[q.correct_index] || "";
  const said = alt ? `${words ? `${mathsHtml(words)}, with ` : ""}the picture \u201c${esc(alt)}\u201d` : mathsHtml(words);
  const answer = q.options[q.correct_index] === undefined ? "" : ` Answer ${LETTERS[q.correct_index]}: ${said}.`;
  return [
    `<li class="pick" data-question="${esc(q.id)}"><label class="choice">`,
    `<input type="checkbox" data-action="tick" value="${esc(q.id)}" data-version="${esc(q.version)}"${on ? " checked" : ""}> `,
    `<span class="what"><span class="stem">${mathsHtml(q.stem, { lines: true })}</span>`,
    `<span class="who">${topic}. ${plural(q.marks, "mark")}.${answer}${q.has_picture ? " With a picture." : ""}</span></span>`,
    "</label></li>",
  ].join("");
}

function bankList(page, draft, searched) {
  if (!page) return '<p class="hint">Loading the bank&hellip;</p>';
  const on = new Set(draft.picked.map((p) => p.id));
  const pager =
    page.pages > 1
      ? `<nav class="pager" aria-label="Pages of the bank">${page.page > 1 ? `<button type="button" data-action="page" data-page="${page.page - 1}">Previous page</button>` : ""}` +
        `<span>Page ${page.page} of ${page.pages}</span>${page.page < page.pages ? `<button type="button" data-action="page" data-page="${page.page + 1}">Next page</button>` : ""}</nav>`
      : "";
  return [
    `<p class="hint">${searched.text || (searched.topic && searched.topic !== "*") ? "Found " : ""}${plural(page.total, "question")} in use.</p>`,
    page.questions.length
      ? `<ol class="picks" start="${(page.page - 1) * 20 + 1}">${page.questions.map((q) => bankRow(q, on.has(q.id))).join("")}</ol>`
      : '<p class="blank">No question in use matches.</p>',
    pager,
  ].join("");
}

/** The screen. `state` is `{ choice, draft, page, find, detail, done }`. */
export function chooseView({ choice, draft, page = null, find: searched = {}, detail = "", done: said = "" }) {
  const count = choice.question_count;
  const back = `<a class="btn" href="../#test/${esc(choice.test_id)}">Back to the test</a>`;
  const head = [
    '<section class="state state-choose" data-state="choose">',
    `<p><a href="../#test/${esc(choice.test_id)}">${esc(choice.title)}</a></p>`,
    "<h1>Choose the questions</h1>",
  ];
  if (!choice.may_choose) {
    return [...head, `<p>${esc(choice.summary)}</p>`, '<p class="hint">It has been sent for approval. Withdraw it from approval to change how its questions are chosen.</p>', `<div class="actions">${back}</div>`, "</section>"].join("");
  }
  const hand = draft.selection === "hand";
  return [
    ...head,
    `<p class="hint">${plural(count, "question")}. Nothing is drawn until you send the test for approval, and you can change this until then.</p>`,
    done(said),
    '<fieldset class="ways"><legend>How the questions are chosen</legend>',
    way(draft, "random", "At random from the whole bank", "A fresh draw each time it is sent."),
    way(draft, "topics", "By topic", "Say how many come from each topic, drawn at random within it."),
    way(draft, "hand", "By hand", "Tick the questions you want on the paper. The rest are drawn at random."),
    "</fieldset>",
    draft.selection === "topics" ? topicCounts(choice.topics, draft.counts, "How many from each topic") : "",
    hand ? '<h2>Tick questions</h2><div class="ticked-block" data-ticked>' + tickedBlock(draft) + "</div>" : "",
    hand ? find(choice.topics, searched) : "",
    hand ? bankList(page, draft, searched) : "",
    hand
      ? [
          '<fieldset class="ways"><legend>The questions you do not tick come from</legend>',
          `<label class="choice"><input type="radio" name="rest_from" value="bank" data-action="rest-from"${draft.rest_from !== "topics" ? " checked" : ""}> <span>The whole bank, at random</span></label>`,
          `<label class="choice"><input type="radio" name="rest_from" value="topics" data-action="rest-from"${draft.rest_from === "topics" ? " checked" : ""}> <span>The topics I choose, at random within each</span></label>`,
          "</fieldset>",
          draft.rest_from === "topics" ? topicCounts(choice.topics, draft.counts, "How many from each topic, besides the ticked") : "",
        ].join("")
      : "",
    `<p class="tally" role="status" data-tally>${esc(tally(draft, count))}</p>`,
    note(detail),
    `<div class="actions"><button type="button" class="submit" data-action="save-choice">Save the choice</button>${back}</div>`,
    "</section>",
  ].join("");
}

// -- refusals --

export function notYours({ detail = "" } = {}) {
  return [
    '<section class="state state-refused" role="alert">',
    "<h1>This page is not yours</h1>",
    `<p>${esc(detail) || "A test's questions are chosen by its teacher and the principal."}</p>`,
    '<p><a href="../">Tests</a></p>',
    "</section>",
  ].join("");
}

export function wrongHost() {
  return '<section class="state state-refused" role="alert"><h1>This is not a school&#39;s address</h1><p>Open this page from your school&#39;s own address.</p></section>';
}

export function signedOut({ portal = "", expired = false } = {}) {
  const link = portal ? `<a href="//${esc(portal)}/staff-sign-in/">Sign in</a>` : "Sign in";
  return `<section class="state state-refused" role="alert"><h1>${expired ? "Your session has ended" : "You are signed out"}</h1><p>${link} again to carry on.</p></section>`;
}

export function broken() {
  return '<section class="state state-refused" role="alert"><h1>Something went wrong</h1><p>The page could not load. Try again in a moment.</p></section>';
}
