/**
 * "Shared files" (docs/file-share.md): the staff page, the form, and a parent's list.
 *
 * The rules (who may send to whom, who may open what) are the server's, and tested there.
 * This holds what the pages do with its answers: nothing is sent that is already known to
 * be too big, a photo goes up smaller than it was taken, a file finishing its upload does
 * not redraw the title somebody is typing, and what the server says reaches the person.
 */

import { beforeEach, test } from "node:test";
import assert from "node:assert/strict";

import { classify, MAX_BYTES, REFUSAL, uploadFile } from "../../static/shared/api.js";
import { mount } from "../../static/shared/app.js";
import { fitted, smaller } from "../../static/shared/photo.js";
import { joined, markOpened, receivedList, refused, sizeOf } from "../../static/shared/received.js";
import { audiencesFor, blankForm, filesPart, payloadOf, sendPage, titleFrom, whatIsMissing } from "../../static/shared/send.js";
import { openingsInWords, sentList, sharePage } from "../../static/shared/sent.js";
import { mount as mountFamily } from "../../static/shared-family/app.js";
import { forgetToken } from "../../static/web/http.js";
import { fakeRoot, fakeTarget } from "./fake_dom.js";

beforeEach(() => forgetToken());

const TEACHER = {
  can_send: true, is_staff: true, sees_everything: false, max_files: 5, storage: null, unread: 1,
  classes: [{ id: 4, name: "JSS 2A", section: "Junior secondary" }], no_class: "",
  roles: [{ value: "bursar", label: "Bursars" }],
  staff: [{ id: 9, name: "Mrs <Uche>", roles: "Teacher" }],
};
const RECEIVED = {
  more: false,
  shares: [{
    id: 1, title: "Exam <timetable>", message: "Bring\nit", sender: "Mr Tunde", sent_to: "Parents of JSS 2A",
    about: "Ada Obi", sent_at: "3 Jan 2027, 14:05", unread: true,
    files: [{ name: "Exam.pdf", file_type: "pdf", bytes: 2048, url: "/api/shared/files/abc/", opened: false }],
  }],
};
const LINE = {
  id: 7, title: "Circular", sent_to: "All staff", sender: "Mrs Head", mine: true, sent_at: "3 Jan 2027, 14:05",
  recipients: 4, opened: 1, withdrawn: false,
};
const SHARE = {
  ...LINE, message: "", files: [{ name: "Circular.pdf", file_type: "pdf", bytes: 100, opened: 1 }],
  opened_by: [{ name: "Mr A", about: "Bursar", openings: [{ file: "Circular.pdf", at: "4 Jan 2027, 09:00" }] }],
  not_opened_by: [{ name: "Mr B", about: "", openings: [] }, { name: "Mr C", about: "", openings: [] }],
  by_email: true, emails_sent: 3, emails_waiting: 0, reminders: [], cannot_remind: "", withdrawal: null,
};

/** A school that answers these routes and remembers what it was asked. */
function school(routes = {}) {
  const asked = [];
  const answers = {
    "GET /api/csrf/": { csrf_token: "t" },
    "GET /api/shared/": TEACHER,
    "GET /api/shared/received/?offset=0": RECEIVED,
    "GET /api/shared/sent/?offset=0": { shares: [LINE], more: false },
    ...routes,
  };
  const fetchImpl = async (url, options = {}) => {
    const name = `${options.method || "GET"} ${url}`;
    asked.push({ name, body: options.body, headers: options.headers });
    const given = answers[name];
    const answer = typeof given === "function" ? await given(options) : given;
    if (answer === undefined) throw new Error(`nobody answers ${name}`);
    const [status, body] = Array.isArray(answer) ? answer : [200, answer];
    return { status, json: async () => body };
  };
  return { fetchImpl, asked, names: () => asked.map((a) => a.name) };
}

/** A root whose `[data-part]` places can be found, which is what the form draws into. */
function page() {
  const root = fakeRoot({ portal: "school.example" });
  const parts = {};
  root.querySelector = (selector) => {
    const part = /data-part="(\w+)"/.exec(selector);
    if (part) return (parts[part[1]] = parts[part[1]] || { innerHTML: "" });
    return selector.includes("title") ? (root.titleBox = root.titleBox || { value: "" }) : null;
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
    submit: () => fire("submit", {}),
  };
}

