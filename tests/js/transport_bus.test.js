/**
 * The attendant's bus page (`docs/transport.md`, "The boarding check"): ticks made with no
 * signal go once when the phone is back, under the person who made them, at their own
 * school; and a pupil marked present and not on the bus is named before it leaves.
 *
 * Two schools throughout, on one phone: Musa is the attendant of Bus 1 at each, with the
 * same user id and the same bus id, so anything that crossed would be sent to the wrong one.
 */

import { test } from "node:test";
import assert from "node:assert/strict";

import { dayIn, mount, onlyTheNames, wayAt } from "../../static/transport-bus/app.js";
import { applied, bodyOf, enqueue, markSent, settle } from "../../static/transport-bus/outbox.js";
import { notOnTheBus } from "../../static/transport-bus/states.js";
import { forgetToken } from "../../static/web/http.js";
import { memoryStore, outboxesOf } from "../../static/web/store.js";
import { fakeRoot } from "./fake_dom.js";
import { memorySnapshots } from "./memory_snapshots.js";

const ST_MARYS = "st-marys.example.ng";
const GRACE = "grace.example.ng";
const MUSA = 5;
const BISI = 6;
const DAY = "2027-02-22";
const at = (clock, day = DAY) => new Date(`${day}T${clock}:00+01:00`);

const PEOPLE = {
  [ST_MARYS]: [[11, "Ada Obi"], [12, "Bola Ade"], [13, "Chidi Eze"]],
  [GRACE]: [[11, "Ngozi Bello"], [12, "Funmi Ojo"], [13, "Gbenga Sule"]],
};

const run = (host, direction, ticked, day) => ({
  list: {
    bus_id: 1, bus: "Bus 1", direction, day, count: 3, seats: 18, over: 0,
    routes: [{ name: "Panseke route", stops: [{
      name: "Panseke Junction", landmark: "By the bank", at: direction === "morning" ? "6:30 AM" : "3:30 PM",
      riders: PEOPLE[host].map(([id, student]) => ({ student_membership_id: id, student, class_name: "JSS 2A", guardian: "Mrs Obi", phone: "0803 111 2222" })),
    }] }],
  },
  ticked: [...ticked].map(([student_membership_id, row]) => ({ student_membership_id, ...row })),
});

/** One school's server: writes each key once, as `sync.receipts` does, and says what it holds. */
function school(host, { present = [11, 12], absent = [13], user = MUSA, buses = [{ id: 1, name: "Bus 1" }] } = {}) {
  const s = {
    host, user, buses, online: true, day: DAY, check: true, present, absent, posts: [], seenKeys: new Map(), writes: 0,
    held: { morning: new Map(), afternoon: new Map() }, dropAnswer: false, gone: [],
    fetch: async (url, options = {}) => {
      if (!s.online) throw new TypeError("Failed to fetch");
      const reply = (status, body) => ({ status, json: async () => body });
      if (url === "/api/csrf/") return reply(200, { csrf_token: "t" });
      if (url === "/api/transport/bus/") return reply(200, { buses: s.buses, boarding_check: s.check, user_id: s.user, full_name: s.user === MUSA ? "Musa" : "Bisi" });
      if (/^\/api\/transport\/bus\/\d+\/$/.test(url)) {
        return reply(200, {
          bus_id: 1, bus: "Bus 1", day: s.day, boarding_check: s.check, may_tick: true, present: s.present, absent: s.absent,
          morning: run(host, "morning", s.held.morning, s.day), afternoon: run(host, "afternoon", s.held.afternoon, s.day),
        });
      }
      if (url === "/api/transport/bus/1/boarding/" && options.method === "POST") {
        const body = JSON.parse(options.body);
        s.posts.push(body);
        if (!s.check) return reply(422, { detail: "The boarding check is switched off at your school." });
        if (!s.seenKeys.has(body.key)) {
          s.writes += 1;
          const here = body.ticks.filter((t) => !s.gone.includes(t.student_membership_id));
          s.held[body.direction] = applied(
            [...s.held[body.direction]].map(([id, row]) => ({ student_membership_id: id, ...row })),
            here.map((t) => ("boarded" in t ? { sid: t.student_membership_id, half: "boarded", value: t.boarded } : { sid: t.student_membership_id, half: "dropped", value: t.dropped })),
          );
          s.seenKeys.set(body.key, { saved: here.length, not_on_the_list: body.ticks.map((t) => t.student_membership_id).filter((id) => s.gone.includes(id)) });
        }
        // The write landed and the answer was lost on the way back: the phone cannot know.
        if (s.dropAnswer) {
          s.dropAnswer = false;
          throw new TypeError("Failed to fetch");
        }
        return reply(200, s.seenKeys.get(body.key));
      }
      throw new Error(`no stub for ${options.method || "GET"} ${url}`);
    },
  };
  return s;
}

