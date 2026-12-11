/**
 * Choose the questions (`/tests/choose/#<test id>`, `cbt/choosing.py`): at random from the
 * whole bank, by topic, or by hand.
 *
 * What it walks: the three ways, a box per topic ("No topic" one of them), the bank a page
 * at a time with its ticks, a ticked question retired or edited since, the running count,
 * what is sent, a 422 sentence beside the choice, and a 404 as "not yours". Every topic and
 * question is a teacher's plain text, so it is escaped wherever it is drawn.
 */

import { test } from "node:test";
import assert from "node:assert/strict";

import { htmlFor, load, mount, testIdOf } from "../../static/test-choose/app.js";
import * as choose from "../../static/test-choose/states.js";
import { forgetToken } from "../../static/web/http.js";
import { fakeRoot } from "./fake_dom.js";

function serve(routes, sent = []) {
  return async (url, options = {}) => {
    const method = options.method || "GET";
    if (url === "/api/csrf/") return { status: 200, json: async () => ({ csrf_token: "t" }) };
    for (const [match, answer] of routes) {
      if (url.endsWith(match) && (answer.method || "GET") === method) {
        sent.push(`${method} ${url}${options.body ? ` ${options.body}` : ""}`);
        const value = typeof answer.reply === "function" ? answer.reply(options, url) : answer.reply;
        return { status: value.status, json: async () => value.body };
      }
    }
    throw new Error(`no stub for ${method} ${url}`);
  };
}

const at = (hash) => ({ hash });


const CHOICE = {
  test_id: 9,
  title: "First CA <i>test</i>",
  state: "draft",
  question_count: 4,
  may_choose: true,
  selection: "random",
  rest_from: "bank",
  picked: [],
  topic_counts: [],
  topics: [
    { topic: "Algebra <b>", label: "Algebra <b>", in_use: 3 },
    { topic: "", label: "No topic", in_use: 2 },
  ],
  summary: "At random from the whole bank.",
  problem: "",
};

const PAGE = {
  questions: [
    { id: 11, version: 1, stem: "What is <b>2</b> + 2?", options: ["4", "5", "6", "7"], correct_index: 0, marks: 1, topic: "", has_picture: false },
    { id: 12, version: 3, stem: "Solve x + 1 = 3", options: ["1", "2", "3", "4"], correct_index: 1, marks: 2, topic: "Algebra <b>", has_picture: true },
  ],
  total: 25,
  page: 1,
  pages: 2,
};

const PICKED = { id: 12, version: 2, current_version: 3, stem: "Solve x + 1 = 3", topic: "Algebra <b>", marks: 2, retired: false, edited: true };

test("the three ways, at random checked by default, and the running count", () => {
  const html = choose.chooseView({ choice: CHOICE, draft: choose.draftOf(CHOICE) });
  assert.match(html, /value="random" data-action="selection" checked/);
  assert.match(html, /value="topics" data-action="selection">/);
  assert.match(html, /value="hand" data-action="selection">/);
  assert.match(html, /data-tally>4 questions at random from the whole bank\.</);
  assert.match(html, /First CA &lt;i&gt;test&lt;\/i&gt;/);
  assert.doesNotMatch(html, /data-action="tick"/);
});

test("by topic: a box for each topic, No topic one of them, escaped, and a counted topic gone from the bank still shows", () => {
  const draft = { ...choose.draftOf(CHOICE), selection: "topics", counts: { "Algebra <b>": 2, Geometry: 1 } };
  const html = choose.chooseView({ choice: CHOICE, draft });
  assert.match(html, /Algebra &lt;b&gt; <span class="hint">3 questions in use<\/span>/);
  assert.match(html, /data-topic="Algebra &lt;b&gt;"/);
  assert.match(html, /No topic <span class="hint">2 questions in use<\/span><\/label><input id="topic-1"[^>]*value="0" data-action="topic-count" data-topic=""/);
  assert.match(html, /Geometry <span class="hint">0 questions in use/);
  assert.doesNotMatch(html, /<b>/);
  assert.match(html, /data-tally>3 of 4 chosen from topics\. 1 more to choose\.</);
});

