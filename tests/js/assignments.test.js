/**
 * "Assignments" (docs/assignments.md): the staff page, and the pupils' and parents' own.
 *
 * Who may see, post, mark and send what is the server's to decide, and is tested there. This
 * holds what the pages do with its answers: nothing says "submitted" until the server has
 * it, a dropped connection loses nothing that was typed or chosen, a mark names the version
 * it was given for, and nothing goes into CA without the old and new marks and a yes.
 */

import { beforeEach, test } from "node:test";
import assert from "node:assert/strict";

import { mount as mountHome } from "../../static/assignments-home/app.js";
import { makeDrafts } from "../../static/assignments-home/draft.js";
import { listPage, LOST, postPage as homePost, signInPage } from "../../static/assignments-home/states.js";
import { homePage, mount as mountStaff } from "../../static/assignments/app.js";
import { caPage, shownIn } from "../../static/assignments/ca.js";
import { fileList } from "../../static/assignments/files.js";
import { markOf, nextToMark, postPage, pupilPage } from "../../static/assignments/mark.js";
import { blankForm, formPage, onArm, payloadOf, whatIsMissing, workPart } from "../../static/assignments/post.js";
import { smaller } from "../../static/shared/photo.js";
import { forgetToken } from "../../static/web/http.js";
import { fakeRoot, fakeTarget } from "./fake_dom.js";

beforeEach(() => forgetToken());

const DUE = { said: "Fri 15 Jan 2027, 16:00", field: "2027-01-15T16:00", passed: false };
const ADA = { id: 3, name: "Ada <Obi>", class_name: "JSS 2A" };
const EMEKA = { id: 4, name: "Emeka Obi", class_name: "Primary 3A" };
const ITEM = {
  id: 9, kind: "assignment", title: "Fractions", subject: "Mathematics", posted_at: "3 Jan 2027, 14:05", due: DUE,
  state: "due", in_class: false, missed: false, late: false, late_allowed: false, mark: "",
};
const POST = {
  ...ITEM, child: ADA, teacher: "Mr Tunde", text: "Do <all> of it.", files: [], answer_by: "typed", max_mark: 20,
  can_send: true, why_not: "", work: null, result: null,
};
const WORK = { version: 1, at: "4 Jan 2027, 09:00", by_parent: "", late: false, text: "x = 7", files: [] };
const SENT = { ...POST, state: "submitted", work: WORK };
const FORM = { text: "", open: false, sending: false, problem: "", files: [], max: 5 };

/** A school that answers these routes and remembers what it was asked. */
function school(routes = {}) {
  const asked = [];
  const answers = { "GET /api/csrf/": { csrf_token: "t" }, ...routes };
  const fetchImpl = async (url, options = {}) => {
    const name = `${options.method || "GET"} ${url}`;
    asked.push({ name, body: options.body });
    const given = answers[name];
    const answer = typeof given === "function" ? await given(options) : given;
    if (answer === undefined) throw new Error(`nobody answers ${name}`);
    const [status, body] = Array.isArray(answer) ? answer : [200, answer];
    return { status, json: async () => body };
  };
  const sent = (name) => asked.filter((a) => a.name === name).map((a) => JSON.parse(a.body));
  return { fetchImpl, asked, sent, names: () => asked.map((a) => a.name), answers };
}

function page() {
  const root = fakeRoot({ portal: "school.example" });
  const parts = {};
  root.querySelector = (selector) => {
    const part = /data-part="(\w+)"/.exec(selector);
    return part ? (parts[part[1]] = parts[part[1]] || { innerHTML: "" }) : null;
  };
  const listeners = {};
  root.addEventListener = (type, handler) => (listeners[type] = handler);
  const fire = (type, target) => listeners[type]({ target, preventDefault() {} });
  return {
    root, parts,
    click: (attributes) => fire("click", fakeTarget(attributes)),
    pick: (kind, files) => fire("change", { dataset: { pick: kind }, files }),
    change: (target) => fire("change", { dataset: {}, ...target }),
    type: (name, value) => fire("input", { name, value }),
    submit: (form, elements = {}) => fire("submit", { dataset: { form }, elements }),
  };
}

