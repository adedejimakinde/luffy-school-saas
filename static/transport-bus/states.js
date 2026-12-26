/** Every screen of the bus page, as strings (`docs/transport.md`, "The boarding check"). */

import { dayFirst, esc } from "../web/html.js";
import { heldNote } from "../web/offline.js";
import { asOfText, copyNote } from "../web/snapshots.js";
import { REFUSAL } from "./api.js";
import { REPORT, applied, runId } from "./outbox.js";

const page = (name, title, text) =>
  `<section class="state state-${name}" data-state="${name}"><h1>${title}</h1><p>${text}</p></section>`;

export function refusal(step, { portal = "" } = {}) {
  const signIn = portal ? `<a href="//${esc(portal)}/staff-sign-in/">Sign in again</a>` : "Go back to the sign-in page you came from.";
  if (step === REFUSAL.NOT_YOURS) {
    return page("not-yours", "No bus names you as its attendant",
      "The bus list is for the attendant of each bus. If that should be you, ask the school office to put your name on the bus.");
  }
  if (step === REFUSAL.WRONG_HOST) {
    return page("wrong-host", "The bus list is on your school's own web address",
      "This page is open on the sign-in site. Open it again from your school's own address.");
  }
  if (step === REFUSAL.EXPIRED) return page("signed-out", "Your session has ended", signIn);
  if (step === REFUSAL.SIGNED_OUT) return page("signed-out", "Please sign in", signIn);
  return page("broken", "This page is not working", "Please try again in a few minutes, and tell the school office if it goes on.");
}

export function choose({ buses = [], asOf = null }, { timeZone, now, held = [] } = {}) {
  return [
    '<section class="state" data-state="choose"><h1>Bus list</h1>', copyNote(asOf, { timeZone, now }), heldNote(held),
    buses.length
      ? `<h2>Which bus?</h2><div class="card"><ul class="list-rows">${buses.map((b) =>
        `<li><button type="button" class="list-row bus-choice" data-action="open" data-bus="${esc(b.id)}"><span class="list-row-title">${esc(b.name)}</span></button></li>`).join("")}</ul></div>`
      : '<p class="blank">The school has no bus in use yet.</p>',
    "</section>",
  ].join("");
}

const linesOf = (run) => run.list.routes.flatMap((route) => route.stops.flatMap((stop) => stop.riders.map((r) => ({ ...r, stop: stop.name }))));

/** Who was marked present today, rides home on this bus, and is not on it yet. */
export function notOnTheBus(today, ticks) {
  const present = new Set(today.present);
  return linesOf(today.afternoon).filter((r) => present.has(r.student_membership_id) && !(ticks.get(r.student_membership_id) || {}).boarded);
}

/** What the attendant is told before the afternoon run, with when its registers were read. */
function beforeItLeaves(today, ticks, seenAt) {
  const missing = notOnTheBus(today, ticks);
  const marked = new Set([...today.present, ...today.absent]);
  const unmarked = linesOf(today.afternoon).filter((r) => !marked.has(r.student_membership_id));
  const noRegister = unmarked.length && unmarked.length === linesOf(today.afternoon).length
    ? "<p>No register is in yet today for anybody on this bus.</p>"
    : unmarked.length ? `<p>No register yet today for ${unmarked.map((r) => esc(r.student)).join(", ")}. Ask their class teacher whether they came.</p>` : "";
  const read = `<p class="quiet">From the registers as they were ${esc(seenAt)}. Press Refresh for newer ones.</p>`;
  if (missing.length) {
    return `<section class="card bus-check" data-check="missing" role="alert"><h2><span class="label label-stop">Before the bus leaves</span></h2>` +
      `<p>Marked present in school today and not on the bus:</p><ul>${missing.map((r) =>
        `<li><b>${esc(r.student)}</b>, ${esc(r.class_name)}, for ${esc(r.stop)}</li>`).join("")}</ul>${noRegister}${read}</section>`;
  }
  const some = linesOf(today.afternoon).some((r) => today.present.includes(r.student_membership_id));
  if (!some && !noRegister) return "";
  return `<section class="card bus-check" data-check="clear">${some
    ? "<p><span class=\"label label-ok\">On the bus</span>Everybody marked present in school today is on the bus.</p>" : ""}${noRegister}${read}</section>`;
}

function rider(r, { today, ticks, may, direction }) {
  const on = ticks.get(r.student_membership_id) || {};
  const absent = today.absent.includes(r.student_membership_id);
  const tick = (half, label) => may
    ? `<button type="button" data-action="tick" data-half="${half}" data-child="${esc(r.student_membership_id)}" data-name="${esc(r.student)}" data-value="${on[half] ? "no" : "yes"}" aria-pressed="${on[half] ? "true" : "false"}">${label}</button>`
    : on[half] ? `<span class="pill pill-ok">${label}</span>` : "";
  const ticking = today.boarding_check ? `<div class="bus-ticks" role="group" aria-label="${esc(r.student)}">${tick("boarded", "Boarded")}${tick("dropped", "Dropped")}</div>` : "";
  return `<li class="bus-rider" data-rider="${esc(r.student_membership_id)}"><div><b>${esc(r.student)}</b> <span class="quiet">${esc(r.class_name)}</span>` +
    `${absent && direction === "afternoon" ? ' <span class="pill pill-warn">Absent today</span>' : ""}` +
    `<br>${r.phone ? `<a href="tel:${esc(r.phone.replace(/[^\d+]/g, ""))}">${esc(r.phone)}</a> <span class="quiet">${esc(r.guardian)}</span>` : '<span class="quiet">No phone number on record</span>'}</div>${ticking}</li>`;
}