/** Open the page as this phone would: its stores outlive the page. */
async function open(s, phone, { clock = () => at("15:20"), search = "" } = {}) {
  forgetToken();
  const root = fakeRoot({ timeZone: "Africa/Lagos", onSchool: "yes", portal: "app.example.ng" });
  const online = [];
  const later = [];
  const forms = [];
  const said = [];
  await mount(root, {
    fetchImpl: s.fetch, clock, host: s.host, search,
    openSnapshots: async () => phone.snapshots,
    openStore: async (name) => memoryStore(name, phone.shelf),
    whenOnline: (go) => online.push(go), schedule: (go) => later.push(go),
    signOutTarget: { addEventListener: (type, handler) => forms.push(handler) },
    confirmFn: (text) => said.push(text) && true, clearPages: async () => {},
    take: async (url) => ({ ok: true, name: "bus-1.pdf", url }),
  });
  return { root, later, said, back: async () => { for (const go of online) await go(); }, signOut: async () => {
    for (const handler of forms) await handler({ target: { action: "/sign-out/", submit() {} }, preventDefault() {} });
  } };
}

const phoneOf = () => ({ shelf: new Map(), snapshots: memorySnapshots() });
const tap = (root, sid, half = "boarded", value = "yes", name = "Ada Obi") =>
  root.click({ "data-action": "tick", "data-child": String(sid), "data-half": half, "data-value": value, "data-name": name });
const pressed = (root, sid, half = "boarded") =>
  new RegExp(`data-half="${half}" data-child="${sid}"[^>]*aria-pressed="true"`).test(root.innerHTML);
const waiting = (phone, s, user = MUSA) => phone.shelf.get(outboxesOf(s.host, user)[2]) || [];

test("ticks made with no signal are kept, survive a reload, and are sent once when the phone reconnects", async () => {
  const phone = phoneOf();
  for (const s of [school(ST_MARYS), school(GRACE)]) {
    let page = await open(s, phone);
    s.online = false;
    await tap(page.root, 11);
    await tap(page.root, 12);
    await tap(page.root, 11, "dropped");
    assert.equal(s.writes, 0, s.host);
    assert.match(page.root.innerHTML, /Kept on this phone/);

    page = await open(s, phone); // The phone was locked and the page loaded again, still with no signal.
    assert.match(page.root.innerHTML, /This is a copy from today/);
    assert.ok(pressed(page.root, 11) && pressed(page.root, 11, "dropped") && pressed(page.root, 12), s.host);

    s.online = true;
    await page.back();
    await page.back();
    assert.equal(s.posts.length, 1, `${s.host}: one run, one request`);
    assert.deepEqual(s.posts[0].ticks.map(({ at: when, ...t }) => t), [
      { student_membership_id: 11, boarded: true }, { student_membership_id: 12, boarded: true }, { student_membership_id: 11, dropped: true },
    ]);
    assert.ok(s.posts[0].ticks.every((t) => t.at.startsWith("2027-02-22T14:20")), "each with the time it was tapped");
    assert.deepEqual(waiting(phone, s), [], s.host);
    assert.ok(pressed(page.root, 11, "dropped"), s.host);
    assert.doesNotMatch(page.root.innerHTML, /Kept on this phone/);
  }
});

test("a send whose answer was lost goes again as the same request, and is written once", async () => {
  const phone = phoneOf();
  for (const s of [school(ST_MARYS), school(GRACE)]) {
    const page = await open(s, phone);
    s.dropAnswer = true;
    await tap(page.root, 11);
    assert.equal(s.writes, 1);
    assert.equal(waiting(phone, s).length, 1, "the phone cannot know it landed");
    await tap(page.root, 12); // Tapped while the first is unanswered: it waits its turn, in a request of its own.
    const [first, second, third] = s.posts;
    assert.deepEqual(second, first, `${s.host}: the same key and the same body`);
    assert.equal(s.writes, 2);
    assert.notEqual(third.key, first.key);
    assert.deepEqual(third.ticks.map((t) => t.student_membership_id), [12]);
    assert.deepEqual([...s.held.afternoon.keys()], [11, 12]);
    assert.deepEqual(waiting(phone, s), []);
  }
});

