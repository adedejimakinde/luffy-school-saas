/**
 * Pictures in options (`docs/cbt.md`, "Pictures in options"), wherever options show: the
 * question editor, a test's page and its preview, the sitting page, the results' item
 * analysis and a student's released review. The sitting page's keeping of pictures and its
 * fallback to the description, driven through `mount()`, are in `sit.test.js`.
 */

import { test } from "node:test";
import assert from "node:assert/strict";

import { keepPictures, pictureUrls } from "../../static/sit/app.js";
import * as sit from "../../static/sit/states.js";
import { optionPicturesFrom, questionFrom } from "../../static/tests/app.js";
import * as tests from "../../static/tests/states.js";
import * as results from "../../static/test-results/states.js";
import * as scores from "../../static/test-scores/states.js";

const URL = (key) => `/api/cbt/pictures/${key}/full.webp`;

// -- the sitting page --------------------------------------------------------------------

const ITEM = {
  id: 7,
  number: 1,
  stem: "Which chart shows <b>half</b>?",
  image: "/sit/pictures/q/full.webp",
  image_alt: "Four charts",
  marks: 1,
  options: [
    { index: 2, text: "", image: "/sit/pictures/pie/full.webp", image_alt: "A pie <chart>" },
    { index: 0, text: "The bar chart", image: "/sit/pictures/bar/full.webp", image_alt: "A bar chart" },
    { index: 3, text: "Neither" },
    { index: 1, text: "Both" },
  ],
};

function examView(over = {}) {
  return {
    school: { name: "St Mary's", crest: "", initials: "SM" },
    title: "T",
    student: { name: "Ada Obi", admission_number: "SM/001", class_name: "JSS 2A" },
    items: [ITEM],
    answers: {},
    flags: [],
    current: 0,
    leftMs: 60_000,
    online: true,
    calculator: false,
    calcOpen: false,
    canGoBack: true,
    grid: true,
    asking: false,
    leftWarning: false,
    closed: false,
    timeUp: false,
    ...over,
  };
}

/** The button of the option at `place` on screen, as markup. */
function optionButton(html, place) {
  return html.match(/<button type="button" class="sit-option[^"]*"[^>]*>.*?<\/button>/g)[place];
}

test("an option's picture is inside its own button, with its description, whatever the shuffle put first", () => {
  const html = sit.exam(examView());
  const first = optionButton(html, 0);
  assert.match(first, /data-option="2" data-key="A"/);
  assert.match(first, /<span class="sr">Option A: <\/span><img class="sit-option-picture" src="\/sit\/pictures\/pie\/full.webp" alt="A pie &lt;chart&gt;">/);
  const second = optionButton(html, 1);
  assert.match(second, /data-option="0" data-key="B"/);
  assert.match(second, /The bar chart<img class="sit-option-picture" src="\/sit\/pictures\/bar\/full.webp" alt="A bar chart">/);
  // An option with no picture is drawn as it always was.
  assert.doesNotMatch(optionButton(html, 2), /<img/);
  assert.match(html, /<img class="sit-picture" src="\/sit\/pictures\/q\/full.webp" alt="Four charts">/);
});

test("a picture the page could not fetch is its description in its place, and the button still chooses", () => {
  const html = sit.exam(examView({ missing: ["/sit/pictures/pie/full.webp", "/sit/pictures/q/full.webp"] }));
  const first = optionButton(html, 0);
  assert.doesNotMatch(first, /<img/);
  assert.match(first, /data-action="choose" data-option="2"/);
  assert.match(first, /<span class="sit-option-picture sit-picture-missing">Picture: A pie &lt;chart&gt;<\/span>/);
  assert.doesNotMatch(first, / disabled/);
  assert.match(html, /<span class="sit-picture sit-picture-missing">Picture: Four charts<\/span>/);
  assert.match(optionButton(html, 1), /<img class="sit-option-picture"/, "only the one that failed");
});

test("every picture of a paper is named once, the questions' and the options'", () => {
  const paper = { items: [ITEM, { ...ITEM, id: 8, image: null, options: [ITEM.options[0], { index: 0, text: "x" }] }] };
  assert.deepEqual(pictureUrls(paper), ["/sit/pictures/q/full.webp", "/sit/pictures/pie/full.webp", "/sit/pictures/bar/full.webp"]);
  assert.deepEqual(pictureUrls({ items: [] }), []);
});

