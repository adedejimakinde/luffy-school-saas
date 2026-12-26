/** What the office page shows: the overview, who rides a route, and a bus's list, as strings. */

import { naira } from "../fees/money.js";
import { dayFirst, emptyState, esc } from "../web/html.js";
import { REFUSAL } from "./api.js";

const page = (name, title, text) =>
  `<section class="state state-${name}" data-state="${name}"><h1>${title}</h1><p>${text}</p></section>`;

export function refusal(step, { portal = "" } = {}) {
  const signIn = portal ? `<a href="//${esc(portal)}/staff-sign-in/">Sign in again</a>` : "Go back to the sign-in page you came from.";
  if (step === REFUSAL.NOT_YOURS) {
    return page("not-yours", "This is not something you can open",
      "Transport is for the administrator, the bursar and the principal, once the administrator has switched it on in Setup.");
  }
  if (step === REFUSAL.WRONG_HOST) {
    return page("wrong-host", "Transport is on your school's own web address",
      "This page is open on the sign-in site. Open it again from your school's own address.");
  }
  if (step === REFUSAL.EXPIRED) return page("signed-out", "Your session has ended", signIn);
  if (step === REFUSAL.SIGNED_OUT) return page("signed-out", "Please sign in", signIn);
  return page("broken", "This page is not working",
    "Please try again in a few minutes, and tell whoever runs this system for your school if it goes on.");
}

export const count = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/** "15:40" as the bus list and the parents' page write it: "3:40 PM". */
export const clock = (at) => `${Number(at.slice(0, 2)) % 12 || 12}:${at.slice(3, 5)} ${at < "12" ? "AM" : "PM"}`;

export function note({ note: said = "", warning = "", problem = "" } = {}) {
  return [
    problem ? `<p class="msg" role="alert"><span class="label label-stop">Not done</span>${esc(problem)}</p>` : "",
    said ? `<p class="msg" role="status"><span class="label label-ok">Done</span>${esc(said)}</p>` : "",
    warning ? `<p class="msg" role="alert"><span class="label label-warn">More riders than seats</span>${esc(warning)}</p>` : "",
  ].join("");
}

export const button = (action, label, { id = "", primary = false, more = "" } = {}) =>
  `<button type="button"${primary ? ' class="btn-primary"' : ""} data-action="${action}"${id === "" ? "" : ` data-id="${esc(id)}"`}${more}>${label}</button>`;

export const back = () => `<p class="back">${button("home", "Back to Transport")}</p>`;

function busCard(bus, may) {
  const { load } = bus;
  const attendant = bus.attendant ? `Attendant: ${esc(bus.attendant)}.`
    : bus.attendant_id ? "The attendant named can no longer sign in here. Name somebody else." : "No attendant named.";
  return [
    `<li class="card" data-bus="${esc(bus.id)}"><div class="card-head"><h3>${esc(bus.name)}</h3>${bus.in_use ? "" : '<span class="pill">Not in use</span>'}</div>`,
    `<p>${esc(bus.plate_number)}. ${count(bus.seats, "seat")}. Riders: ${load.morning} in the morning, ${load.afternoon} in the afternoon.</p>`,
    load.warning ? `<p data-over><span class="label label-warn">More riders than seats</span>${esc(load.warning)}</p>` : "",
    `<p class="quiet">${bus.driver_name ? `Driver: ${esc(bus.driver_name)}${bus.driver_phone ? `, ${esc(bus.driver_phone)}` : ""}. ` : ""}${attendant}</p>`,
    `<p class="actions">${button("list", "Bus list", { id: bus.id })}${bus.in_use ? `<a class="btn" href="/transport/bus/?bus=${esc(bus.id)}">Today's run</a>` : ""}${may ? button("bus", "Change", { id: bus.id }) : ""}</p></li>`,
  ].join("");
}

function routeCard(route, may) {
  return [
    `<li class="card" data-route="${esc(route.id)}"><div class="card-head"><h3>${esc(route.name)}</h3>${route.in_use ? "" : '<span class="pill">Not in use</span>'}</div>`,
    `<p>${esc(route.bus)}. ${count(route.riders, "rider")}.${may ? ` ${naira(route.one_way_kobo)} one way, ${naira(route.both_ways_kobo)} both ways, for the term.` : ""}</p>`,
    `<ol class="stops">${route.stops.map((s) =>
      `<li><b>${esc(s.name)}</b>${s.landmark ? `, ${esc(s.landmark)}` : ""} <span class="quiet">${esc(clock(s.morning_at))} and ${esc(clock(s.afternoon_at))}, ${count(s.riders, "rider")}</span></li>`).join("")}</ol>`,
    `<p class="actions">${button("riders", "Who rides", { id: route.id })}${may ? button("route", "Change", { id: route.id }) : ""}</p></li>`,
  ].join("");
}