/** `location` and `window` listeners: a hash set by the page is followed, as a browser would. */
function browser(hash = "") {
  const listeners = {};
  let at = hash;
  return {
    place: {
      get hash() { return at; },
      set hash(next) {
        at = next;
        if (listeners.hashchange) listeners.hashchange();
      },
    },
    on: (name, act) => (listeners[name] = act),
    fire: (name) => listeners[name](),
  };
}

function memory() {
  const kept = {};
  Object.defineProperties(kept, {
    getItem: { value: (k) => (k in kept ? kept[k] : null) },
    setItem: { value: (k, v) => { kept[k] = String(v); } },
    removeItem: { value: (k) => { delete kept[k]; } },
  });
  return kept;
}

const settle = () => new Promise((resolve) => setTimeout(resolve, 5));
const asIs = async (file) => file;
const HOME = "/api/assignments/home/";
const PUPIL = { kind: "pupil", name: ADA.name, children: [ADA] };
const FAMILY = { kind: "parent", name: "Mrs Obi", children: [ADA, EMEKA] };

async function opened(routes, { hash = "#3/9", store = memory() } = {}) {
  const at = school({ [`GET ${HOME}`]: PUPIL, [`GET ${HOME}children/3/posts/9/`]: POST, ...routes });
  const it = page();
  const window = browser(hash);
  await mountHome(it.root, { fetchImpl: at.fetchImpl, shrink: asIs, wait: async () => {}, store, ...window });
  return { ...at, it, store, window };
}

// -- a pupil's and a parent's page ------------------------------------------------------------

test("the list is in Due, Submitted, Returned and Notes, and says what was missed or late", () => {
  const items = [
    ITEM, { ...ITEM, id: 10, title: "Old <one>", missed: true }, { ...ITEM, id: 11, state: "submitted", late: true },
    { ...ITEM, id: 12, state: "returned", mark: "14 out of 20" }, { ...ITEM, id: 13, kind: "note", state: "read", due: null },
  ];
  const due = listPage({ home: PUPIL, child: ADA, items, tab: "due" });
  assert.match(due, /data-tab="due" aria-pressed="true">Due \(2\)</);
  assert.match(due, /Old &lt;one&gt;/);
  assert.match(due, /Not submitted/);
  assert.match(due, /href="#3\/9"/);
  assert.match(due, /data-action="sign-out"/);
  assert.match(listPage({ home: PUPIL, child: ADA, items, tab: "submitted" }), /Late/);
  assert.match(listPage({ home: PUPIL, child: ADA, items, tab: "returned" }), /14 out of 20/);
  assert.match(listPage({ home: PUPIL, child: ADA, items: [], tab: "read" }), /No notes yet/);
});

test("a tab changes at once, from the list the page already has", async () => {
  const items = [ITEM, { ...ITEM, id: 12, title: "Decimals", state: "returned", mark: "14 out of 20" }];
  const { it, asked } = await opened({ [`GET ${HOME}children/3/`]: { child: ADA, items } }, { hash: "" });
  assert.match(it.root.innerHTML, /Fractions/);
  const before = asked.length;
  it.click({ "data-action": "tab", "data-tab": "returned" });
  assert.match(it.root.innerHTML, /Decimals/);
  assert.doesNotMatch(it.root.innerHTML, /Fractions/);
  assert.equal(asked.length, before);
});

test("a parent of two chooses between them, and has no pupil's sign out", () => {
  const html = listPage({ home: FAMILY, child: EMEKA, items: [], tab: "due" });
  assert.match(html, /data-child="3" aria-pressed="false">Ada &lt;Obi&gt;</);
  assert.match(html, /data-child="4" aria-pressed="true"/);
  assert.doesNotMatch(html, /sign-out/);
  assert.match(listPage({ home: { ...FAMILY, children: [] }, child: null, items: [], tab: "due" }), /No child is linked/);
});