test("keeping pictures fetches each once into the worker's cache, skips one kept already, and survives a failure", async () => {
  const kept = new Map([["/sit/pictures/q/full.webp", "old"]]);
  const opened = [];
  const cachesImpl = {
    open: async (name) => {
      opened.push(name);
      return { match: async (u) => kept.get(u), put: async (u, r) => kept.set(u, r) };
    },
  };
  const fetched = [];
  const fetchImpl = async (url, init) => {
    fetched.push([url, init.credentials]);
    if (url.includes("bar")) throw new TypeError("Failed to fetch");
    return { ok: true, url };
  };
  const count = await keepPictures({ items: [ITEM] }, { cachesImpl, fetchImpl });
  assert.deepEqual(opened, ["sit-pictures"]);
  assert.deepEqual(fetched, [["/sit/pictures/pie/full.webp", "same-origin"], ["/sit/pictures/bar/full.webp", "same-origin"]]);
  assert.equal(count, 2);
  assert.equal(kept.get("/sit/pictures/q/full.webp"), "old");
  assert.ok(kept.has("/sit/pictures/pie/full.webp"));
  assert.ok(!kept.has("/sit/pictures/bar/full.webp"));
  // With no Cache Storage (an old browser), nothing is asked and nothing breaks.
  assert.equal(await keepPictures({ items: [ITEM] }, { cachesImpl: null, fetchImpl }), 0);
});

// -- the question editor -----------------------------------------------------------------

const BANK = { subject_id: 3, level: 1, subject: "Mathematics", level_name: "JSS 1", may_write: true, readers: "", questions: [] };
const picture = (key) => ({ key, state: "ready", url: URL(key), error: "" });

const QUESTION = {
  id: 11, stem: "Which?", options: ["", "Bar", "Neither", "Both"], correct_index: 0, marks: 1, topic: "", explanation: "",
  picture: null, image_alt: "", version: 3, retired: false, used_in: 0, updated_by: "Kemi", updated_at: "",
  option_pictures: [{ picture: picture("pie"), image_alt: "A pie" }, { picture: picture("bar"), image_alt: "A bar" }, { picture: null, image_alt: "" }, { picture: null, image_alt: "" }],
};