test("one school's ticks are never sent to the other, and one attendant's never under another's name", async () => {
  const phone = phoneOf();
  const [marys, grace] = [school(ST_MARYS), school(GRACE)];
  const page = await open(marys, phone);
  marys.online = false;
  await tap(page.root, 11);

  const theirs = await open(grace, phone);
  assert.equal(grace.posts.length, 0);
  assert.equal(pressed(theirs.root, 11), false);
  assert.doesNotMatch(theirs.root.innerHTML, /Ada Obi|Held for/);

  marys.online = true;
  marys.user = BISI;
  // Musa's page is still open behind the one Bisi signed in from: it asks who is signed in, and sends nothing.
  await page.back();
  assert.equal(marys.posts.length, 0, "Musa's page, Bisi's session");
  assert.equal(waiting(phone, marys).length, 1);
  const other = await open(marys, phone);
  assert.equal(marys.posts.length, 0, "Bisi is signed in; the ticks are Musa's");
  assert.match(other.root.innerHTML, /Held for Musa: 1 not sent yet/);
  marys.user = MUSA;
  await open(marys, phone);
  assert.equal(marys.writes, 1);
});

test("a pupil marked present and not boarded is named on the afternoon run until they are ticked", async () => {
  for (const s of [school(ST_MARYS), school(GRACE)]) {
    const [first, second, third] = PEOPLE[s.host].map(([, name]) => name);
    const { root } = await open(s, phoneOf());
    const flag = () => (/data-check="missing"[\s\S]*?<\/section>/.exec(root.innerHTML) || [""])[0];
    assert.ok(flag().includes(first) && flag().includes(second), s.host);
    assert.ok(!flag().includes(third), "absent from school, so not looked for");
    assert.match(flag(), /registers as they were today 15:20/);
    await tap(root, 11);
    assert.ok(!flag().includes(first) && flag().includes(second));
    await tap(root, 12);
    assert.equal(flag(), "");
    assert.match(root.innerHTML, /data-check="clear"/);
    await tap(root, 12, "boarded", "no");
    assert.ok(flag().includes(second), "ticked by mistake and taken back");
    await root.click({ "data-action": "way", "data-way": "morning" });
    assert.equal(flag(), "", "the morning run comes before the register");
  }
});

test("the flag works with no signal, from the registers the phone last saw", async () => {
  const phone = phoneOf();
  for (const s of [school(ST_MARYS), school(GRACE)]) {
    await open(s, phone);
    s.online = false;
    const { root } = await open(s, phone);
    assert.match(root.innerHTML, /data-check="missing"/, s.host);
    await tap(root, 11);
    await tap(root, 12);
    assert.match(root.innerHTML, /data-check="clear"/, s.host);
  }
});

test("a class with no register yet is said, and never counted as present or as absent", async () => {
  for (const s of [school(ST_MARYS, { present: [11], absent: [] }), school(GRACE, { present: [11], absent: [] })]) {
    const [, second, third] = PEOPLE[s.host].map(([, name]) => name);
    const { root } = await open(s, phoneOf());
    assert.match(root.innerHTML, new RegExp(`No register yet today for ${second}, ${third}`));
    const flagged = /data-check="missing"[\s\S]*?<ul>([\s\S]*?)<\/ul>/.exec(root.innerHTML)[1];
    assert.ok(!flagged.includes(second), s.host);
    s.present = [];
    const none = await open(s, phoneOf());
    assert.match(none.root.innerHTML, /No register is in yet today for anybody on this bus/);
    assert.doesNotMatch(none.root.innerHTML, /data-check="missing"/);
  }
});