test("one assignment: what was asked, what the school has, and the mark once there is one", () => {
  const html = homePost({ post: POST, form: FORM });
  assert.match(html, /Do &lt;all&gt; of it\./);
  assert.match(html, /<textarea name="text"/);
  assert.match(html, />Submit</);
  const again = homePost({ post: { ...SENT, work: { ...WORK, version: 2, by_parent: "Mrs Obi", late: true } }, form: FORM });
  assert.match(again, /The school has it: 4 Jan 2027, 09:00, sent by Mrs Obi\. This is version 2\./);
  assert.match(again, /Replace your work/);
  assert.doesNotMatch(again, /<textarea/);
  const shut = homePost({ post: { ...POST, can_send: false, why_not: "It was due." }, form: FORM });
  assert.match(shut, /It was due\./);
  assert.doesNotMatch(shut, /type="submit"/);
  const back = homePost({ post: { ...SENT, can_send: false, state: "returned", result: { mark: 14, out_of: 20, comment: "Good <work>", at: "5 Jan", for_version: null } }, form: FORM });
  assert.match(back, /14 out of 20/);
  assert.match(back, /Good &lt;work&gt;/);
});

test("a photo whose bytes have gone is named, not linked", () => {
  const html = fileList([{ name: "Page 1.jpg", file_type: "jpg", bytes: 1, url: "" }]);
  assert.match(html, /Page 1\.jpg/);
  assert.match(html, /Removed 30 days after/);
  assert.doesNotMatch(html, /href/);
});

test("nothing says submitted until the server has it, and then it is the server's own words", async () => {
  let answer;
  const { it, sent } = await opened({
    [`POST ${HOME}children/3/posts/9/`]: () => new Promise((resolve) => { answer = resolve; }),
  });
  it.type("text", "x = 7");
  const done = it.submit("work");
  await settle();
  assert.match(it.parts.end.innerHTML, /Submitting\.\.\./);
  assert.doesNotMatch(it.root.innerHTML + it.parts.end.innerHTML, /Submitted|The school has/);
  answer([201, SENT]);
  await done;
  assert.match(it.root.innerHTML, /Submitted\. The school has your work\./);
  assert.match(it.root.innerHTML, /4 Jan 2027, 09:00/);
  assert.deepEqual(sent(`POST ${HOME}children/3/posts/9/`), [{ text: "x = 7" }]);
});

test("a dropped connection is said plainly, keeps the words, and the next try sends them", async () => {
  let down = true;
  const { it, sent, store } = await opened({
    [`POST ${HOME}children/3/posts/9/`]: () => {
      if (down) throw new TypeError("Failed to fetch");
      return [201, SENT];
    },
  });
  const drawn = it.root.innerHTML;
  it.type("text", "x = 7");
  await it.submit("work");
  assert.ok(it.parts.end.innerHTML.includes(LOST));
  assert.equal(it.root.innerHTML, drawn, "the box is not drawn again over what was typed");
  assert.match(store["homework:3:9"], /x = 7/, "and it lives through a reload");
  down = false;
  await it.submit("work");
  assert.match(it.root.innerHTML, /The school has your work/);
  assert.deepEqual(sent(`POST ${HOME}children/3/posts/9/`).at(-1), { text: "x = 7" });
  assert.equal(store["homework:3:9"], undefined);
});

test("work that arrived though its answer was lost is not sent a second time", async () => {
  let there = POST;
  const { it, sent } = await opened({
    [`GET ${HOME}children/3/posts/9/`]: () => there,
    [`POST ${HOME}children/3/posts/9/`]: () => {
      there = SENT;
      throw new TypeError("Failed to fetch");
    },
  });
  it.type("text", "x = 7");
  await it.submit("work");
  await it.submit("work");
  assert.match(it.root.innerHTML, /The school has your work/);
  assert.equal(sent(`POST ${HOME}children/3/posts/9/`).length, 1);
});