test("the editor shows each option's picture, its description and a way to replace or remove it", () => {
  const html = tests.questionForm(BANK, QUESTION);
  assert.match(html, /<input id="option-0" name="option0" maxlength="300" value="">/, "words are optional beside a picture");
  assert.match(html, /<img class="picture option-picture" src="\/api\/cbt\/pictures\/pie\/full.webp" alt="A pie">/);
  assert.match(html, /<input type="hidden" name="option0_image_key" value="pie">/);
  assert.match(html, /<input id="option-alt-0" name="option0_image_alt" maxlength="200" value="A pie">/);
  assert.match(html, /data-action="option-picture" data-option="0"/);
  assert.match(html, /data-action="no-option-picture" data-option="1">Remove option B&#39;s picture/);
  // No picture yet: the file box, and no description to fill in.
  assert.match(html, /<input type="hidden" name="option2_image_key" value="">/);
  assert.doesNotMatch(html, /option2_image_alt/);
  assert.doesNotMatch(html, /data-action="no-option-picture" data-option="2"/);
});

test("what the form sends: each option's picture beside its words, or none at all", () => {
  const form = {
    stem: { value: "S" }, option0: { value: "" }, option1: { value: "b" }, option2: { value: "c" }, option3: { value: "d" },
    correct: { value: "0" }, marks: { value: "1" }, topic: { value: "" }, explanation: { value: "" },
    image_key: { value: "" }, image_alt: { value: "" },
    option0_image_key: { value: "pie" }, option0_image_alt: { value: "A pie" },
    option1_image_key: { value: "" }, option2_image_key: { value: "" }, option3_image_key: { value: "" },
  };
  assert.deepEqual(questionFrom(form).option_pictures, [
    { image_key: "pie", image_alt: "A pie" },
    { image_key: "", image_alt: "" },
    { image_key: "", image_alt: "" },
    { image_key: "", image_alt: "" },
  ]);
  form.option0_image_key.value = "";
  assert.deepEqual(optionPicturesFrom(form, 4), []);
  assert.equal("option_pictures" in questionFrom(form), false);
});

test("the form keeps an upload's preview on a redraw, from what it holds", () => {
  const values = { ...QUESTION, option_pictures: [{ image_key: "new", image_alt: "Typed" }, {}, {}, {}], option_shown: [picture("new"), null, null, null] };
  const html = tests.questionForm(BANK, QUESTION, { values });
  assert.match(html, /src="\/api\/cbt\/pictures\/new\/full.webp" alt="Typed"/);
  assert.doesNotMatch(html, /bar\/full.webp/, "taken away from B");
});

test("a test's page and its preview show each option's picture with its option", () => {
  const item = {
    number: 1, stem: "Which?", options: ["", "Bar", "Neither", "Both"], correct_index: 0, marks: 1, explanation: "", topic: "",
    picture_url: null, image_alt: "", origin_question_id: 11, origin_version: 3,
    option_pictures: [{ url: URL("pie"), image_alt: "A pie" }, { url: null, image_alt: "" }, { url: null, image_alt: "" }, { url: null, image_alt: "" }],
  };
  const t = {
    id: 1, title: "T", subject: "Maths", level_name: "JSS 1", classes: [], state: "submitted", state_label: "Sent", opens: "", closes: "",
    duration: 30, question_count: 1, total_marks: 1, set_by: "Kemi", items: [item], history: [], shuffle_questions: true, shuffle_options: true,
    can_go_back: true, grid: true, calculator: false, require_pin: true, late_window: 2,
  };
  const page = tests.testView(t);
  assert.match(page, /<li class="correct"> <img class="picture option-picture" src="\/api\/cbt\/pictures\/pie\/full.webp" alt="A pie"> <span class="badge">Correct<\/span><\/li>/);
  const preview = tests.previewView(1, { title: "T", duration: 30, items: [{ ...ITEM, image: null }] });
  assert.match(preview, /<li> <img class="picture option-picture" src="\/sit\/pictures\/pie\/full.webp" alt="A pie &lt;chart&gt;"><\/li>/);
  assert.match(preview, /<li>Neither<\/li>/);
});

test("a bank's list says how many options have pictures", () => {
  const html = tests.bankView({ ...BANK, questions: [{ ...QUESTION, options: ["a", "b", "c", "d"] }] });
  assert.match(html, /2 options have pictures\./);
});

// -- results and the released review -------------------------------------------------------

test("the item analysis shows each option's picture beside its count, and so does correcting the key", () => {
  const item = {
    item_id: 51, number: 1, stem: "Which?", options: ["", "Bar", "Neither", "Both"], key: 0, key_corrected: false, original_key: 0,
    marks: 1, chose: [3, 1, 0, 0], percent: [75, 25, 0, 0], blank: 0, right: 3, facility: 75, most_wrong: 1, check_key: false, topic: "",
    option_pictures: [{ url: URL("pie"), image_alt: "A pie" }, { url: null, image_alt: "" }, { url: null, image_alt: "" }, { url: null, image_alt: "" }],
  };
  const r = {
    test_id: 9, title: "T", subject: "Maths", state: "closed", state_label: "Closed", closes_at: "2026-11-10T11:00:00+00:00", released_only: false,
    out_of: 1, classes: [], rows: [], stats: { sat: 4, placed: 4, average: 1, percent: 75, highest: 1, highest_count: 3, lowest: 0, lowest_count: 1 },
    distribution: [], items: [item], corrections: [], transfers: [], may_correct: true, may_send: false, may_close: false, may_restore: false,
    sends_to_ca: false, open_attempts: 0,
  };
  const html = results.resultsView(r, { confirming: "key-51" });
  assert.match(html, /<span class="letter">A<\/span><span class="text"><img class="option-picture" src="\/api\/cbt\/pictures\/pie\/full.webp" alt="A pie">/);
  assert.match(html, /value="0" checked> <span>A. <img class="option-picture" src="\/api\/cbt\/pictures\/pie\/full.webp" alt="A pie"><\/span>/);
});

test("the released review says a picture answer by its description: the door sends no picture", () => {
  const html = scores.student({
    name: "Ada", class_name: "JSS 1A",
    this: {
      test_title: "T", subject: "Maths", score: 0, out_of: 1, percent: 0, released_at: "2026-10-23T10:00:00+00:00", released_by: "Kemi",
      right: 0, questions: 1, answers_held: false,
      corrections: [{
        number: 1, stem: "Which?", image_alt: "", options: [], chosen: "B", chosen_text: "Bar", chosen_image_alt: "A bar",
        right_letter: "A", right_text: "", right_image_alt: "A pie <chart>", right: false, marks: 1, explanation: "",
      }],
    },
    earlier: [],
  });
  assert.match(html, /<span class="letter">B<\/span> Your answer: Bar \(picture: A bar\)/);
  assert.match(html, /<span class="letter">A<\/span> Right answer: Picture: A pie &lt;chart&gt;/);
  assert.doesNotMatch(html, /<img/);
});
