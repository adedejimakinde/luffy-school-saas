/**
 * The free CBT practice on www.classnode.co (`docs/cbt-practice.md`): the sums, the screens,
 * and the page driven against a fake site that answers as `practice/views.py` does.
 *
 * What is held here: the score per subject (out of 100) and in total (out of 400 for a
 * full mock), the timer's end submitting the test, answers kept in the browser through a
 * lost network and a reload, and that the only thing ever sent is a count with no answer,
 * score or person in it. The pages, the paper's selection and the counts' table are
 * `practice/tests/`; the real browser at 320px is `tests/ui/cbt_practice.test.js`.
 */

import { test } from "node:test";
import assert from "node:assert/strict";

import { copyText, itemsOf, outcome, score, sectionStarts, timeUsed, usedMs } from "../../static/practice/paper.js";
import * as ready from "../../static/practice/ready.js";
import * as states from "../../static/practice/states.js";
import { memoryStorage } from "../../static/practice/store.js";
import { mount, MOCK_CHOICES } from "../../static/practice/app.js";
import * as sitStates from "../../static/sit/states.js";
import * as screen from "../../static/sit/screen.js";
import { fakeRoot } from "./fake_dom.js";

const DASHES = /[\u2013\u2014]/;

/** A section of `n` questions whose answer is option `answer` (its own letter index). */
function section(subject, name, n, answer = 2, start = 1) {
  return {
    subject,
    name,
    items: Array.from({ length: n }, (_, i) => ({
      id: start + i,
      topic: `${name} topic`,
      stem: `${name} question ${i + 1}`,
      options: [3, 1, 0, 2].map((index) => ({ index, text: `Option ${"ABCD"[index]} of ${i + 1}` })),
      answer,
      explanation: `Because ${"ABCD"[answer]}.`,
    })),
  };
}

function mockPaper() {
  return {
    mode: "mock",
    sections: [
      section("use-of-english", "Use of English", 60, 2, 1),
      section("physics", "Physics", 40, 0, 101),
      section("chemistry", "Chemistry", 40, 1, 201),
      section("biology", "Biology", 40, 3, 301),
    ],
    seconds: 7200,
  };
}

const subjectPaper = (n = 40) => ({ mode: "subject", sections: [section("biology", "Biology", n, 2, 1)], seconds: n * 40 });

/** Answer the first `right` questions of a section correctly and the next `wrong` wrongly. */
function answer(answers, sec, right, wrong = 0) {
  sec.items.slice(0, right).forEach((it) => (answers[String(it.id)] = it.answer));
  sec.items.slice(right, right + wrong).forEach((it) => (answers[String(it.id)] = (it.answer + 1) % 4));
  return answers;
}

// -- the sums ----------------------------------------------------------------------------

test("each subject is scored out of 100 and a mock's total is out of 400", () => {
  const paper = mockPaper();
  const answers = {};
  answer(answers, paper.sections[0], 45, 10); // 45 of 60: 75
  answer(answers, paper.sections[1], 30, 5); // 30 of 40: 75
  answer(answers, paper.sections[2], 20); // 20 of 40: 50
  answer(answers, paper.sections[3], 39, 1); // 39 of 40: 97.5, rounded to 98
  const result = score(paper, answers);
  assert.deepEqual(result.subjects.map((s) => [s.name, s.correct, s.questions, s.score]), [
    ["Use of English", 45, 60, 75],
    ["Physics", 30, 40, 75],
    ["Chemistry", 20, 40, 50],
    ["Biology", 39, 40, 98],
  ]);
  assert.equal(result.total, 298);
  assert.equal(result.outOf, 400);
  assert.equal(result.correct, 134);
  assert.equal(result.questions, 180);
});