test("two photos go up one at a time; one that is lost is kept and sent again when signal returns", async () => {
  let up = 0;
  let most = 0;
  let now = 0;
  const upload = { ...POST, answer_by: "upload" };
  const { it, sent, window, store } = await opened({
    [`GET ${HOME}children/3/posts/9/`]: upload,
    [`PUT ${HOME}uploads/`]: async () => {
      now += 1;
      most = Math.max(most, now);
      await settle();
      now -= 1;
      up += 1;
      if (up === 2) throw new TypeError("Failed to fetch");
      return [201, { key: `k${up}`, state: "ready", file_type: "jpg", bytes: 300000, problem: "" }];
    },
    [`POST ${HOME}children/3/posts/9/`]: [201, { ...SENT, answer_by: "upload" }],
  });
  it.pick("photo", [{ name: "one.jpg", size: 10 }]);
  it.pick("photo", [{ name: "two.jpg", size: 10 }]);
  assert.match(it.parts.end.innerHTML, /disabled>Waiting for your files/);
  await new Promise((r) => setTimeout(r, 40));
  assert.equal(most, 1);
  assert.match(it.parts.files.innerHTML, /two\.jpg.*Not sent yet\. It is still here/s);
  assert.match(it.parts.files.innerHTML, /Nothing you chose is lost/);
  await it.submit("work");
  assert.match(it.parts.end.innerHTML, /1 file has not gone up yet/);
  assert.match(store["homework:3:9"], /"k1"/, "the one that is up is found again after a reload");
  window.fire("online");
  await new Promise((r) => setTimeout(r, 40));
  assert.doesNotMatch(it.parts.files.innerHTML, /Not sent yet/);
  await it.submit("work");
  assert.deepEqual(sent(`POST ${HOME}children/3/posts/9/`), [{ files: [{ key: "k1", name: "one.jpg" }, { key: "k3", name: "two.jpg" }] }]);
});

test("a reload finds what was typed and what was up, for that child alone", async () => {
  const store = memory();
  const drafts = makeDrafts(store);
  drafts.write(3, 9, { text: "half an answer", files: [] });
  const { it } = await opened({}, { store });
  assert.match(it.root.innerHTML, /half an answer/);
  assert.deepEqual(drafts.read(4, 9), { text: "", files: [] });
  drafts.forgetAll();
  assert.deepEqual(Object.keys(store), []);
  const broken = makeDrafts({ getItem() { throw new Error("no"); }, setItem() { throw new Error("no"); } });
  assert.deepEqual(broken.read(1, 1), { text: "", files: [] });
  broken.write(1, 1, { text: "x", files: [] });
});

test("signed out half way: the door is shown, and the words are there after signing in", async () => {
  let out = true;
  const { it } = await opened({
    [`POST ${HOME}children/3/posts/9/`]: () => (out ? [401, { detail: "no" }] : [201, SENT]),
    [`POST ${HOME}sign-in/`]: PUPIL,
  });
  it.type("text", "x = 7");
  await it.submit("work");
  assert.match(it.root.innerHTML, /You have been signed out/);
  out = false;
  await it.submit("sign-in", { admission_number: { value: "A1" }, pin: { value: "12345678" } });
  await settle();
  assert.match(it.root.innerHTML, /x = 7/);
});

test("the door says one sentence for a refusal and offers parents their own way in", async () => {
  const at = school({ [`GET ${HOME}`]: [401, { detail: "no" }], [`POST ${HOME}sign-in/`]: [401, { detail: "That did not open." }] });
  const it = page();
  await mountHome(it.root, { fetchImpl: at.fetchImpl, store: memory(), ...browser() });
  assert.match(it.root.innerHTML, /href="\/\/school\.example\/sign-in\/"/);
  await it.submit("sign-in", { admission_number: { value: "A<1" }, pin: { value: "" } });
  assert.match(it.root.innerHTML, /Type your admission number and your PIN/);
  await it.submit("sign-in", { admission_number: { value: "A<1" }, pin: { value: "1" } });
  assert.match(it.root.innerHTML, /That did not open\./);
  assert.match(it.root.innerHTML, /value="A&lt;1"/);
  assert.doesNotMatch(signInPage({ number: "A1" }), /value="1"/, "the PIN is never drawn back");
});