function settings({ settings: now }) {
  const box = (name, label, hint) =>
    `<label class="tick"><input type="checkbox" id="f-${name}" data-setting="${name}"${now[name] ? " checked" : ""}> ${label}</label><p class="quiet">${hint}</p>`;
  return [
    '<details class="card" data-settings><summary><b>Settings</b></summary><form data-form="settings">',
    `<label class="field">Transport contact number <span class="hint">Parents see this one.</span><input id="f-contact" data-setting="contact_number" inputmode="tel" autocomplete="off" maxlength="30" value="${esc(now.contact_number)}"></label>`,
    box("boarding_check", "Boarding check", "The attendant ticks who got on and off, on their phone. It works with no signal."),
    box("show_driver_to_parents", "Show the driver's name and phone to parents", "Off, a parent never sees either."),
    '<p class="actions"><button type="submit" class="btn-primary">Save settings</button></p></form></details>',
  ].join("");
}

export function home({ data, ...said }) {
  const { may_change: may, term, buses, routes } = data;
  const inUse = routes.some((r) => r.in_use);
  return [
    '<section class="state" data-state="home"><header class="page-head"><h1>Transport</h1>',
    may && term && inUse ? button("place", "Put a pupil on a bus", { primary: true }) : "", "</header>",
    note(said),
    term ? `<p class="quiet">${esc(term.name)}</p>`
      : '<p class="msg" role="status">Your school has no current term yet. A pupil rides for a term, so ask your administrator to set one.</p>',
    "<h2>Routes</h2>",
    routes.length ? `<ul class="cards">${routes.map((r) => routeCard(r, may)).join("")}</ul>` : emptyState({
      key: "routes", icon: "i-bus", title: "No routes yet",
      text: buses.length ? "A route is a list of stops, the bus that runs it and the fee for the term." : "Add a bus first. A route needs one.",
      action: may && (buses.length ? { data: "route", label: "Add your first route" } : { data: "bus", label: "Add your first bus" }),
      who: "The bursar or an administrator adds the routes.",
    }),
    may && routes.length ? `<p class="actions">${button("route", "Add a route")}</p>` : "",
    buses.length ? `<h2>Buses</h2><ul class="cards">${buses.map((b) => busCard(b, may)).join("")}</ul>` : "",
    may && buses.length ? `<p class="actions">${button("bus", "Add a bus")}</p>` : "",
    data.settings ? settings(data) : "", "</section>",
  ].join("");
}

export function riders({ data, route, found, ...said }) {
  const may = data.may_change;
  return [
    `<section class="state" data-state="riders">${back()}<h1>${esc(route.name)}</h1><p class="quiet">${esc(route.bus)}</p>`, note(said),
    found.riders.length
      ? `<ul class="cards">${found.riders.map((r) =>
        `<li class="card" data-rider="${esc(r.rider_id)}"><div class="card-head"><h3>${esc(r.student)}</h3>${r.left ? '<span class="pill pill-warn">Left the school</span>' : ""}</div>` +
        `<p>${r.class_name ? `${esc(r.class_name)}. ` : ""}${esc(r.stop)}, ${esc(r.ways)}, from ${esc(dayFirst(r.starts_on))}.</p>` +
        (may ? `<p class="actions">${r.left ? "" : button("move", "Move", { id: r.rider_id })}${button("end", "Take off", { id: r.rider_id })}</p>` : "") + "</li>").join("")}</ul>`
      : `<p class="blank">${found.elsewhere ? "Nobody in this section is on this route." : "Nobody is on this route yet."}</p>`,
    found.elsewhere ? `<p class="quiet">${count(found.elsewhere, "more rider is", "more riders are")} in another section. Switch section to see them.</p>` : "",
    "</section>",
  ].join("");
}

export function list({ found, way, day, ...said }) {
  const tab = (value, label) => `<button type="button" data-action="way" data-id="${value}" aria-pressed="${way === value}">${label}</button>`;
  return [
    `<section class="state" data-state="list">${back()}<h1>${esc(found.bus)}</h1>`, note(said),
    `<div class="ways" role="group" aria-label="Which run">${tab("morning", "Morning")}${tab("afternoon", "Afternoon")}</div>`,
    `<label class="field">Day <input type="date" id="f-list-day" data-field="list-day" data-dates="recent" value="${esc(day)}" required></label>`,
    `<p class="standing">${count(found.count, "pupil")}, ${count(found.seats, "seat")}.</p>`,
    found.over ? `<p data-over><span class="label label-warn">More riders than seats</span>${found.over} more than the bus has seats for.</p>` : "",
    found.routes.map((route) => `<h2>${esc(route.name)}</h2>${route.stops.map((s) =>
      `<section class="card stop"><h3>${esc(s.name)} <span class="quiet">${esc(s.at)}</span></h3>${s.landmark ? `<p class="quiet">${esc(s.landmark)}</p>` : ""}` +
      (s.riders.length
        ? `<ul>${s.riders.map((r) => `<li><b>${esc(r.student)}</b>, ${esc(r.class_name)}. ${r.phone ? `${esc(r.guardian)}, ${esc(r.phone)}` : "No phone number on record"}</li>`).join("")}</ul>`
        : '<p class="quiet">Nobody at this stop.</p>') + "</section>").join("")}`).join(""),
    `<p class="actions">${button("print", "Print the list", { primary: true })}</p>`,
    '<p class="quiet">The list is confidential: for the driver and attendant only. Who printed it and when is recorded.</p></section>',
  ].join("");
}