test("a refusal and a pupil who has left the list are said, not lost", async () => {
  for (const s of [school(ST_MARYS), school(GRACE)]) {
    const phone = phoneOf();
    const { root } = await open(s, phone);
    s.check = false;
    await tap(root, 11);
    assert.match(root.innerHTML, /Not sent<\/span>The boarding check is switched off/);
    s.check = true;
    s.gone = [11];
    await root.click({ "data-action": "retry", "data-entry": `1:${DAY}:afternoon` });
    assert.match(root.innerHTML, /Not on this bus's list any more: Ada Obi/);
    await root.click({ "data-action": "dismiss", "data-entry": `1:${DAY}:afternoon` });
    assert.deepEqual(waiting(phone, s), []);
  }
});

test("yesterday's copy opens today as names only, and a page left open overnight files nothing under yesterday", async () => {
  const phone = phoneOf();
  for (const s of [school(ST_MARYS), school(GRACE)]) {
    s.held.afternoon.set(11, { boarded: true, dropped: true });
    let clock = at("15:20");
    const page = await open(s, phone, { clock: () => clock });
    assert.ok(pressed(page.root, 11));

    clock = at("15:20", "2027-02-23");
    s.day = "2027-02-23";
    s.held.afternoon = new Map();
    await tap(page.root, 12);
    assert.equal(s.posts.length, 0);
    assert.match(page.root.innerHTML, /This is today&#39;s list now|This is today's list now/);
    await tap(page.root, 12);
    assert.equal(s.posts[0].day, "2027-02-23");

    clock = at("15:20", "2027-02-24");
    s.online = false;
    const cold = await open(s, phone, { clock: () => clock });
    assert.match(cold.root.innerHTML, /24.Feb.2027/);
    assert.equal(pressed(cold.root, 12), false);
    assert.doesNotMatch(cold.root.innerHTML, /data-check="missing"/, "no register is known for that day");
  }
});

test("signing out says what waits on the phone, then clears it", async () => {
  const phone = phoneOf();
  for (const s of [school(ST_MARYS), school(GRACE)]) {
    const page = await open(s, phone);
    s.online = false;
    await tap(page.root, 11);
    await page.signOut();
    assert.match(page.said[0], /^1 mark, register or bus list on this phone has not been sent/);
    assert.deepEqual(waiting(phone, s), []);
  }
});

test("whoever may not tick is shown the ticks and no button, and with the check off there are none", async () => {
  for (const host of [ST_MARYS, GRACE]) {
    const s = school(host);
    const watching = { ...s, fetch: async (url, options) => {
      const answer = await s.fetch(url, options);
      if (!/bus\/1\/$/.test(url)) return answer;
      const body = await answer.json();
      return { status: 200, json: async () => ({ ...body, may_tick: false }) };
    } };
    s.held.afternoon.set(11, { boarded: true, dropped: false });
    const { root } = await open(watching, phoneOf());
    assert.doesNotMatch(root.innerHTML, /data-action="tick"/);
    assert.match(root.innerHTML, /pill-ok">Boarded/);
    s.check = false;
    const off = await open(s, phoneOf());
    assert.doesNotMatch(off.root.innerHTML, /Boarded|boarded|data-check/);
    assert.match(off.root.innerHTML, /tel:08031112222/);
  }
});

test("several buses are chosen from, a link opens the one it names, and names are escaped", async () => {
  const buses = [{ id: 1, name: "Bus <b>1</b>" }, { id: 2, name: "Bus 2" }];
  for (const host of [ST_MARYS, GRACE]) {
    const list = await open(school(host, { buses }), phoneOf());
    assert.match(list.root.innerHTML, /Which bus\?[\s\S]*Bus &lt;b&gt;1/);
    const straight = await open(school(host, { buses }), phoneOf(), { search: "?bus=1" });
    assert.match(straight.root.innerHTML, /data-state="run"/);
  }
});

test("the outbox: taking a tick back before it is sent leaves the last word, and a sent body is fixed", () => {
  const tapOf = (value) => ({ busId: 1, bus: "Bus 1", day: DAY, direction: "afternoon", sid: 11, name: "Ada", half: "boarded", value });
  let n = 0;
  const mint = () => `k${(n += 1)}`;
  let entries = enqueue([], tapOf(true), { mint });
  entries = enqueue(entries, tapOf(false), { mint });
  assert.deepEqual(bodyOf(entries[0]).ticks.map((t) => t.boarded), [false]);
  entries = markSent(entries, entries[0].id);
  const sent = JSON.stringify(bodyOf(entries[0]));
  entries = enqueue(entries, tapOf(true), { mint });
  assert.equal(JSON.stringify(bodyOf(entries[0])), sent);
  entries = settle(entries, entries[0].id, { landed: true, missing: [] }, { mint });
  assert.deepEqual(bodyOf(entries[0]).ticks.map((t) => t.boarded), [true]);
  assert.equal(entries[0].sent, false);
});

test("ticks add up as the school adds them: off means on, and not on means not off", () => {
  const row = (...ticks) => applied([], ticks).get(11);
  assert.deepEqual(row({ sid: 11, half: "dropped", value: true }), { boarded: true, dropped: true });
  assert.deepEqual(row({ sid: 11, half: "dropped", value: true }, { sid: 11, half: "boarded", value: false }), { boarded: false, dropped: false });
});

test("the day and the run are the school's, not the phone's", () => {
  assert.equal(dayIn("Africa/Lagos", new Date("2027-02-22T23:30:00Z")), "2027-02-23");
  assert.equal(wayAt("Africa/Lagos", new Date("2027-02-22T10:59:00Z")), "morning");
  assert.equal(wayAt("Africa/Lagos", new Date("2027-02-22T11:00:00Z")), "afternoon");
  const today = { day: DAY, present: [11], absent: [], morning: run(GRACE, "morning", [], DAY), afternoon: run(GRACE, "afternoon", [[11, { boarded: true, dropped: false }]], DAY) };
  assert.equal(onlyTheNames(today, DAY), today);
  assert.deepEqual(onlyTheNames(today, "2027-02-23").present, []);
  assert.deepEqual(notOnTheBus(today, applied([])).map((r) => r.student), ["Ngozi Bello"]);
});