test("signing out forgets what was kept on the phone", async () => {
  const { it, store } = await opened({ [`POST ${HOME}sign-out/`]: [204, null] });
  it.type("text", "x = 7");
  assert.ok(store["homework:3:9"]);
  await it.click({ "data-action": "sign-out" });
  assert.deepEqual(Object.keys(store), []);
  assert.match(it.root.innerHTML, /You are signed out\./);
});

test("a photo of work is drawn at 1,600 pixels, and a shared file still at 2,000", async () => {
  const drawn = [];
  const canvas = () => ({
    getContext: () => ({ fillRect() {}, drawImage() {} }),
    toBlob(done) { drawn.push([this.width, this.height]); done({ size: 1 }); },
  });
  const file = { type: "image/jpeg", size: 5_000_000 };
  const decode = async () => ({ width: 3000, height: 4000 });
  await smaller(file, { decode, canvas, side: 1600 });
  await smaller(file, { decode, canvas });
  assert.deepEqual(drawn, [[1200, 1600], [1500, 2000]]);
});

// -- the staff page -------------------------------------------------------------------------

const ARM = { id: 7, name: "JSS 2A", section: "Junior secondary", nursery: false, subjects: [{ id: 1, name: "Mathematics" }, { id: 2, name: "Physics" }] };
const NURSERY = { id: 8, name: "Nursery 2", section: "Nursery", nursery: true, subjects: [] };
const OVERVIEW = { classes: [ARM, NURSERY], arms: [ARM, NURSERY], cannot_post: "", storage: "", max_files: 5 };
const COUNTS = { in_class: 3, submitted: 2, late: 1, not_submitted: 1, marked: 1, to_mark: 1, returned: 0 };
const LINE = {
  id: 9, kind: "assignment", title: "Fractions <1>", subject: "Mathematics", class_name: "JSS 2A", by: "Mr Tunde",
  posted_at: "3 Jan 2027, 14:05", due: DUE, answer_by: "upload", taken_down: false, counts: COUNTS,
};
const pupil = (id, name, more = {}) => ({
  id, name, state: "submitted", at: "4 Jan 2027, 09:00", by_parent: "", version: 1, mark: null, comment: "", mark_id: null,
  returned: false, moved: false, ...more,
});
const STAFF_POST = {
  ...LINE, text: "All", files: [], max_mark: 20, late_allowed: true, mine: true, may_send_to_ca: true, child_word: "student",
  children_word: "students", history: [],
  pupils: [pupil(3, "Ada Obi", { mark: 12, mark_id: 5 }), pupil(4, "Bola Eze", { state: "late" }), pupil(5, "Chidi Eze", { state: "none", at: "", version: 0 })],
};
const FILE = { name: "p1.jpg", file_type: "jpg", bytes: 1000, url: "/api/assignments/files/a/" };
const PUPIL_WORK = {
  pupil: STAFF_POST.pupils[1], max_mark: 20, marks: [],
  versions: [
    { id: 22, version: 2, at: "4 Jan", by: "Bola Eze", late: true, text: "", files: [FILE] },
    { id: 21, version: 1, at: "3 Jan", by: "Mr Eze", late: false, text: "", files: [{ ...FILE, url: "" }] },
  ],
};
const STAFF = "/api/assignments/";

async function staff(routes, hash) {
  const at = school({
    [`GET ${STAFF}`]: OVERVIEW, [`GET ${STAFF}posts/?class_id=7&offset=0`]: { posts: [LINE], more: false },
    [`GET ${STAFF}posts/9/`]: STAFF_POST, [`GET ${STAFF}posts/9/pupils/4/`]: PUPIL_WORK, ...routes,
  });
  const it = page();
  const window = browser(hash);
  await mountStaff(it.root, { fetchImpl: at.fetchImpl, shrink: asIs, wait: async () => {}, ...window });
  return { ...at, it, window };
}