const settle = () => new Promise((resolve) => setTimeout(resolve, 5));
const asIs = async (file) => file;

// -- what is drawn ---------------------------------------------------------------------

test("a received share says who it is from, marks what is new, and escapes what was typed", () => {
  const html = receivedList(RECEIVED);
  assert.match(html, /Exam &lt;timetable&gt; <span class="label label-brand">New<\/span>/);
  assert.match(html, /From Mr Tunde, 3 Jan 2027, 14:05\. Parents of JSS\u00a02A \(Ada Obi\)\./);
  assert.match(html, /href="\/api\/shared\/files\/abc\/"/);
  assert.match(html, /PDF, 2 KB/);
  assert.match(receivedList({ shares: [] }, { family: true }), /Nothing shared with you yet/);
});

test("following a link marks that file, and only that share, as opened", () => {
  const two = { more: false, shares: [RECEIVED.shares[0], { ...RECEIVED.shares[0], id: 2, files: [{ ...RECEIVED.shares[0].files[0], url: "/x/" }] }] };
  const after = markOpened(two, "/x/");
  assert.deepEqual(after.shares.map((s) => s.unread), [true, false]);
  assert.equal(two.shares[1].unread, true, "the answer itself is not changed");
});

test("a second page adds only what is not there already", () => {
  const got = joined({ shares: [{ id: 3 }, { id: 2 }], more: true }, { shares: [{ id: 2 }, { id: 1 }], more: false });
  assert.deepEqual(got, { shares: [{ id: 3 }, { id: 2 }, { id: 1 }], more: false });
});