test("by hand: the bank a page at a time, ticked boxes from the working copy, and a ticked question edited since", () => {
  const draft = { ...choose.draftOf({ ...CHOICE, selection: "hand", picked: [PICKED] }) };
  const html = choose.chooseView({ choice: CHOICE, draft, page: PAGE });
  assert.match(html, /value="11" data-version="1"> /);
  assert.match(html, /value="12" data-version="3" checked>/);
  assert.match(html, /What is &lt;b&gt;2&lt;\/b&gt; \+ 2\?/);
  assert.match(html, /No topic\. 1 mark\. Answer A: 4\./);
  assert.match(html, /Algebra &lt;b&gt;\. 2 marks\. Answer B: 2\. With a picture\./);
  assert.match(html, /<span>Page 1 of 2<\/span><button type="button" data-action="page" data-page="2">Next page<\/button>/);
  assert.doesNotMatch(html, /Previous page/);
  assert.match(html, /Edited since you ticked it\./);
  assert.match(html, /data-action="keep-new" data-id="12"/);
  assert.match(html, /data-action="untick" data-id="12"/);
  assert.match(html, /data-form="find"/);
  assert.match(html, /<option value="=">No topic \(2\)<\/option>/);
  assert.match(html, /data-tally>1 of 4 ticked, 3 more at random from the bank\.</);
});

test("the running count in each way", () => {
  const base = { selection: "hand", rest_from: "bank", picked: [{ id: 1 }, { id: 2 }], counts: { A: 1 } };
  assert.equal(choose.tally(base, 2), "All 2 ticked.");
  assert.equal(choose.tally(base, 1), "2 ticked: 1 more than this test has.");
  assert.equal(choose.tally({ ...base, rest_from: "topics" }, 5), "2 ticked and 1 from topics: 3 of 5.");
  assert.equal(choose.tally({ ...base, selection: "topics", counts: { A: 4, B: 3 } }, 5), "7 of 5 chosen from topics. 2 too many.");
  assert.equal(choose.tally({ ...base, selection: "topics", counts: { A: 5 } }, 5), "5 of 5 chosen from topics.");
});

test("what the page sends is only what the chosen way uses", () => {
  const draft = { selection: "hand", rest_from: "topics", picked: [PICKED], counts: { A: 2, B: 0 } };
  assert.deepEqual(choose.choiceFrom(draft), { selection: "hand", rest_from: "topics", picked: [{ id: 12, version: 2 }], topic_counts: [{ topic: "A", count: 2 }] });
  assert.deepEqual(choose.choiceFrom({ ...draft, rest_from: "bank" }).topic_counts, []);
  assert.deepEqual(choose.choiceFrom({ ...draft, selection: "topics" }), { selection: "topics", rest_from: "bank", picked: [], topic_counts: [{ topic: "A", count: 2 }] });
  assert.deepEqual(choose.choiceFrom({ ...draft, selection: "random" }), { selection: "random", rest_from: "bank", picked: [], topic_counts: [] });
  assert.deepEqual(choose.choiceFrom(choose.keepNew(draft, 12)).picked, [{ id: 12, version: 3 }]);
});

test("a test sent for approval shows how its questions were chosen, and nothing to change", () => {
  const html = choose.chooseView({ choice: { ...CHOICE, may_choose: false, summary: "By topic: Algebra 4." }, draft: choose.draftOf(CHOICE) });
  assert.match(html, /By topic: Algebra 4\./);
  assert.match(html, /Withdraw it from approval/);
  assert.doesNotMatch(html, /data-action="(selection|save-choice)"/);
});