test("the class list counts who submitted, who is late and who has not", async () => {
  const { it } = await staff({}, "");
  assert.match(it.root.innerHTML, /Fractions &lt;1&gt;/);
  assert.match(it.root.innerHTML, /2 submitted, 1 late, 1 not submitted/);
  assert.match(it.root.innerHTML, /1 to mark/);
  assert.match(it.root.innerHTML, /<optgroup label="Nursery">/);
  const told = homePage({ overview: { ...OVERVIEW, storage: "81% full." }, classId: 7, list: { posts: [], more: false } });
  assert.match(told, /81% full\./);
  const reads = homePage({ overview: { ...OVERVIEW, arms: [] }, classId: 7, list: { posts: [], more: false } });
  assert.doesNotMatch(reads, /Post to a class/);
});

test("the page opens on the class with the newest post, unless the address or the teacher chose one", async () => {
  const lists = { [`GET ${STAFF}posts/?class_id=8&offset=0`]: { posts: [], more: false } };
  const newest = { [`GET ${STAFF}`]: { ...OVERVIEW, newest_class: 8 }, ...lists };
  assert.ok((await staff(newest, "")).names().includes(`GET ${STAFF}posts/?class_id=8&offset=0`));
  assert.ok((await staff(newest, "#class/7")).names().includes(`GET ${STAFF}posts/?class_id=7&offset=0`));
});

test("nursery is offered a note or a home activity, and never a mark or an answer", () => {
  const form = onArm(blankForm({ ...OVERVIEW, arms: [ARM] }), NURSERY);
  const html = formPage(form, OVERVIEW, { files: [], busy: false });
  assert.match(html, /Home activity/);
  assert.doesNotMatch(html, /Maximum mark|How do they answer|value="assignment"/);
  const given = payloadOf({ ...form, kind: "activity", title: "Count", text: "To ten", max: "9", late: true }, []);
  assert.deepEqual([given.max_mark, given.answer_by, given.late_allowed, given.subject_id], [null, "", false, null]);
});

test("the form asks for what is missing before it asks the server", () => {
  const overview = OVERVIEW;
  let form = blankForm(overview);
  const says = (change, words, files = []) => {
    form = { ...form, ...change };
    assert.match(whatIsMissing(form, overview, files), words);
  };
  says({}, /Choose a class/);
  form = onArm(form, ARM);
  says({}, /Choose a subject/);
  says({ subjectId: 1 }, /title/);
  says({ title: "T" }, /Write something/);
  says({ text: "x" }, /1 file has not gone up/, [{ state: "lost" }]);
  says({}, /due date/);
  says({ due: DUE.field }, /maximum mark/);
  says({ max: "101" }, /maximum mark/);
  says({ max: "20" }, /^$/);
  assert.doesNotMatch(workPart({ ...form, answer: "in_class" }), /late/i);
});

test("posting sends the form, and lands on the new post with what the server said", async () => {
  const { it, sent } = await staff({ [`POST ${STAFF}posts/`]: [201, { id: 9, detail: "Posted to JSS 2A." }] }, "#new");
  it.change({ name: "class", value: "7" });
  it.change({ name: "subject", value: "1" });
  it.type("title", "Fractions");
  it.type("text", "All of it");
  it.type("due", DUE.field);
  it.type("max", "20");
  it.change({ name: "late", checked: true });
  await it.submit("post");
  await settle();
  assert.deepEqual(sent(`POST ${STAFF}posts/`)[0], {
    kind: "assignment", class_id: 7, subject_id: 1, title: "Fractions", text: "All of it", files: [], due: DUE.field,
    max_mark: 20, answer_by: "upload", late_allowed: true,
  });
  assert.match(it.root.innerHTML, /Posted to JSS 2A\./);
});

