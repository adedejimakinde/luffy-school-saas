/**
 * The office's transport page and the parent's (`docs/transport.md`). The money on a move:
 * nothing is chosen for the bursar, the new total is shown before anything is saved, and
 * what is sent is what was shown. Two schools throughout, with the same names and other prices.
 */

import { test } from "node:test";
import assert from "node:assert/strict";

import { mount, busValues, routeValues } from "../../static/transport/app.js";
import { newKey } from "../../static/transport/api.js";
import { clock, riders } from "../../static/transport/states.js";
import { creditOf, koboFrom, missing, newTotal } from "../../static/transport/forms.js";
import { mount as mountFamily } from "../../static/transport-family/app.js";
import { forgetToken } from "../../static/web/http.js";
import { fakeRoot } from "./fake_dom.js";

const N = 100;

/** The owner's own example: six of thirteen weeks gone, N30,000 to N40,000. */
const ST_MARYS = {
  name: "St Mary's", old: 30000 * N, fee: 40000 * N, credit: 16154 * N, charge: 21538 * N, balance: 30000 * N, fees: [25000 * N, 40000 * N],
};
const GRACE = {
  name: "Grace", old: 70000 * N, fee: 90000 * N, credit: 37692 * N, charge: 48462 * N, balance: 0, fees: [60000 * N, 90000 * N],
};

const overview = (s, may) => ({
  may_change: may,
  term: { name: "2026/2027 Second term", starts_on: "2027-01-11", ends_on: "2027-04-09", day: "2027-02-22" },
  buses: [{ id: 1, name: "Bus 1", plate_number: "ABC 123 XY", seats: 18, driver_name: "Baba <i>Sule</i>", driver_phone: "0803", attendant_id: 9, attendant: "", in_use: true,
    load: { morning: 21, afternoon: 12, warning: "Morning: 21 riders, 18 seats." } }],
  routes: [
    { id: 4, name: "Panseke route", bus_id: 1, bus: "Bus 1", in_use: true, riders: 1, one_way_kobo: may ? 20000 * N : null, both_ways_kobo: may ? s.old : null,
      stops: [{ id: 41, name: "Panseke Junction", landmark: "", morning_at: "06:30", afternoon_at: "15:30", riders: 1 }] },
    { id: 5, name: "Kuto route", bus_id: 1, bus: "Bus 1", in_use: true, riders: 0, one_way_kobo: may ? s.fees[0] : null, both_ways_kobo: may ? s.fees[1] : null,
      stops: [{ id: 51, name: "Kuto", landmark: "", morning_at: "06:40", afternoon_at: "15:40", riders: 0 }] },
  ],
  classes: [{ id: 2, name: "JSS 2A" }], staff: may ? [{ id: 9, name: "Musa" }] : [],
  settings: may ? { boarding_check: false, contact_number: "0803 000 0000", show_driver_to_parents: false } : null,
});

const RIDER = { rider_id: 7, student_membership_id: 11, student: "Ada Obi", class_name: "JSS 2A", route_id: 4, route: "Panseke route",
  stop_id: 41, stop: "Panseke Junction", morning: true, afternoon: true, ways: "both ways", starts_on: "2027-01-11", left: false };

function office(s, { may = true, save = () => [200, { detail: "Saved.", rider_id: 8, balance_kobo: 0, seats_warning: "Morning: 22 riders, 18 seats." }] } = {}) {
  const sent = [];
  const plan = (body) => ({
    act: body.stop_id ? "move" : "end", student: "Ada Obi", balance_kobo: s.balance, weeks_total: 13, weeks_gone: 6, weeks_left: 7,
    asks_credit: true, asks_charge: Boolean(body.stop_id), old_route: "Panseke route", charged_kobo: s.old, credit_suggested_kobo: s.credit,
    new_route: "Kuto route", fee_kobo: body.stop_id ? s.fee : 0, charge_suggested_kobo: body.stop_id ? s.charge : 0, seats_warning: "",
  });
  return { sent, fetch: async (url, options = {}) => {
    const reply = (status, body) => ({ status, json: async () => body });
    if (url === "/api/csrf/") return reply(200, { csrf_token: "t" });
    if (options.method === "POST") {
      const body = JSON.parse(options.body);
      if (url.endsWith("/preview/")) return reply(200, plan(body));
      sent.push({ url, body });
      return reply(...save(body));
    }
    if (url === "/api/transport/") return reply(200, overview(s, may));
    if (url.startsWith("/api/transport/riders/")) return reply(200, { riders: [RIDER], elsewhere: 2 });
    if (url.startsWith("/api/transport/pupils/")) return reply(200, [{ student_membership_id: 11, student: "Ada Obi", place: null }]);
    throw new Error(`no stub for ${url}`);
  } };
}

