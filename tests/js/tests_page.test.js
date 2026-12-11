/**
 * Tests: question banks, setting a test, and the principal's approval (`cbt/bank_api.py`).
 *
 * What it walks is the API's answer set: the list (with its administrator's form, no
 * question in it), a bank, a test and its chain, a 422 sentence the form says beside
 * itself, a 403 for a login the page is not for, a 404 off a school's host, and a 401.
 *
 * Every question is a teacher's plain text, so it is escaped wherever it is drawn; and
 * a button is drawn only where the school's answer says this login may press it.
 */

import { test } from "node:test";
import assert from "node:assert/strict";

import { htmlFor, load, mount, routeOf, testFrom, questionFrom } from "../../static/tests/app.js";
import { REFUSAL, classify, refusalFor } from "../../static/tests/api.js";
import * as choose from "../../static/tests/choose.js";
import * as states from "../../static/tests/states.js";
import { forgetToken } from "../../static/web/http.js";
import { fakeRoot } from "./fake_dom.js";

const ROW = {
  id: 9,
  title: "First CA <i>test</i>",
  subject: "Mathematics",
  level_name: "JSS 1",
  classes: [{ id: 3, name: "JSS 1A" }],
  state: "submitted",
  state_label: "Waiting for approval",
  opens_at: "2026-11-10T08:00:00+00:00",
  closes_at: "2026-11-10T11:00:00+00:00",
  opens: "10 Nov 2026, 09:00",
  closes: "10 Nov 2026, 12:00",
  duration: 30,
  size: 4,
  code_set: false,
  set_by: "Kemi Bello",
};

const LIST = {
  term: "First term, 2026/2027",
  summaries_only: false,
  may_set: true,
  approves: true,
  tests: [ROW],
  choices: [{ subject_id: 1, subject: "Mathematics", level: 1, level_name: "JSS 1", in_use: 6, classes: [{ id: 3, name: "JSS 1A" }] }],
};

const ITEM = {
  number: 1,
  stem: "What is <b>2</b> + 2?",
  options: ["4", "5", "6", "7"],
  correct_index: 0,
  marks: 1,
  explanation: "Two and two make four.",
  topic: "Number",
  picture_url: null,
  image_alt: "",
  origin_question_id: 11,
  origin_version: 1,
};

const TEST = {
  ...ROW,
  subject_id: 1,
  level: 1,
  class_group_ids: [3],
  question_count: 4,
  late_window: 2,
  shuffle_questions: true,
  shuffle_options: true,
  can_go_back: true,
  grid: true,
  calculator: false,
  require_pin: true,
  may_send_to_ca: true,
  total_marks: 4,
  items: [ITEM],
  history: [{ what: "Draft to Waiting for approval", by: "Kemi Bello", note: "", at: "7 Nov 2026, 10:00" }],
  may_edit: false,
  may_submit: false,
  may_withdraw: false,
  may_approve: true,
  may_change_classes: false,
  may_delete: false,
  class_choices: [],
};

const BANK = {
  subject_id: 1,
  subject: "Mathematics",
  level: 1,
  level_name: "JSS 1",
  may_write: true,
  readers: "Only teachers of Mathematics in JSS 1, the vice principal and the principal see this bank.",
  questions: [
    { id: 11, stem: "What is <b>2</b> + 2?", options: ["4", "5", "6", "7"], correct_index: 0, marks: 1, topic: "Number", explanation: "", picture: null, image_alt: "", version: 1, retired: false, used_in: 1, updated_by: "Kemi Bello", updated_at: "7 Nov 2026, 10:00" },
  ],
};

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

test("the routes read the hash", () => {
  assert.deepEqual(routeOf(""), ["tests"]);
  assert.deepEqual(routeOf("#bank/3/2"), ["bank", "3", "2"]);
  assert.deepEqual(routeOf("#/test/9"), ["test", "9"]);
});