test("ticking counts at once, Save sends the ticked, and Next page and Search ask the school for the page", async () => {
  forgetToken();
  const sent = [];
  const hand = { ...CHOICE, selection: "hand" };
  const saved = { ...hand, picked: [{ ...PICKED, version: 3, edited: false }], summary: "By hand: 1 ticked, and the other 3 at random from the whole bank." };
  const fetchImpl = serve(
    [
      ["/api/cbt/tests/9/choice/questions/?page=1", { reply: { status: 200, body: PAGE } }],
      ["/api/cbt/tests/9/choice/questions/?page=2", { reply: { status: 200, body: { ...PAGE, page: 2, questions: [] } } }],
      ["/api/cbt/tests/9/choice/questions/?text=x+%2B+1&topic=&page=1", { reply: { status: 200, body: { ...PAGE, total: 1, pages: 1 } } }],
      ["/api/cbt/tests/9/choice/", { method: "POST", reply: { status: 200, body: saved } }],
      ["/api/cbt/tests/9/choice/", { reply: { status: 200, body: hand } }],
    ],
    sent,
  );
  const root = fakeRoot();
  root.type("[data-tally]", "");
  await mount(root, { fetchImpl, location: at("#9") });
  assert.deepEqual(sent, ["GET /api/cbt/tests/9/choice/", "GET /api/cbt/tests/9/choice/questions/?page=1"]);
  assert.match(root.innerHTML, /value="12" data-version="3">/);

  await root.change({ "data-action": "tick" }, "12", { checked: true });
  assert.equal(root.querySelector("[data-tally]").textContent, "1 of 4 ticked, 3 more at random from the bank.");
  await root.click({ "data-action": "save-choice" });
  const post = sent.find((s) => s.startsWith("POST"));
  assert.deepEqual(JSON.parse(post.slice(post.indexOf("{"))), { selection: "hand", rest_from: "bank", picked: [{ id: 12, version: 3 }], topic_counts: [] });
  assert.match(root.innerHTML, /Saved\./);

  await root.click({ "data-action": "page", "data-page": "2" });
  assert.equal(sent.at(-1), "GET /api/cbt/tests/9/choice/questions/?page=2");
  await root.submit({ text: "x + 1", topic: "=" }, { form: "find" });
  assert.equal(sent.at(-1), "GET /api/cbt/tests/9/choice/questions/?text=x+%2B+1&topic=&page=1");
  assert.match(root.innerHTML, /Found 1 question in use\./);
});

test("a refused choice says why beside it and keeps what the teacher set", async () => {
  forgetToken();
  const topics = { ...CHOICE, selection: "topics" };
  const fetchImpl = serve([
    ["/api/cbt/tests/9/choice/", { method: "POST", reply: { status: 422, body: { detail: "The topics add up to 3, and this test has 4 questions." } } }],
    ["/api/cbt/tests/9/choice/", { reply: { status: 200, body: topics } }],
  ]);
  const root = fakeRoot();
  await mount(root, { fetchImpl, location: at("#9") });
  await root.input({ "data-action": "topic-count", "data-topic": "Algebra <b>" }, "3");
  await root.click({ "data-action": "save-choice" });
  assert.match(root.innerHTML, /The topics add up to 3, and this test has 4 questions\./);
  assert.match(root.innerHTML, /data-topic="Algebra &lt;b&gt;"/);
  assert.match(root.innerHTML, /value="3" data-action="topic-count" data-topic="Algebra &lt;b&gt;"/);
});

test("the page reads the test from the hash, and a test not theirs to choose is said so", async () => {
  assert.equal(testIdOf("#9"), "9");
  assert.equal(testIdOf("#/9/"), "9");
  const refused = await load("9", { fetchImpl: serve([["/api/cbt/tests/9/choice/", { reply: { status: 404, body: { detail: "There is no such test of yours here." } } }]]) });
  assert.match(htmlFor(refused), /This page is not yours[\s\S]*There is no such test of yours here\./);
  const office = await load("9", { fetchImpl: serve([["/api/cbt/tests/9/choice/", { reply: { status: 403, body: { detail: "The administrator sees each test's title." } } }]]) });
  assert.match(htmlFor(office), /This page is not yours/);
  const out = await load("9", { fetchImpl: serve([["/api/cbt/tests/9/choice/", { reply: { status: 401, body: { code: "session_expired" } } }]]) });
  assert.match(htmlFor(out, { portal: "app.example" }), /Your session has ended/);
});

test("the way back is to the test on the Tests page", () => {
  const html = choose.chooseView({ choice: CHOICE, draft: choose.draftOf(CHOICE) });
  assert.match(html, /<a href="\.\.\/#test\/9">First CA &lt;i&gt;test&lt;\/i&gt;<\/a>/);
  assert.match(html, /<a class="btn" href="\.\.\/#test\/9">Back to the test<\/a>/);
});