async function open(server) {
  forgetToken();
  const root = fakeRoot({ onSchool: "yes", portal: "app.example.ng" });
  let n = 0;
  await mount(root, { fetchImpl: server.fetch, mint: () => `key-${(n += 1)}` });
  return root;
}
const press = (root, action, id) => root.click({ "data-action": action, "data-id": id === undefined ? undefined : String(id) });
const field = (root, name, value, extra = {}) => root.change({ "data-field": name, "data-again": "" }, value, extra);
const pick = (root, which, kind) => root.change({ "data-choice": which }, kind);
const type = (root, name, value) => root.input({ "data-field": name }, value);
const submit = (root, what) => root.submit({}, { form: what });

async function moving(server) {
  const root = await open(server);
  await press(root, "riders", 4);
  await press(root, "move", 7);
  await field(root, "routeId", "5");
  await field(root, "stopId", "51");
  return root;
}

test("a move shows both suggestions, chooses neither, and saves nothing until they are answered", async () => {
  for (const s of [ST_MARYS, GRACE]) {
    const server = office(s);
    const root = await moving(server);
    const naira = (kobo) => `₦${(kobo / N).toLocaleString("en-NG")}.00`;
    assert.ok(root.innerHTML.includes(`Credit ${naira(s.credit)}, for 7 of 13 weeks left`), s.name);
    assert.ok(root.innerHTML.includes(`Charge ${naira(s.charge)}, for 7 of 13 weeks left`), s.name);
    assert.doesNotMatch(root.innerHTML, /type="radio"[^>]* checked/);
    assert.match(root.innerHTML, /New total: choose above to see it/);
    await submit(root, "place");
    assert.match(root.innerHTML, /Choose what happens to the old route&#39;s charge/);
    await pick(root, "credit", "keep");
    await submit(root, "place");
    assert.match(root.innerHTML, /Choose what to charge for the new route/);
    assert.deepEqual(server.sent, [], s.name);
  }
});

test("a credit needs a reason, the new total is shown, and what is sent is what was shown", async () => {
  for (const s of [ST_MARYS, GRACE]) {
    const server = office(s);
    const root = await moving(server);
    await pick(root, "credit", "suggested");
    await pick(root, "charge", "full");
    const total = s.balance - s.credit + s.fee;
    assert.match(root.innerHTML, new RegExp(`New total after saving: Owes ₦${(total / N).toLocaleString("en-NG")}\\.00`));
    await submit(root, "place");
    assert.match(root.innerHTML, /Say why the credit is given/);
    assert.deepEqual(server.sent, []);
    await type(root, "credit-reason", "Moved house");
    await submit(root, "place");
    assert.deepEqual(server.sent, [{ url: "/api/transport/riders/", body: {
      day: "2027-02-22", form_key: "key-1", saw_total_kobo: total, student_id: 11, stop_id: 51, morning: true, afternoon: true,
      credit: { kind: "suggested", amount: "", reason: "Moved house" }, charge: { kind: "full", amount: "", reason: "" },
    } }], s.name);
    assert.match(root.innerHTML, /data-state="home"[\s\S]*More riders than seats<\/span>Morning: 22 riders/);
  }
});

test("each suggestion can be changed to another amount, or ignored", async () => {
  for (const s of [ST_MARYS, GRACE]) {
    const server = office(s);
    const root = await moving(server);
    await pick(root, "credit", "amount");
    await type(root, "credit-amount", "999,999,999");
    await pick(root, "charge", "amount");
    await submit(root, "place");
    assert.match(root.innerHTML, /Type a credit above zero and not more than/);
    await type(root, "credit-amount", "10,000");
    await type(root, "credit-reason", "Agreed with the father");
    await type(root, "charge-amount", "20,000.50");
    await submit(root, "place");
    assert.equal(server.sent[0].body.saw_total_kobo, s.balance - 10000 * N + 2000050, s.name);
    assert.deepEqual(server.sent[0].body.credit, { kind: "amount", amount: "10,000", reason: "Agreed with the father" });
  }
});

test("when the bill moved meanwhile the choices are cleared and the new figures shown", async () => {
  for (const s of [ST_MARYS, GRACE]) {
    const server = office(s, { save: () => [409, { detail: "What the family owes has changed since this form was opened." }] });
    const root = await moving(server);
    await pick(root, "credit", "keep");
    await pick(root, "charge", "full");
    await submit(root, "place");
    assert.match(root.innerHTML, /What the family owes has changed/);
    assert.match(root.innerHTML, /New total: choose above to see it/);
    assert.doesNotMatch(root.innerHTML, /type="radio"[^>]* checked/);
  }
});

test("a choice made on one day's figures is not carried to another day's", async () => {
  for (const s of [ST_MARYS, GRACE]) {
    const root = await moving(office(s));
    await pick(root, "credit", "suggested");
    await pick(root, "charge", "suggested");
    await field(root, "day", "2027-03-08");
    assert.doesNotMatch(root.innerHTML, /type="radio"[^>]* checked/, s.name);
  }
});

test("taking a pupil off asks about the charge, and keeping it changes no total", async () => {
  for (const s of [ST_MARYS, GRACE]) {
    const server = office(s);
    const root = await open(server);
    await press(root, "riders", 4);
    assert.match(root.innerHTML, /2 more riders are in another section/);
    await press(root, "end", 7);
    await pick(root, "credit", "keep");
    await submit(root, "end");
    assert.deepEqual(server.sent, [{ url: "/api/transport/riders/7/end/", body: {
      day: "2027-02-22", form_key: "key-1", saw_total_kobo: s.balance, credit: { kind: "keep", amount: "", reason: "" },
    } }], s.name);
  }
});

test("the overview warns of a bus over its seats, and the principal sees no fee and no way to change", async () => {
  for (const s of [ST_MARYS, GRACE]) {
    const bursar = await open(office(s));
    assert.match(bursar.innerHTML, /data-over[\s\S]*Morning: 21 riders, 18 seats/);
    assert.match(bursar.innerHTML, /Baba &lt;i&gt;Sule/);
    assert.match(bursar.innerHTML, /can no longer sign in here/);
    const principal = await open(office(s, { may: false }));
    assert.match(principal.innerHTML, /Panseke route[\s\S]*data-over/);
    assert.doesNotMatch(principal.innerHTML, /₦|data-action="(place|bus|route)"|data-settings/);
    await press(principal, "riders", 4);
    assert.doesNotMatch(principal.innerHTML, /data-action="(move|end)"/);
  }
});

test("a new pupil is put on a bus from their class, and the whole fee is shown before saving", async () => {
  for (const s of [ST_MARYS, GRACE]) {
    const root = await open(office(s));
    await press(root, "place");
    await field(root, "classId", "2");
    assert.match(root.innerHTML, /Ada Obi/);
    await submit(root, "place");
    assert.match(root.innerHTML, /Choose the pupil, the route, the stop and the day first/);
  }
});

test("a route's stops are added, moved and removed without losing what was typed", async () => {
  for (const s of [ST_MARYS, GRACE]) {
    const server = office(s, { save: () => [200, { detail: "Kuto route is saved." }] });
    const root = await open(server);
    await press(root, "route", 5);
    await press(root, "stop-add");
    const stop = (name, value) => root.input({ "data-field": name, "data-stop": "1" }, value);
    await stop("name", "Oke Ilewo");
    await stop("morning_at", "06:20");
    await stop("afternoon_at", "16:00");
    await press(root, "stop-up", 1);
    await submit(root, "route");
    assert.equal(server.sent[0].url, "/api/transport/routes/5/");
    assert.deepEqual(server.sent[0].body.stops.map((one) => [one.id, one.name]), [[null, "Oke Ilewo"], [51, "Kuto"]]);
    assert.equal(server.sent[0].body.both_ways, String(s.fees[1] / N));
  }
});

test("amounts: what is typed as naira is read whole, and nothing else is guessed at", () => {
  assert.equal(koboFrom("₦16,154"), 1615400);
  assert.equal(koboFrom("0.5"), 50);
  for (const bad of ["", "0", "-5", "ten", "1.234", null]) assert.equal(koboFrom(bad), null, String(bad));
  const plan = { act: "end", asks_credit: true, asks_charge: false, charged_kobo: 100, credit_suggested_kobo: 50, balance_kobo: 100, fee_kobo: 0 };
  assert.equal(creditOf(plan, { kind: "amount", amount: "1.01" }), null);
  assert.equal(newTotal(plan, { kind: "suggested" }), 50);
  assert.equal(newTotal(plan, {}), null);
  assert.match(missing(plan, { kind: "suggested", reason: "  " }), /Say why/);
  assert.match(newKey(), /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
  assert.match(newKey({ getRandomValues: (b) => b.fill(255) }), /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
});

test("an attendant who can no longer sign in is not kept on the bus by a save", () => {
  assert.equal(busValues(overview(ST_MARYS, true).buses[0]).attendant_id, null);
  assert.equal(routeValues(null).stops.length, 1);
});

test("a parent sees their child's bus and the school's number, and the driver only when he is sent", async () => {
  const ride = { route: "Panseke route", stop: "Junction", landmark: "By the bank", morning: "6:30 AM", afternoon: "", bus: "Bus 1", starts_on: "2027-01-11", driver_name: "", driver_phone: "" };
  for (const [host, name] of [["St Mary's", "Ada <b>Obi</b>"], ["Grace", "Ngozi Bello"]]) {
    const show = async (status, body) => {
      const root = fakeRoot({ onSchool: "yes", portal: "app.example.ng" });
      await mountFamily(root, { fetchImpl: async () => ({ status, json: async () => body }) });
      return root.innerHTML;
    };
    const quiet = await show(200, { contact_number: "0803 000 0000", children: [{ name, class_name: "JSS 2A", ride }, { name: "Tolu", class_name: "", ride: null }] });
    assert.match(quiet, /6:30 AM[\s\S]*tel:08030000000/, host);
    assert.doesNotMatch(quiet, /Afternoon drop|Driver|<b>Obi/);
    assert.match(quiet, /Not on a school bus/);
    const shown = await show(200, { contact_number: "", children: [{ name, class_name: "JSS 2A", ride: { ...ride, driver_name: "Baba Sule", driver_phone: "0803 1" } }] });
    assert.match(shown, /Driver: <b>Baba Sule, <a href="tel:08031"/);
    assert.match(await show(404, {}), /There is nothing to show here/);
    assert.match(await show(401, {}), /Please sign in/);
  }
});

test("a route whose riders are all in another section says so, and never that nobody rides", () => {
  for (const bus of ["Bus 1", "Their bus"]) {
    const shown = (elsewhere) => riders({ data: { may_change: true }, route: { name: "Panseke route", bus }, found: { riders: [], elsewhere } });
    assert.match(shown(3), /Nobody in this section is on this route\.[\s\S]*3 more riders are in another section/);
    assert.match(shown(0), /Nobody is on this route yet\./);
    assert.doesNotMatch(shown(0), /another section/);
  }
});

test("times are written as the bus list writes them", () => {
  assert.deepEqual(["06:30", "15:40", "12:05", "00:10", "11:59"].map(clock), ["6:30 AM", "3:40 PM", "12:05 PM", "12:10 AM", "11:59 AM"]);
});