test("each refusal has a page, and a parent is sent to the parents' door", () => {
  assert.match(refused(REFUSAL.NOT_HERE), /school&#39;s own address/);
  assert.match(refused(REFUSAL.EXPIRED, { portal: "s.example" }), /session has ended.*\/\/s\.example\/staff-sign-in\//s);
  assert.match(refused(REFUSAL.SIGNED_OUT, { portal: "s.example", family: true }), /\/\/s\.example\/sign-in\//);
  assert.match(refused(REFUSAL.BROKEN), /Something went wrong/);
});

test("what each answer means", () => {
  assert.deepEqual(classify({ status: 413, body: { detail: "Too big." } }), { ok: false, rejected: "Too big." });
  assert.equal(classify({ status: 404, body: { detail: "Not Found" } }).refusal, REFUSAL.NOT_HERE);
  assert.equal(classify({ status: 401, body: { code: "session_expired" } }).refusal, REFUSAL.EXPIRED);
  assert.equal(classify({ status: 401, body: null }).refusal, REFUSAL.SIGNED_OUT);
  assert.equal(classify({ status: 502, body: null }).refusal, REFUSAL.BROKEN);
  assert.deepEqual(classify({ status: 204, body: null }), { ok: true, body: {} });
});

test("the sender sees who opened it and when, who has not, and what can be done", () => {
  const html = sharePage(SHARE);
  assert.match(html, /1 of 4 opened it/);
  assert.match(html, /Not opened yet \(2\).*Mr B.*Mr C.*Opened \(1\).*Mr A.*4 Jan 2027, 09:00/s);
  assert.match(html, /Remind the 2 who have not opened it/);
  assert.match(html, /3 emails sent/);
  assert.match(sharePage(SHARE, { asking: true }), /cannot be undone/);

  const reminded = sharePage({ ...SHARE, cannot_remind: "A reminder can go once a day." });
  assert.doesNotMatch(reminded, /data-action="remind"/);
  assert.match(reminded, /once a day/);

  const gone = sharePage({ ...SHARE, withdrawn: true, withdrawal: { by: "Mrs Head", at: "5 Jan 2027, 10:00" } });
  assert.match(gone, /Withdrawn.*By Mrs Head, 5 Jan 2027, 10:00/s);
  assert.match(gone, /Mr A/, "the history stays");
  assert.doesNotMatch(gone, /data-action="(remind|ask-withdraw)"/);
});

test("an opening is said once a file, with how many more times", () => {
  const openings = [{ file: "a", at: "1" }, { file: "b", at: "2" }, { file: "a", at: "3" }, { file: "a", at: "4" }];
  assert.deepEqual(openingsInWords(openings, true), ["a: 1, and 2 more times", "b: 2"]);
  assert.deepEqual(openingsInWords(openings.slice(0, 1), false), ["1"]);
});

test("the principal's list says who sent each, and an empty one offers the form", () => {
  const list = { shares: [{ ...LINE, mine: false }], more: true };
  assert.match(sentList(list, { everybody: true }), /by Mrs Head.*1 of 4 opened.*Show older/s);
  assert.doesNotMatch(sentList(list), /by Mrs Head/);
  assert.match(sentList({ shares: [] }), /data-action="send"/);
});

// -- the form -------------------------------------------------------------------------------

test("a teacher of one class starts with its parents chosen", () => {
  const form = blankForm(TEACHER);
  assert.equal(form.audience, "parents");
  assert.deepEqual(form.classes, [4]);
  const html = sendPage(form, TEACHER);
  assert.match(html, /Take a photo<input type="file"[^>]*capture="environment"/);
  assert.match(html, /name="classes" value="4" checked/);
  assert.ok(html.indexOf("Take a photo") < html.indexOf("Title"), "the photo comes first");
});

test("a teacher with no class is offered staff only, and told where classes are set", () => {
  const none = { ...TEACHER, classes: [], no_class: "To send to parents, you need a class you teach this term." };
  assert.deepEqual(audiencesFor(none).map(([v]) => v), ["all_staff", "roles", "staff"]);
  assert.match(sendPage(blankForm(none), none), /you need a class you teach this term/);
  assert.equal(audiencesFor({ ...TEACHER, sees_everything: true })[0][0], "all_staff");
});

test("classes are listed under their sections, and one section needs no heading", () => {
  const every = {
    ...TEACHER,
    classes: [
      { id: 1, name: "Nursery 2", section: "Nursery" }, { id: 2, name: "Primary 3A", section: "Primary" },
      { id: 3, name: "Primary 3B", section: "Primary" }, ...TEACHER.classes,
    ],
  };
  const html = sendPage(blankForm(every), every);
  assert.deepEqual([...html.matchAll(/<legend>([^<]+)<\/legend>/g)].map((m) => m[1]),
    ["Who is it for?", "Which classes?", "Nursery", "Primary", "Junior secondary"]);
  const primary = html.slice(html.indexOf("<legend>Primary"), html.indexOf("<legend>Junior"));
  assert.deepEqual([...primary.matchAll(/name="classes" value="(\d+)"/g)].map((m) => m[1]), ["2", "3"]);
  assert.doesNotMatch(sendPage(blankForm(TEACHER), TEACHER), /Junior secondary/);
});

test("a section with nothing sent says where the rest is", () => {
  assert.match(sentList({ shares: [], section: "Primary" }), /Nothing shared for Primary yet/);
  assert.match(sentList({ shares: [] }), /Nothing shared yet/);
});

test("what is missing is said before anything is sent, and only the chosen half goes", () => {
  const ready = { id: 1, key: "k", name: "a.pdf", state: "ready" };
  const form = { ...blankForm(TEACHER), staff: [9] };
  assert.match(whatIsMissing(form), /photo or choose a file/);
  assert.match(whatIsMissing({ ...form, files: [ready] }), /title/);
  assert.match(whatIsMissing({ ...form, files: [{ ...ready, state: "refused" }], title: "T" }), /Remove the file/);
  assert.match(whatIsMissing({ ...form, files: [ready], title: "T", classes: [] }), /class/);
  assert.equal(whatIsMissing({ ...form, files: [ready], title: "T" }), "");
  const payload = payloadOf({ ...form, files: [ready], title: "T" });
  assert.deepEqual([payload.classes, payload.staff, payload.files], [[4], [], [{ key: "k", name: "a.pdf" }]]);
});

test("a document's name is its title, and a camera's is not", () => {
  assert.equal(titleFrom("First_term scheme of work.docx"), "First term scheme of work");
  for (const name of ["IMG_2041.jpg", "image.jpg", "20270103_140512.jpg", "Screenshot 2027-01-03 at 10.11.12.png", "scan.pdf", "Document (3).pdf"]) {
    assert.equal(titleFrom(name), "", name);
  }
});

test("five files, and then no more can be picked", () => {
  const files = Array.from({ length: 5 }, (_, id) => ({ id, name: `${id}.pdf`, state: "ready", file_type: "pdf", bytes: 1 }));
  assert.doesNotMatch(filesPart({ files }), /type="file"/);
  assert.match(filesPart({ files: files.slice(1) }), /type="file"/);
  assert.equal(sizeOf(20 * 1024 * 1024), "20.0 MB");
});

// -- the photo --------------------------------------------------------------------------------

const canvasOf = (size, seen = {}) => () => ({
  getContext: () => ({ fillRect() {}, drawImage() {} }),
  toBlob(done, type) {
    Object.assign(seen, { width: this.width, height: this.height, type });
    done({ size, type });
  },
});

test("a big photo is drawn smaller, the right way up, and one that cannot be is sent as it is", async () => {
  const photo = { type: "image/jpeg", size: 9e6, name: "p.jpg" };
  const seen = {};
  const decode = async (_, options) => ({ width: 3000, height: 4000, ...(assert.equal(options.imageOrientation, "from-image"), {}) });
  assert.equal((await smaller(photo, { decode, canvas: canvasOf(4e5, seen) })).size, 4e5);
  assert.deepEqual(seen, { width: 1500, height: 2000, type: "image/jpeg" });
  assert.equal(await smaller(photo, { decode, canvas: canvasOf(9.5e6) }), photo, "never a bigger one");
  assert.equal(await smaller(photo, { decode: async () => { throw new Error("no"); } }), photo);
  const heic = { type: "image/heic", size: 100 };
  assert.equal((await smaller(heic, { decode, canvas: canvasOf(200) })).size, 200, "a type the school cannot take is always redrawn");
  const pdf = { type: "application/pdf", size: 9e6 };
  assert.equal(await smaller(pdf, { decode }), pdf);
  assert.deepEqual(fitted(800, 600), { width: 800, height: 600 });
});

// -- the page at work ---------------------------------------------------------------------------

test("the file is the whole body of a PUT, and a stale token is asked for again once", async () => {
  const blob = { size: 10 };
  let first = true;
  const { fetchImpl, asked, names } = school({
    "PUT /api/shared/uploads/": () => {
      if (!first) return [201, { key: "k", state: "ready" }];
      first = false;
      return [403, { code: "csrf_failed", detail: "no" }];
    },
  });
  assert.equal((await uploadFile({ blob, fetchImpl })).body.key, "k");
  assert.deepEqual(names(), ["GET /api/csrf/", "PUT /api/shared/uploads/", "GET /api/csrf/", "PUT /api/shared/uploads/"]);
  assert.equal(asked[1].body, blob);
  assert.equal(asked[1].headers["Content-Type"], "application/octet-stream");
});

test("photo, title, share: the file is checked while the title is typed, and the title is not redrawn", async () => {
  let checks = 0;
  const { fetchImpl, asked } = school({
    "PUT /api/shared/uploads/": [201, { key: "k", state: "checking", file_type: "", bytes: 5, problem: "" }],
    "GET /api/shared/uploads/k/": () => ({ key: "k", state: (checks += 1) > 1 ? "ready" : "checking", file_type: "jpg", bytes: 4096, problem: "" }),
    "POST /api/shared/": [201, { id: 8, detail: "Shared with 2 parents." }],
  });
  const it = page();
  await mount(it.root, { fetchImpl, shrink: asIs, wait: async () => {} });
  assert.match(it.root.innerHTML, /Shared with me \(1 new\)/);
  it.click({ "data-action": "send" });
  const drawn = it.root.innerHTML;
  it.pick("photo", [{ name: "image.jpg", size: 5000, type: "image/jpeg" }]);
  it.type("title", "Homework");
  await settle();
  assert.equal(it.root.innerHTML, drawn, "only the parts that changed are drawn again");
  assert.match(it.parts.files.innerHTML, /Photo, 4 KB\. Ready/);
  await it.submit();
  const sent = JSON.parse(asked.find((a) => a.name === "POST /api/shared/").body);
  assert.deepEqual([sent.title, sent.audience, sent.classes, sent.files], ["Homework", "parents", [4], [{ key: "k", name: "image.jpg" }]]);
  assert.match(it.root.innerHTML, /Shared with 2 parents\./);
  assert.match(it.root.innerHTML, /data-tab="sent" aria-pressed="true"/);
});

test("a file past 20 MB is refused without being sent", async () => {
  const { fetchImpl, names } = school();
  const it = page();
  await mount(it.root, { fetchImpl, shrink: asIs });
  it.click({ "data-action": "send" });
  it.pick("files", [{ name: "big.pdf", size: MAX_BYTES + 1, type: "application/pdf" }]);
  await settle();
  assert.match(it.parts.files.innerHTML, /bigger than 20 MB/);
  assert.ok(!names().some((n) => n.startsWith("PUT")));
});

test("the server's refusal of a file, and of the share, is said on the form", async () => {
  const { fetchImpl } = school({
    "PUT /api/shared/uploads/": [422, { detail: "That kind of file cannot be shared." }],
  });
  const it = page();
  await mount(it.root, { fetchImpl, shrink: asIs });
  it.click({ "data-action": "send" });
  it.pick("files", [{ name: "Notes.pdf", size: 10, type: "application/pdf" }]);
  assert.equal(it.root.titleBox.value, "Notes", "a document names the share");
  await settle();
  assert.match(it.parts.files.innerHTML, /cannot be shared/);
  await it.submit();
  assert.match(it.parts.end.innerHTML, /Remove the file that could not be used/);
});

test("leaving the form takes back what was uploaded", async () => {
  const { fetchImpl, names } = school({
    "PUT /api/shared/uploads/": [201, { key: "k", state: "ready", file_type: "pdf", bytes: 5, problem: "" }],
    "DELETE /api/shared/uploads/k/": [204, null],
  });
  const it = page();
  await mount(it.root, { fetchImpl, shrink: asIs });
  it.click({ "data-action": "send" });
  it.pick("files", [{ name: "a.pdf", size: 10, type: "application/pdf" }]);
  await settle();
  await it.click({ "data-action": "home" });
  assert.ok(names().includes("DELETE /api/shared/uploads/k/"));
});

test("remind and withdraw say what happened, and what was refused", async () => {
  let refuse = false;
  const { fetchImpl } = school({
    "GET /api/shared/sent/7/": SHARE,
    "POST /api/shared/sent/7/remind/": () => (refuse ? [409, { detail: "Once a day." }] : { detail: "2 reminders will go out by email." }),
    "POST /api/shared/sent/7/withdraw/": { ...SHARE, withdrawn: true, withdrawal: { by: "Mrs Head", at: "now" } },
  });
  const it = page();
  await mount(it.root, { fetchImpl });
  await it.click({ "data-action": "show", "data-share": "7" });
  await it.click({ "data-action": "remind" });
  assert.match(it.root.innerHTML, /2 reminders will go out/);
  refuse = true;
  await it.click({ "data-action": "remind" });
  assert.match(it.root.innerHTML, /class="problem" role="alert">Once a day\./);
  it.click({ "data-action": "ask-withdraw" });
  await it.click({ "data-action": "withdraw" });
  assert.match(it.root.innerHTML, /Nobody can open it now/);
});

test("somebody with no part here, and a bursar, see what they should", async () => {
  const nobody = page();
  await mount(nobody.root, { fetchImpl: school({ "GET /api/shared/": [404, { detail: "Not Found" }] }).fetchImpl });
  assert.match(nobody.root.innerHTML, /No shared files here/);

  const bursar = page();
  await mount(bursar.root, { fetchImpl: school({ "GET /api/shared/": { ...TEACHER, can_send: false, classes: [], roles: [], staff: [] } }).fetchImpl });
  assert.doesNotMatch(bursar.root.innerHTML, /Share a file/);
  assert.match(bursar.root.innerHTML, /Exam &lt;timetable&gt;/);
});

test("a parent's page is their list, and older ones on asking", async () => {
  const { fetchImpl } = school({
    "GET /api/shared/received/?offset=0": { ...RECEIVED, more: true },
    "GET /api/shared/received/?offset=1": { shares: [{ ...RECEIVED.shares[0], id: 9, title: "Older" }], more: false },
  });
  const it = page();
  await mountFamily(it.root, { fetchImpl });
  assert.match(it.root.innerHTML, /Files from the school.*Back to report cards.*Show older/s);
  await it.click({ "data-action": "older-received" });
  assert.match(it.root.innerHTML, /Older/);
  assert.doesNotMatch(it.root.innerHTML, /Show older/);
});