function unsent(entry) {
  if (!entry) return "";
  const button = (action, label) => `<button type="button" data-action="${action}" data-entry="${esc(entry.id)}">${label}</button>`;
  if (!entry.held) return '<p class="msg" role="status">Kept on this phone. Your ticks are sent when you are connected.</p>';
  if (entry.held.kind === REPORT) {
    const who = entry.missing.map((sid) => esc(entry.names[sid] || `pupil ${sid}`)).join(", ");
    return `<div class="msg" role="alert"><p><span class="label label-warn">Not saved</span>Not on this bus's list any more: ${who}. The other ticks were saved.</p>${button("dismiss", "Dismiss")}</div>`;
  }
  return `<div class="msg" role="alert"><p><span class="label label-stop">Not sent</span>${esc(entry.held.detail) || "The school refused these ticks."}</p>` +
    `<p class="actions">${button("retry", "Try again")}${button("discard", "Remove my ticks")}</p></div>`;
}

/** Runs of other days or buses still on this phone. */
function others(entries, id) {
  return entries.filter((entry) => entry.id !== id).map((entry) =>
    `<div data-run="${esc(entry.id)}"><p class="quiet">${esc(entry.bus)}, ${entry.direction}, ${esc(dayFirst(entry.day))}</p>${unsent(entry)}</div>`).join("");
}

export function run({ today, direction, asOf = null, seenAt = "", several = false, note = "", problem = "" }, { timeZone, now, entries = [], notTheAuthor = false, held = [] } = {}) {
  const this_ = today[direction];
  const id = runId(today.bus_id, today.day, direction);
  const entry = entries.find((e) => e.id === id);
  const ticks = applied(this_.ticked, entry && entry.ticks, entry && entry.next);
  const lines = linesOf(this_);
  const count = (half) => lines.filter((r) => (ticks.get(r.student_membership_id) || {})[half]).length;
  const tab = (way, label) => `<button type="button" data-action="way" data-way="${way}" aria-pressed="${direction === way}">${label}</button>`;
  return [
    `<section class="state" data-state="run" data-direction="${direction}">`,
    `<header class="page-head"><h1>${esc(today.bus)}</h1><p>${esc(dayFirst(today.day))}</p></header>`,
    copyNote(asOf, { timeZone, now, saying: today.boarding_check ? "Ticks are kept on this phone and sent when you are connected." : "" }),
    heldNote(held),
    notTheAuthor ? '<p class="msg" role="alert">Somebody else is signed in on this browser now. These ticks are sent only when the person who made them signs in again.</p>' : "",
    problem ? `<p class="msg" role="alert"><span class="label label-stop">Not done</span>${esc(problem)}</p>` : "",
    note ? `<p class="msg" role="status">${esc(note)}</p>` : "",
    `<div class="bus-ways" role="group" aria-label="Which run">${tab("morning", "Morning")}${tab("afternoon", "Afternoon")}</div>`,
    unsent(entry),
    this_.list.over ? `<p class="msg"><span class="label label-warn">Over</span>${this_.list.count} riders, ${this_.list.seats} seats.</p>` : "",
    today.boarding_check && direction === "afternoon" ? beforeItLeaves(today, ticks, asOfText(asOf || seenAt, { timeZone, now })) : "",
    lines.length
      ? `<p class="standing" data-tally>${lines.length} ${lines.length === 1 ? "pupil" : "pupils"}${today.boarding_check ? `. ${count("boarded")} boarded, ${count("dropped")} dropped` : ""}.</p>`
      : `<p class="blank">Nobody rides this bus in the ${direction} today.</p>`,
    this_.list.routes.filter((route) => route.stops.length).map((route) =>
      `${this_.list.routes.length > 1 ? `<h2>${esc(route.name)}</h2>` : ""}${route.stops.map((stop) =>
        `<section class="card bus-stop"><h3>${esc(stop.name)} <span class="quiet">${esc(stop.at)}</span></h3>` +
        `${stop.landmark ? `<p class="quiet">${esc(stop.landmark)}</p>` : ""}` +
        (stop.riders.length
          ? `<ul>${stop.riders.map((r) => rider(r, { today, ticks, may: today.may_tick, direction })).join("")}</ul>`
          : '<p class="quiet">Nobody at this stop.</p>') + "</section>").join("")}`).join(""),
    others(entries, id),
    '<p class="actions"><button type="button" data-action="refresh">Refresh</button><button type="button" data-action="print">Print the list</button>',
    several ? '<button type="button" data-action="back">Another bus</button>' : "",
    "</p></section>",
  ].join("");
}