test("a blank is not right, every option is compared by its own letter, and nothing answered is nought", () => {
  const paper = subjectPaper(3);
  const [a, b, c] = paper.sections[0].items;
  const answers = { [a.id]: 2, [b.id]: 0 };
  assert.equal(outcome(a, answers), "right");
  assert.equal(outcome(b, answers), "wrong");
  assert.equal(outcome(c, answers), "blank");
  assert.equal(score(paper, answers).subjects[0].score, 33);
  assert.equal(score(paper, {}).total, 0);
  assert.equal(score(paper, {}).outOf, 100);
  assert.equal(score(paper, { [a.id]: 2, [b.id]: 2, [c.id]: 2 }).subjects[0].score, 100);
});

test("a full mock is English then the three, numbered within each subject", () => {
  const paper = mockPaper();
  const items = itemsOf(paper);
  assert.equal(items.length, 180);
  assert.deepEqual(sectionStarts(paper), [0, 60, 100, 140]);
  assert.deepEqual([items[0].number, items[59].number, items[60].number, items[60].of, items[179].number], [1, 60, 1, 40, 40]);
  assert.equal(items[60].section, 1);
});

test("the time used never passes the time allowed", () => {
  const attempt = { paper: subjectPaper(), startedAt: 1_000_000, deadline: 1_000_000 + 1600_000, finishedAt: 1_000_000 + 1112_000 };
  assert.equal(usedMs(attempt), 1112_000);
  assert.equal(timeUsed(attempt), "18:32 of 26:40");
  assert.equal(timeUsed({ ...attempt, finishedAt: attempt.deadline + 60_000 }), "26:40 of 26:40");
  const mock = { paper: mockPaper(), startedAt: 0, deadline: 7200_000, finishedAt: 4_000_000 };
  assert.equal(timeUsed(mock), "1:06:40 of 2:00:00");
});

test("the copied result says each score, the total, the time and www.classnode.co, and no dash", () => {
  const paper = mockPaper();
  const answers = answer({}, paper.sections[0], 60);
  const text = copyText({ paper, answers, startedAt: 0, deadline: 7200_000, finishedAt: 3600_000 });
  assert.match(text, /^My JAMB-style CBT practice result on Classnode\n/);
  assert.match(text, /\nUse of English: 100\/100 \(60 of 60 correct\)\n/);
  assert.match(text, /\nBiology: 0\/100 \(0 of 40 correct\)\n/);
  assert.match(text, /\nTotal: 100\/400\n/);
  assert.match(text, /\nTime used: 1:00:00 of 2:00:00\n/);
  assert.match(text, /www\.classnode\.co\/tools\/cbt-practice\/$/);
  assert.doesNotMatch(text, DASHES);
  const one = copyText({ paper: subjectPaper(), answers: {}, startedAt: 0, deadline: 1600_000, finishedAt: 60_000 });
  assert.doesNotMatch(one, /Total/);
});

// -- the screens ---------------------------------------------------------------------------