test("the refusals are the page's, and a write's 403 is a sentence", () => {
  assert.equal(refusalFor(403, {}), REFUSAL.NOT_YOURS);
  assert.equal(refusalFor(404, {}), REFUSAL.WRONG_HOST);
  assert.equal(refusalFor(401, { code: "session_expired" }), REFUSAL.EXPIRED);
  assert.equal(refusalFor(401, {}), REFUSAL.SIGNED_OUT);
  assert.deepEqual(classify({ status: 403, body: { detail: "No" } }, { write: true }), { ok: false, rejected: true, detail: "No" });
  assert.equal(classify({ status: 403, body: {} }).refusal, REFUSAL.NOT_YOURS);
});

test("the list escapes what a teacher typed and offers what the school says", () => {
  const html = states.testsView(LIST);

  assert.match(html, /First CA &lt;i&gt;test&lt;\/i&gt;/);
  assert.doesNotMatch(html, /<i>test/);
  assert.match(html, /href="#new-test"/);
  assert.match(html, /1 test is waiting for your approval/);
  assert.match(html, /href="#banks"/);
  assert.match(html, /4 questions\. No test code yet\./);
});

test("the administrator's list has no Open, no bank tab and no Set a test", () => {
  const html = states.testsView({ ...LIST, summaries_only: true, may_set: false, approves: false, choices: [] });

  assert.doesNotMatch(html, /href="#test\//);
  assert.doesNotMatch(html, /href="#banks"/);
  assert.doesNotMatch(html, /#new-test/);
  assert.match(html, /Its questions are its teachers&#39; and the principal&#39;s/);
  assert.match(html, /JSS\u00a01A/);
});

test("a bank shows each answer to its readers, escaped, with Edit only for a writer", () => {
  const html = states.bankView(BANK);
  assert.match(html, /What is &lt;b&gt;2&lt;\/b&gt; \+ 2\?/);
  assert.match(html, /Answer A\./);
  assert.match(html, /href="#question\/1\/1\/11"/);
  assert.match(html, /href="#question\/1\/1\/new"/);
  const read = states.bankView({ ...BANK, may_write: false });
  assert.doesNotMatch(read, /#question\//);
});

test("a test waiting for the principal shows the paper with its answers, and Approve asks first", () => {
  const html = states.testView(TEST);
  assert.match(html, /<li class="correct">4 <span class="badge">Correct<\/span>/);
  assert.match(html, /data-action="ask-approve"/);
  assert.match(html, /data-action="ask-send-back"/);
  assert.doesNotMatch(html, /data-action="submit"/);
  const asking = states.testView(TEST, { confirming: "approve" });
  assert.match(asking, /Approve First CA &lt;i&gt;test&lt;\/i&gt;\? It opens to JSS\u00a01A at 10 Nov 2026, 09:00/);
  assert.match(asking, /data-action="approve"/);
});

test("nothing to press for a reader who may press nothing", () => {
  const html = states.testView({ ...TEST, may_approve: false });
  assert.doesNotMatch(html, /data-action="(ask-approve|ask-send-back|submit|withdraw)"/);
  assert.match(html, /Try it as a student/);
});

test("the preview has no answer in it", () => {
  const html = states.previewView(9, {
    title: "First CA",
    duration: 30,
    items: [{ id: 1, number: 1, stem: "Q", image: null, image_alt: "", marks: 1, options: [{ index: 2, text: "six" }, { index: 0, text: "four" }] }],
  });
  assert.doesNotMatch(html, /Correct|correct/);
  assert.match(html, /<li>six<\/li><li>four<\/li>/);
});

test("the question form keeps what was typed when it is drawn again", () => {
  const html = states.questionForm(BANK, null, {
    values: { stem: "Typed <x>", options: ["a", "b", "c", "d", "e"], correct_index: 4, marks: 2, topic: "", explanation: "", image_alt: "" },
  });
  assert.match(html, /Typed &lt;x&gt;<\/textarea>/);
  assert.match(html, /id="option-4"[^>]*value="e"/);
  assert.match(html, /name="correct" value="4" checked/);
  assert.match(html, /value="5" data-action="count" checked/);
});

test("what the forms send", () => {
  const q = questionFrom({
    stem: { value: "S" }, option0: { value: "a" }, option1: { value: "b" }, option2: { value: "c" }, option3: { value: "d" },
    correct: { value: "2" }, marks: { value: "3" }, topic: { value: "T" }, explanation: { value: "" },
    image_key: { value: "" }, image_alt: { value: "" }, version: { value: "4" },
  });
  assert.deepEqual(q, { stem: "S", options: ["a", "b", "c", "d"], correct_index: 2, marks: 3, topic: "T", explanation: "", image_key: "", image_alt: "", version: 4 });
  const t = testFrom({
    title: { value: "T" }, bank: { value: "1-2" }, class: { value: "3,4" }, question_count: { value: "10" },
    opens_at: { value: "2026-11-10T09:00" }, closes_at: { value: "2026-11-10T12:00" }, duration: { value: "30" },
    late_window: { value: "2" }, shuffle_questions: { checked: true }, shuffle_options: { checked: false },
    can_go_back: { checked: true }, grid: { checked: true }, calculator: { checked: false }, require_pin: { checked: true },
  });
  assert.equal(t.subject_id, 1);
  assert.equal(t.level, 2);
  assert.deepEqual(t.class_group_ids, [3, 4]);
  assert.equal(t.shuffle_options, false);
  assert.equal(new Date(t.opens_at).getTime(), new Date("2026-11-10T09:00").getTime());
});

test("load: a refusal is the page's, and a missing test is not here", async () => {
  const refused = await load(["tests"], { fetchImpl: serve([["/api/cbt/tests/", { reply: { status: 403, body: { detail: "Not yours" } } }]]) });
  assert.equal(refused.step, REFUSAL.NOT_YOURS);
  assert.match(htmlFor(refused), /Not yours/);
  const missing = await load(["test", "9"], { fetchImpl: serve([["/api/cbt/tests/9/", { reply: { status: 404, body: { detail: "No" } } }]]) });
  assert.equal(missing.step, REFUSAL.WRONG_HOST);
  const out = await load(["tests"], { fetchImpl: serve([["/api/cbt/tests/", { reply: { status: 401, body: { code: "session_expired" } } }]]) });
  assert.match(htmlFor(out, { portal: "app.example" }), /Your session has ended/);
});

test("approving asks first, sends one POST on the second tap, and redraws from the answer", async () => {
  forgetToken();
  const sent = [];
  const approved = { ...TEST, state: "published", state_label: "Approved", may_approve: false };
  const fetchImpl = serve(
    [
      ["/api/cbt/tests/9/approve/", { method: "POST", reply: { status: 200, body: approved } }],
      ["/api/cbt/tests/9/", { reply: { status: 200, body: TEST } }],
    ],
    sent,
  );
  const root = fakeRoot();
  await mount(root, { fetchImpl, location: at("#test/9") });
  await root.click({ "data-action": "ask-approve" });
  assert.deepEqual(sent.filter((s) => s.startsWith("POST")), []);
  await root.click({ "data-action": "approve" });
  assert.equal(sent.filter((s) => s.startsWith("POST")).length, 1);
  assert.match(root.innerHTML, /Approved\. It opens as set\./);
  assert.doesNotMatch(root.innerHTML, /data-action="ask-approve"/);
});

test("a refused send-back says why beside the form", async () => {
  forgetToken();
  const fetchImpl = serve([
    ["/api/cbt/tests/9/send-back/", { method: "POST", reply: { status: 422, body: { detail: "The reason cannot be empty." } } }],
    ["/api/cbt/tests/9/", { reply: { status: 200, body: TEST } }],
  ]);
  const root = fakeRoot();
  await mount(root, { fetchImpl, location: at("#test/9") });
  await root.click({ "data-action": "ask-send-back" });
  await root.submit({ note: "" }, { form: "send-back" });
  assert.match(root.innerHTML, /The reason cannot be empty\./);
});

test("every action link on the test page is a real button, one navy and the rest outline", () => {
  const html = states.testView({ ...TEST, state: "published", may_edit: true, may_submit: false, may_approve: false, items: [ITEM] });
  const links = [...html.matchAll(/<a class="(btn[^"]*)" href="([^"]*)">([^<]*)<\/a>/g)];
  assert.deepEqual(
    links.map(([, cls, href, label]) => [label, cls, href]),
    [
      ["Change", "btn", "#edit-test/9"],
      ["Try it as a student", "btn", "#preview/9"],
      ["The sitting", "btn btn-primary", "sitting/#9"],
      ["Results", "btn", "results/#9"],
    ],
  );
  assert.doesNotMatch(html, /btn-quiet/);
});

test("when the test waits for the principal, Approve is the one navy button", () => {
  const html = states.testView({ ...TEST, may_approve: true, items: [ITEM] });
  assert.equal((html.match(/btn-primary|class="submit"/g) || []).length, 1);
  assert.match(html, /class="submit" data-action="ask-approve"/);
  assert.match(html, /<button type="button" data-action="ask-send-back">/);
});


test("the published test's row and page link to its sitting", () => {
  assert.match(states.testsView({ tests: [{ ...ROW, state: "published" }], summaries_only: true }), /href="sitting\/#9"/);
  assert.doesNotMatch(states.testsView({ tests: [{ ...ROW, state: "draft" }] }), /sitting\/#/);
});

test("an old #sitting/<id> link is sent on to the sitting page", async () => {
  const sent = [];
  const root = fakeRoot();
  await mount(root, { fetchImpl: async () => { throw new Error("nothing is fetched"); }, location: { hash: "#sitting/9", replace: (to) => sent.push(to) } });
  assert.deepEqual(sent, ["sitting/#9"]);
});

// -- choosing a draft's questions (cbt/choosing.py) --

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
  assert.match(html, /data-tally>1 of 4 ticked\. The other 3 come at random from the whole bank\.</);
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

test("the draft test page says how its questions are chosen, why it cannot be sent, and links to choose them", () => {
  const draft = { ...TEST, state: "draft", may_edit: true, may_submit: true, may_approve: false, items: [], choice: { selection: "hand", summary: "By hand: 1 ticked, and the other 3 at random from the whole bank.", problem: "The question “Q” has been retired since you ticked it." } };
  const html = states.testView(draft);
  assert.match(html, /How its questions are chosen<\/h2><p>By hand: 1 ticked/);
  assert.match(html, /<p class="note">The question “Q” has been retired since you ticked it\.<\/p>/);
  assert.match(html, /<a class="btn" href="#choose\/9">Choose the questions<\/a>/);
  // The approver is sent no choice, so sees none of it.
  assert.doesNotMatch(states.testView({ ...TEST, choice: null }), /Choose the questions|How its questions/);
  assert.match(states.testForm(LIST.choices, { ...draft, opens_at: "", closes_at: "" }), /clears the questions you chose/);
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
  await mount(root, { fetchImpl, location: at("#choose/9") });
  assert.deepEqual(sent, ["GET /api/cbt/tests/9/choice/", "GET /api/cbt/tests/9/choice/questions/?page=1"]);
  assert.match(root.innerHTML, /value="12" data-version="3">/);

  await root.change({ "data-action": "tick" }, "12", { checked: true });
  assert.equal(root.querySelector("[data-tally]").textContent, "1 of 4 ticked. The other 3 come at random from the whole bank.");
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
  await mount(root, { fetchImpl, location: at("#choose/9") });
  await root.input({ "data-action": "topic-count", "data-topic": "Algebra <b>" }, "3");
  await root.click({ "data-action": "save-choice" });
  assert.match(root.innerHTML, /The topics add up to 3, and this test has 4 questions\./);
  assert.match(root.innerHTML, /data-topic="Algebra &lt;b&gt;"/);
  assert.match(root.innerHTML, /value="3" data-action="topic-count" data-topic="Algebra &lt;b&gt;"/);
});