test("the post lists everybody, and offers marking, returning and CA only to who may", () => {
  const html = postPage(STAFF_POST);
  assert.match(html, /To mark \(1\)/);
  assert.match(html, /Not submitted \(1\)/);
  assert.match(html, /href="#post\/9\/4"/);
  assert.doesNotMatch(html, /href="#post\/9\/5"/, "nothing to open for somebody who sent nothing");
  assert.match(html, /Return 1 mark</);
  assert.match(html, /href="#post\/9\/ca"/);
  const reads = postPage({ ...STAFF_POST, mine: false, may_send_to_ca: false });
  assert.doesNotMatch(reads, /Return 1|Move the due|Take it down|Start marking|\/ca"/);
  assert.equal(nextToMark(STAFF_POST, 3).id, 4);
  assert.equal(nextToMark(STAFF_POST, 4), null);
});

test("a pupil's page shows the latest work to mark, and keeps the earlier version below", () => {
  const html = pupilPage(STAFF_POST, PUPIL_WORK, { form: { mark: "", comment: "" } });
  assert.match(html, /<img src="\/api\/assignments\/files\/a\/" alt="Photo 1 of the work"/);
  assert.ok(html.indexOf("Version 2") < html.indexOf("Mark out of 20"));
  assert.match(html, /1 earlier version/);
  assert.deepEqual(markOf("20", 20), { mark: 20 });
  assert.deepEqual(markOf(" 0 ", 20), { mark: 0 });
  for (const wrong of ["", "21", "7.5", "-1", "ten"]) assert.ok(markOf(wrong, 20).problem, wrong);
});

test("a mark names the version and the mark that were on the screen", async () => {
  const { it, sent } = await staff({ [`POST ${STAFF}posts/9/pupils/4/`]: PUPIL_WORK }, "#post/9/4");
  await it.submit("mark", { mark: { value: "15" }, comment: { value: "Good" } });
  await settle();
  assert.deepEqual(sent(`POST ${STAFF}posts/9/pupils/4/`), [{ mark: 15, comment: "Good", submission_id: 22, seen_mark_id: null }]);
  assert.match(it.root.innerHTML, /Bola Eze: 15 out of 20 saved\. That was the last one to mark/);
});

test("work replaced meanwhile: the reason is said, the new work shown, and the comment kept", async () => {
  const { it, answers } = await staff({}, "#post/9/4");
  answers[`POST ${STAFF}posts/9/pupils/4/`] = [409, { detail: "This work was replaced after you opened it." }];
  answers[`GET ${STAFF}posts/9/pupils/4/`] = {
    ...PUPIL_WORK, versions: [{ ...PUPIL_WORK.versions[0], id: 23, version: 3 }, ...PUPIL_WORK.versions],
  };
  await it.submit("mark", { mark: { value: "15" }, comment: { value: "Good try" } });
  assert.match(it.root.innerHTML, /replaced after you opened it/);
  assert.match(it.root.innerHTML, /Version 3/);
  assert.match(it.root.innerHTML, /Good try/);
});

test("a mark that did not reach the school says so and stays on the page", async () => {
  const { it } = await staff({ [`POST ${STAFF}posts/9/pupils/4/`]: () => { throw new TypeError("Failed to fetch"); } }, "#post/9/4");
  await it.submit("mark", { mark: { value: "15" }, comment: { value: "Good" } });
  assert.match(it.root.innerHTML, /It was not saved/);
  assert.match(it.root.innerHTML, /value="15"/);
});

const PREVIEW = {
  part: { id: 31, name: "School <test>", max_score: 10 }, existing: "replace", out_of: 20, replaces: 1,
  counts: { new: 1, replace: 1, no_mark: 1 },
  lines: [
    { id: 3, name: "Ada Obi", earned: 12, mark: 6, current: 4, version: 1, will: "replace" },
    { id: 4, name: "Bola Eze", earned: 15, mark: 8, current: null, version: 2, will: "new" },
    { id: 5, name: "Chidi Eze", earned: null, mark: null, current: null, version: null, will: "no_mark" },
  ],
};

test("Send to CA shows old and new, asks before replacing, and sends exactly what was shown", async () => {
  const { it, sent, names } = await staff({
    [`GET ${STAFF}posts/9/ca/`]: { parts: [PREVIEW.part], marked: 2 },
    [`POST ${STAFF}posts/9/ca/preview/`]: PREVIEW,
    [`POST ${STAFF}posts/9/ca/send/`]: { counts: {}, detail: "2 marks written into School test.", not_sent: [] },
  }, "#post/9/ca");
  const fields = { part: { value: "31" }, existing: [{ value: "keep", checked: false }, { value: "replace", checked: true }] };
  await it.submit("ca-preview", fields);
  assert.match(it.root.innerHTML, /In CA now" class="num">4</);
  assert.match(it.root.innerHTML, /CA mark" class="num">6</);
  assert.match(it.root.innerHTML, /School &lt;test&gt;/);
  assert.doesNotMatch(it.root.innerHTML, /data-form="ca-send"/);
  it.click({ "data-action": "ask-send" });
  assert.match(it.root.innerHTML, /name="confirm_replace" required/);
  assert.ok(!names().includes(`POST ${STAFF}posts/9/ca/send/`), "nothing is sent by looking");
  await it.submit("ca-send", { confirm_replace: { checked: true } });
  assert.deepEqual(sent(`POST ${STAFF}posts/9/ca/send/`), [{ part_id: 31, existing: "replace", shown: shownIn(PREVIEW), confirm_replace: true }]);
  assert.deepEqual(shownIn(PREVIEW)[3], { earned: 12, mark: 6, current: 4, version: 1 });
  assert.match(it.root.innerHTML, /2 marks written/);
});

test("a send refused because something moved shows the marks again, unsent", async () => {
  let looks = 0;
  const { it } = await staff({
    [`GET ${STAFF}posts/9/ca/`]: { parts: [PREVIEW.part], marked: 2 },
    [`POST ${STAFF}posts/9/ca/preview/`]: () => { looks += 1; return PREVIEW; },
    [`POST ${STAFF}posts/9/ca/send/`]: [422, { detail: "Something changed since." }],
  }, "#post/9/ca");
  await it.submit("ca-preview", { part: { value: "31" }, existing: [{ value: "replace", checked: true }] });
  it.click({ "data-action": "ask-send" });
  await it.submit("ca-send", {});
  assert.equal(looks, 2);
  assert.match(it.root.innerHTML, /Something changed since\./);
  assert.doesNotMatch(it.root.innerHTML, /data-form="ca-send"/);
  assert.match(caPage(STAFF_POST, { parts: [] }), /no CA part/);
});

test("return and take down say what happened, and taking down asks first", async () => {
  const { it, names } = await staff({
    [`POST ${STAFF}posts/9/return/`]: { returned: 1, detail: "1 mark returned." },
    [`POST ${STAFF}posts/9/take-down/`]: { ...STAFF_POST, taken_down: true },
  }, "#post/9");
  await it.click({ "data-action": "return" });
  assert.match(it.root.innerHTML, /1 mark returned\./);
  it.click({ "data-action": "ask-down" });
  assert.ok(!names().includes(`POST ${STAFF}posts/9/take-down/`));
  await it.click({ "data-action": "take-down" });
  assert.match(it.root.innerHTML, /Taken down\. Nobody at home can see it now\./);
  assert.doesNotMatch(it.root.innerHTML, /data-action="ask-down"/);
});

test("a stale token is asked for again, where the server gives only its own sentence", async () => {
  let first = true;
  const { it, names } = await staff({
    [`POST ${STAFF}posts/9/return/`]: () => {
      if (!first) return { returned: 1, detail: "1 mark returned." };
      first = false;
      return [403, { detail: "CSRF check Failed" }];
    },
  }, "#post/9");
  await it.click({ "data-action": "return" });
  assert.match(it.root.innerHTML, /1 mark returned\./);
  assert.equal(names().filter((n) => n === "GET /api/csrf/").length, 2);
});

test("somebody signed out, or with nothing here, is told which", async () => {
  const out = await staff({ [`GET ${STAFF}`]: [401, { detail: "no" }] }, "");
  assert.match(out.it.root.innerHTML, /href="\/\/school\.example\/staff-sign-in\/"/);
  const none = await staff({ [`GET ${STAFF}posts/9/`]: [404, { detail: "no" }] }, "#post/9");
  assert.match(none.it.root.innerHTML, /There is nothing for you here/);
});