test("the exam screen is the school's: its timer, grid, flag, calculator and submit question", () => {
  const paper = mockPaper();
  const items = itemsOf(paper);
  const html = states.exam({
    title: "Full UTME mock", sections: paper.sections, items, answers: { 1: 2 }, flags: [2], current: 1, leftMs: 3600_000,
    online: true, calcOpen: true, calc: { shown: "12" }, asking: true, closed: false, timeUp: false,
  });
  assert.match(html, /class="sit-timer"[^>]*data-timer>.*1:00:00/);
  assert.match(html, /class="sit-flag on"[^>]*data-action="flag" aria-pressed="true">Flagged for review</);
  assert.match(html, /class="sit-grid"/);
  assert.match(html, /class="card sit-calc" role="dialog"/);
  assert.match(html, /class="sit-strip"/);
  assert.match(html, /class="sit-bar"/);
  assert.match(html, /role="alertdialog"/);
  assert.match(html, /data-action="prev"/);
  assert.match(html, /data-action="next"/);
  // The grid shows one subject at a time: English's 60 tiles, twice (the side grid and the phone's strip).
  assert.equal((html.match(/class="tile[^"]*"/g) || []).length, 120);
  assert.equal((html.match(/data-action="section"/g) || []).length, 4);
  assert.ok(html.includes(screen.legend()), "the legend is the school's");
  assert.ok(html.includes(screen.timer(3600_000)), "the timer is the school's");
  assert.equal(sitStates.timer, screen.timer, "and /sit/ draws the same one");
});

test("a question is drawn as text, never as markup", () => {
  const paper = subjectPaper(1);
  paper.sections[0].items[0].stem = '<img src=x onerror="alert(1)">';
  paper.sections[0].items[0].options[0].text = "<b>bold</b>";
  const html = states.exam({
    title: "Biology practice", sections: paper.sections, items: itemsOf(paper), answers: {}, flags: [], current: 0,
    leftMs: 60_000, online: false, calcOpen: false, calc: { shown: "0" }, asking: false, closed: false, timeUp: false,
  });
  assert.doesNotMatch(html, /<img|<b>/);
  assert.match(html, /&lt;img/);
  assert.ok(html.includes(states.TEXT.OFFLINE));
  assert.ok(html.includes(states.TEXT.WARN));
});

test("the result shows the scores, the time, Copy result, the call to action and every question explained", () => {
  const paper = mockPaper();
  const answers = answer({}, paper.sections[1], 40);
  const attempt = { paper, answers, startedAt: 0, deadline: 7200_000, finishedAt: 7200_000, byClock: true };
  const html = states.results({ attempt, cta: "Want this for your SSS 3 class?", ctaHref: "/cbt-software-for-schools/" });
  assert.match(html, /Time is up/);
  assert.match(html, /<th scope="row">Physics<\/th><td>40 of 40<\/td><td><strong>100<\/strong>\/100/);
  assert.match(html, /<tfoot><tr><th scope="row">Total<\/th><td>40 of 180<\/td><td><strong>100<\/strong>\/400/);
  assert.match(html, /Time used: <strong>2:00:00 of 2:00:00<\/strong>/);
  assert.match(html, /data-action="copy">Copy result</);
  assert.match(html, /href="\/cbt-software-for-schools\/"/);
  assert.equal((html.match(/class="card practice-review-item"/g) || []).length, 180);
  assert.equal((html.match(/\(correct answer\)/g) || []).length + (html.match(/\(correct answer, your answer\)/g) || []).length, 180);
  assert.match(html, /<strong>Answer: [A-D]\.<\/strong> Because/);
  const wrongOnly = states.results({ attempt, cta: "", ctaHref: "/", onlyWrong: true });
  assert.equal((wrongOnly.match(/class="card practice-review-item"/g) || []).length, 140);
  assert.match(wrongOnly, /Every question in this subject was right/);
});

test("the answer's letter is where it was drawn, whatever its own letter", () => {
  const paper = subjectPaper(1);
  // Drawn order is D, B, A, C; the answer is its own C (2), drawn fourth.
  const html = states.results({ attempt: { paper, answers: { 1: 3 }, startedAt: 0, deadline: 40_000, finishedAt: 10_000 }, cta: "", ctaHref: "/" });
  assert.match(html, /<strong>Answer: D\.<\/strong>/);
  assert.match(html, /Option D of 1 <strong class="practice-mark">\(your answer\)<\/strong>/);
  assert.match(html, /Option C of 1 <strong class="practice-mark">\(correct answer\)<\/strong>/);
});

test("no screen has a dash", () => {
  const paper = mockPaper();
  const attempt = { paper, answers: {}, startedAt: 0, deadline: 7200_000, finishedAt: 10 };
  for (const html of [
    ready.ready({ name: "Biology", questions: 40, duration: "26 minutes 40 seconds" }),
    ready.readyMock({ options: [{ slug: "physics", name: "Physics" }] }),
    ready.broken(ready.TEXT.NO_EXAM),
    states.results({ attempt, cta: "x", ctaHref: "/" }),
    ...Object.values(states.TEXT),
    ...Object.values(ready.TEXT),
  ]) assert.doesNotMatch(html, DASHES);
});

// -- the page, against a fake site ------------------------------------------------------------

/** The site: the paper route and the count route, and a switch for the network. */
function fakeSite(paper) {
  const site = { online: true, counts: [], papers: 0, requests: [] };
  site.fetch = async (url, init = {}) => {
    site.requests.push({ url, init });
    if (!site.online) throw new TypeError("Failed to fetch");
    if (url.startsWith("/tools/cbt-practice/paper/")) {
      site.papers += 1;
      return { status: 200, json: async () => structuredClone(paper) };
    }
    if (url === "/tools/cbt-practice/count/") {
      site.counts.push(JSON.parse(init.body));
      return { status: 204, json: async () => ({}) };
    }
    return { status: 404, json: async () => ({}) };
  };
  return site;
}

function page({ mode = "subject", site, storage = memoryStorage(), clock = { t: 1_000_000 }, ticks = [] } = {}) {
  const dataset = mode === "mock"
    ? { mode: "mock", paper: "/tools/cbt-practice/paper/", count: "/tools/cbt-practice/count/", english: "use-of-english", englishName: "Use of English",
        options: JSON.stringify([["physics", "Physics"], ["chemistry", "Chemistry"], ["biology", "Biology"], ["economics", "Economics"]].map(([slug, name]) => ({ slug, name }))),
        cta: "Want this for your SSS 3 class?", ctaHref: "/cbt-software-for-schools/" }
    : { mode: "subject", subject: "biology", name: "Biology", questions: "40", duration: "26 minutes 40 seconds",
        paper: "/tools/cbt-practice/paper/", count: "/tools/cbt-practice/count/", cta: "Want this for your SSS 3 class?", ctaHref: "/cbt-software-for-schools/" };
  const root = fakeRoot(dataset);
  const app = mount(root, {
    fetchImpl: site.fetch,
    storage,
    now: () => clock.t,
    setTicker: (fn) => (ticks.push(fn), ticks.length),
    clearTicker: () => {},
    win: null,
    doc: null,
    onLine: () => site.online,
    clipboard: { writeText: async (text) => (site.copied = text) },
    loadExam: () => import("../../static/practice/exam.js"),
  });
  return { root, app, storage, clock, ticks };
}

const settle = () => new Promise((done) => setTimeout(done, 0));

test("Start loads the paper once and opens the exam; a choice is kept in the browser at once", async () => {
  const site = fakeSite(subjectPaper());
  const { root, app, storage } = page({ site });
  await app.ready;
  assert.match(root.innerHTML, /data-state="ready"/);
  assert.match(root.innerHTML, /Biology practice test/);
  await root.click({ "data-action": "start" });
  assert.equal(site.papers, 1);
  assert.match(site.requests[0].url, /\?mode=subject&subjects=biology$/);
  assert.equal(site.requests[0].init.credentials, "omit");
  assert.match(root.innerHTML, /data-state="exam"/);
  assert.match(root.innerHTML, /26:40/);
  await root.click({ "data-action": "choose", "data-option": "2" });
  const kept = JSON.parse(storage.getItem("cbt-practice:subject:biology"));
  assert.deepEqual(kept.answers, { 1: 2 });
  assert.match(root.innerHTML, /Answer kept/);
});

test("the network drops mid-test: answering, flagging, moving and submitting all go on, and nothing is lost", async () => {
  const site = fakeSite(subjectPaper());
  const { root, app, storage } = page({ site });
  await app.ready;
  await root.click({ "data-action": "start" });
  await settle();
  site.online = false;
  app.exam().setOnline(false);
  assert.ok(root.innerHTML.includes(states.TEXT.OFFLINE));
  const before = site.requests.length;
  for (let i = 0; i < 10; i += 1) {
    await root.click({ "data-action": "choose", "data-option": String(i < 7 ? 2 : 0) });
    await root.click({ "data-action": "next" });
  }
  await root.click({ "data-action": "flag" });
  await root.click({ "data-action": "go", "data-index": "0" });
  const kept = JSON.parse(storage.getItem("cbt-practice:subject:biology"));
  assert.equal(Object.keys(kept.answers).length, 10);
  assert.deepEqual(kept.flags, [11]);
  assert.equal(kept.current, 0);
  assert.equal(site.requests.length, before, "answering asks the network nothing");
  await root.click({ "data-action": "ask-submit" });
  await root.click({ "data-action": "submit" });
  assert.match(root.innerHTML, /data-state="results"/);
  assert.match(root.innerHTML, /<strong>18<\/strong>\/100/); // 7 of 40
  // The finished count waits in the browser, and goes when the network is back.
  assert.equal(site.counts.filter((c) => c.event === "finished").length, 0);
  assert.equal(app.store.counts().length, 1);
  site.online = true;
  await app.sendCounts();
  assert.deepEqual(site.counts.map((c) => c.event), ["started", "finished"]);
  assert.equal(app.store.counts().length, 0);
});

test("a reload carries on with the answers, the flags and the clock where they were, with no network at all", async () => {
  const site = fakeSite(subjectPaper());
  const storage = memoryStorage();
  const clock = { t: 5_000_000 };
  const first = page({ site, storage, clock });
  await first.app.ready;
  await first.root.click({ "data-action": "start" });
  await first.root.click({ "data-action": "choose", "data-option": "2" });
  await first.root.click({ "data-action": "flag" });
  await first.root.click({ "data-action": "next" });
  clock.t += 600_000; // ten minutes later
  site.online = false;
  const second = page({ site, storage, clock });
  await second.app.ready;
  assert.match(second.root.innerHTML, /data-state="exam"/);
  assert.match(second.root.innerHTML, /16:40/);
  assert.match(second.root.innerHTML, /Question 2 of 40/);
  const kept = JSON.parse(storage.getItem("cbt-practice:subject:biology"));
  assert.deepEqual(kept.answers, { 1: 2 });
  assert.deepEqual(kept.flags, [1]);
  assert.equal(site.papers, 1, "the paper is never asked for again");
});

test("at 00:00 the test submits itself, with no question asked, and answers are refused after", async () => {
  const site = fakeSite(subjectPaper());
  const ticks = [];
  const clock = { t: 0 };
  const { root, app } = page({ site, clock, ticks });
  await app.ready;
  await root.click({ "data-action": "start" });
  await root.click({ "data-action": "choose", "data-option": "2" });
  clock.t = 1600_000 - 4 * 60_000;
  ticks.at(-1)();
  assert.ok(root.innerHTML.includes(states.TEXT.WARN));
  clock.t = 1600_000;
  ticks.at(-1)();
  assert.match(root.innerHTML, /data-state="results"/);
  assert.match(root.innerHTML, /Time is up. Here is your result./);
  assert.match(root.innerHTML, /Time used: <strong>26:40 of 26:40<\/strong>/);
  assert.equal(app.exam().state().step, "results");
  await settle();
  assert.deepEqual(site.counts.map((c) => c.event), ["started", "finished"]);
});

test("a test whose time ran out while the page was closed submits when it is opened", async () => {
  const site = fakeSite(subjectPaper());
  const storage = memoryStorage();
  const clock = { t: 0 };
  const first = page({ site, storage, clock });
  await first.app.ready;
  await first.root.click({ "data-action": "start" });
  await first.root.click({ "data-action": "choose", "data-option": "2" });
  clock.t = 3_000_000;
  const second = page({ site, storage, clock });
  await second.app.ready;
  assert.match(second.root.innerHTML, /data-state="results"/);
  assert.match(second.root.innerHTML, /<strong>3<\/strong>\/100/); // 1 of 40, rounded
  const kept = JSON.parse(storage.getItem("cbt-practice:subject:biology"));
  assert.equal(kept.finishedAt, kept.deadline);
  assert.equal(kept.byClock, true);
});

test("the only thing sent is a count, with no answer, score, time or person in it", async () => {
  const site = fakeSite(subjectPaper());
  const { root, app } = page({ site });
  await app.ready;
  await root.click({ "data-action": "start" });
  for (let i = 0; i < 40; i += 1) {
    await root.click({ "data-action": "choose", "data-option": "2" });
    await root.click({ "data-action": "next" });
  }
  await root.click({ "data-action": "submit" });
  await root.click({ "data-action": "copy" });
  await settle();
  const posts = site.requests.filter((r) => r.init.method === "POST");
  assert.equal(posts.length, 2);
  for (const post of posts) {
    assert.equal(post.url, "/tools/cbt-practice/count/");
    assert.equal(post.init.credentials, "omit");
    assert.deepEqual(Object.keys(JSON.parse(post.init.body)).sort(), ["event", "mode", "subjects"]);
  }
  assert.deepEqual(site.counts, [
    { event: "started", mode: "subject", subjects: ["biology"] },
    { event: "finished", mode: "subject", subjects: ["biology"] },
  ]);
  const gets = site.requests.filter((r) => r.init.method !== "POST");
  assert.equal(gets.length, 1, "the paper, once");
  assert.match(site.copied, /Biology: 100\/100 \(40 of 40 correct\)/);
  assert.match(root.innerHTML, /Result copied/);
});

test("no network at Start says so, and Start works once it is back", async () => {
  const site = fakeSite(subjectPaper());
  site.online = false;
  const { root, app } = page({ site });
  await app.ready;
  await root.click({ "data-action": "start" });
  assert.ok(root.innerHTML.includes(ready.TEXT.NO_NETWORK));
  assert.match(root.innerHTML, /data-state="ready"/);
  site.online = true;
  await root.click({ "data-action": "start" });
  assert.match(root.innerHTML, /data-state="exam"/);
});

test("a full mock takes English and exactly three more, and its tabs move between subjects", async () => {
  const site = fakeSite(mockPaper());
  const { root, app, storage } = page({ mode: "mock", site });
  await app.ready;
  assert.match(root.innerHTML, /Choose 3 more subjects/);
  assert.match(root.innerHTML, /data-action="start" disabled/);
  for (const slug of ["physics", "chemistry", "biology", "economics"]) {
    await root.change({ "data-action": "pick" }, slug, { checked: true });
  }
  assert.equal(app.state().picked.length, MOCK_CHOICES);
  assert.deepEqual(app.state().picked, ["physics", "chemistry", "biology"]);
  assert.match(root.innerHTML, /value="economics" data-action="pick" disabled/);
  await root.click({ "data-action": "start" });
  assert.match(site.requests[0].url, /\?mode=mock&subjects=use-of-english%2Cphysics%2Cchemistry%2Cbiology$/);
  assert.match(root.innerHTML, /1:59:5\d|2:00:00/);
  assert.match(root.innerHTML, /Use of English: <\/span>|Use of English: Question 1 of 60/);
  await root.click({ "data-action": "section", "data-index": "2" });
  assert.match(root.innerHTML, /Chemistry: Question 1 of 40/);
  assert.equal(JSON.parse(storage.getItem("cbt-practice:mock")).current, 100);
  await root.click({ "data-action": "prev" });
  assert.match(root.innerHTML, /Physics: Question 40 of 40/);
  await root.click({ "data-action": "submit" });
  assert.match(root.innerHTML, /<strong>0<\/strong>\/400/);
  await root.click({ "data-action": "again" });
  assert.match(root.innerHTML, /data-state="ready"/);
  assert.deepEqual(app.state().picked, ["physics", "chemistry", "biology"], "the same three, ready for another go");
  assert.equal(storage.getItem("cbt-practice:mock"), null);
});

test("the keyboard answers, moves and flags as on /sit/", async () => {
  const site = fakeSite(subjectPaper());
  const { root, app, storage } = page({ site });
  await app.ready;
  await root.click({ "data-action": "start" });
  const exam = app.exam();
  exam.onKey({ key: "d" }); // drawn fourth: its own C, the answer
  exam.onKey({ key: "f" });
  exam.onKey({ key: "n" });
  exam.onKey({ key: "a" });
  const kept = JSON.parse(storage.getItem("cbt-practice:subject:biology"));
  assert.deepEqual(kept.answers, { 1: 2, 2: 3 });
  assert.deepEqual(kept.flags, [1]);
  assert.equal(kept.current, 1);
  assert.match(root.innerHTML, /Question 2 of 40/);
});

test("a browser that refuses storage still runs the test to the end", async () => {
  const site = fakeSite(subjectPaper(2));
  const refusing = { getItem: () => { throw new Error("denied"); }, setItem: () => { throw new Error("denied"); }, removeItem: () => { throw new Error("denied"); } };
  const { root, app } = page({ site, storage: refusing });
  await app.ready;
  await root.click({ "data-action": "start" });
  await root.click({ "data-action": "choose", "data-option": "2" });
  await root.click({ "data-action": "submit" });
  assert.match(root.innerHTML, /<strong>50<\/strong>\/100/);
});

// -- pictures -------------------------------------------------------------------------------

const PICTURES = "/tools/cbt-practice/pictures/";

/** A paper whose first question has a picture under its stem, and whose own B is a picture with no words. */
function picturedPaper(n = 3) {
  const paper = subjectPaper(n);
  const first = paper.sections[0].items[0];
  first.picture = { src: `${PICTURES}aaaa.webp`, small: `${PICTURES}aaaa-small.webp`, alt: "A cell with its parts labelled", width: 640, height: 320, small_width: 320 };
  const b = first.options.find((o) => o.index === 1);
  b.text = "";
  b.picture = { src: `${PICTURES}bbbb.webp`, small: `${PICTURES}bbbb-small.webp`, alt: "The thin line around the cell", width: 120, height: 80, small_width: 60 };
  return paper;
}

const examOf = (paper, more = {}) => states.exam({
  title: "Biology practice", sections: paper.sections, items: itemsOf(paper), answers: {}, flags: [], current: 0,
  leftMs: 60_000, online: true, calcOpen: false, calc: { shown: "0" }, asking: false, closed: false, timeUp: false, ...more,
});

test("a picture is drawn under its stem and inside its option, described, sized and fetched only when shown", () => {
  const paper = picturedPaper();
  const html = examOf(paper);
  assert.match(html, new RegExp(
    `</p><img class="sit-picture" src="${PICTURES}aaaa.webp" srcset="${PICTURES}aaaa-small.webp 320w, ${PICTURES}aaaa.webp 640w" sizes="[^"]+" width="640" height="320" alt="A cell with its parts labelled" loading="lazy" decoding="async"><div class="sit-options"`,
  ));
  // Inside its own option's button, which stays a radio a key or a tap chooses.
  assert.match(html, new RegExp(
    `data-option="1" data-key="B"><span class="sit-letter" aria-hidden="true">B</span><span class="sit-option-text"><span class="sr">Option B: </span><img class="sit-option-picture" src="${PICTURES}bbbb.webp"[^>]* width="120" height="80" alt="The thin line around the cell" loading="lazy" decoding="async"></span></button>`,
  ));
  assert.equal((html.match(/<img /g) || []).length, 2, "the other options have none");
  // Only the question shown is drawn, so another question's picture is not asked for.
  assert.doesNotMatch(examOf(paper, { current: 1 }), /<img /);
});

test("a picture's description is text, and a picture with no address draws nothing", () => {
  const paper = picturedPaper(1);
  paper.sections[0].items[0].picture.alt = '"><script>alert(1)</script>';
  paper.sections[0].items[0].options[0].picture = { alt: "no src" };
  const html = examOf(paper);
  assert.doesNotMatch(html, /<script/);
  assert.match(html, /alt="&quot;&gt;&lt;script&gt;alert\(1\)&lt;\/script&gt;"/);
  assert.doesNotMatch(html, /no src/);
});

test("the result shows the same pictures, each with its description, fetched as they are scrolled to", () => {
  const paper = picturedPaper();
  const attempt = { paper, answers: { 1: 1 }, startedAt: 0, deadline: 120_000, finishedAt: 60_000 };
  const html = states.results({ attempt, cta: "x", ctaHref: "/" });
  assert.match(html, new RegExp(`<p class="practice-review-stem">Biology question 1</p><img class="sit-picture" src="${PICTURES}aaaa.webp"[^>]*alt="A cell with its parts labelled" loading="lazy"`));
  assert.match(html, new RegExp(`<span class="sr">Option B: </span><img class="sit-option-picture" src="${PICTURES}bbbb.webp"[^>]*alt="The thin line around the cell" loading="lazy" decoding="async"> <strong class="practice-mark">\\(your answer\\)</strong>`));
  assert.doesNotMatch(html, DASHES);
});

test("a picture that cannot be fetched offline is said by its description; answers and the clock go on, and it is asked for again online", async () => {
  const site = fakeSite(picturedPaper());
  const { root, app, storage, ticks, clock } = page({ site });
  await app.ready;
  await root.click({ "data-action": "start" });
  await settle();
  assert.match(root.innerHTML, /<img class="sit-picture"/);
  site.online = false;
  app.exam().setOnline(false);
  const img = (src) => ({ tagName: "IMG", getAttribute: (name) => (name === "src" ? src : null) });
  await root.error(img(`${PICTURES}aaaa.webp`));
  await root.error(img(`${PICTURES}bbbb.webp`));
  assert.match(root.innerHTML, /<span class="sit-picture sit-picture-missing">Picture: A cell with its parts labelled<\/span>/);
  assert.match(root.innerHTML, /<span class="sit-option-picture sit-picture-missing">Picture: The thin line around the cell<\/span><\/span><\/button>/);
  assert.doesNotMatch(root.innerHTML, /<img /);
  // The picture option is chosen and kept as any other, with no network.
  await root.click({ "data-action": "choose", "data-option": "1" });
  assert.deepEqual(JSON.parse(storage.getItem("cbt-practice:subject:biology")).answers, { 1: 1 });
  // Back online: both are asked for again.
  site.online = true;
  app.exam().setOnline(true);
  assert.equal((root.innerHTML.match(/<img class="sit-(option-)?picture"/g) || []).length, 2);
  assert.doesNotMatch(root.innerHTML, /sit-picture-missing/);
  // A reload keeps the pictures with the paper, and the answer with them.
  const second = page({ site: { ...site, online: false }, storage, clock, ticks });
  await second.app.ready;
  assert.match(second.root.innerHTML, new RegExp(`src="${PICTURES}aaaa.webp"`));
  assert.match(second.root.innerHTML, /class="sit-option chosen"[^>]*data-option="1"/);
  // And the clock runs out as it does for any test: submitted, with the pictures in the review.
  clock.t += 121_000;
  ticks.at(-1)();
  assert.match(second.root.innerHTML, /data-state="results"/);
  assert.match(second.root.innerHTML, /Time is up/);
  assert.match(second.root.innerHTML, new RegExp(`<img class="sit-option-picture" src="${PICTURES}bbbb.webp"`));
});
