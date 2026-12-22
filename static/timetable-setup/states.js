/** The timetable's setup: the bell schedule, periods a week, rooms and the daily maximum. */

import { esc } from "../web/html.js";
import { field, select, termField } from "../timetable/select.js";
import { DAY_NAMES, count, list, said } from "../timetable/states.js";

export const KINDS = [
  ["period", "Period"], ["assembly", "Assembly"], ["short_break", "Short break"], ["long_break", "Long break"],
  ["lunch", "Lunch"], ["other", "Other"],
];

const button = (action, label, more = "") => `<button type="button" data-action="${action}" ${more}>${label}</button>`;

/** Period numbers go by the clock, so the page counts them the way the server will. */
export function numbered(slots) {
  let n = 0;
  return [...slots].sort((a, b) => (a.starts_at < b.starts_at ? -1 : a.starts_at > b.starts_at ? 1 : 0))
    .map((s) => (s.kind === "period" ? { ...s, number: ++n } : { ...s, number: null }));
}

function slotRow(slot, i) {
  const name = slot.number ? `period ${slot.number}` : (KINDS.find(([k]) => k === slot.kind) || KINDS[0])[1].toLowerCase();
  const kinds = KINDS.map(([k, label]) => [k, k === "period" && slot.number ? `Period ${slot.number}` : label]);
  return [
    '<li class="slot">',
    select(`kind-${i}`, `data-slot="${i}" data-part="kind" aria-label="What happens, row ${i + 1}"`, kinds, slot.kind),
    `<label>From <input type="time" data-slot="${i}" data-part="starts_at" value="${esc(slot.starts_at)}" required></label>`,
    `<label>To <input type="time" data-slot="${i}" data-part="ends_at" value="${esc(slot.ends_at)}" required></label>`,
    button("remove-slot", "Remove", `data-slot="${i}" aria-label="Remove ${esc(name)}"`),
    "</li>",
  ].join("");
}

export function bellSection({ bell, day, dirty, dropped }) {
  const slots = bell.days.find((d) => d.weekday === day).slots;
  return [
    '<section class="card" data-part-of="bell"><h2>Bell schedule</h2>',
    bell.is_set ? "" : "<p>This is the usual day. Change what differs at your school, then save it.</p>",
    `<div class="days all" role="group" aria-label="Day">${[1, 2, 3, 4, 5].map((d) => button("day", DAY_NAMES[d].slice(0, 3), `data-weekday="${d}" aria-pressed="${d === day}" aria-label="${DAY_NAMES[d]}"`)).join("")}</div>`,
    `<h3>${DAY_NAMES[day]}</h3>`,
    slots.length ? `<ol class="plain slots">${slots.map(slotRow).join("")}</ol>` : `<p class="blank">No lessons on ${DAY_NAMES[day]}.</p>`,
    '<div class="actions">', button("add-slot", "Add a period", 'data-kind="period"'), button("add-slot", "Add a break", 'data-kind="short_break"'),
    day === 1 ? button("copy-monday", "Copy Monday to all days") : "", "</div>",
    dropped ? [
      `<div class="problem" role="alert" data-dropped><p><strong>${esc(dropped.detail)}</strong></p>${list(dropped.dropped.map((d) => d.says))}`,
      `<div class="actions">${button("drop-and-save", `Drop ${count(dropped.dropped.length, "lesson")} and save`)}${button("keep-bell", "Go back")}</div></div>`,
    ].join("") : `<div class="actions">${button("save-bell", "Save the bell schedule", `class="btn-primary"${dirty || !bell.is_set ? "" : " disabled"}`)}</div>`,
    "</section>",
  ].join("");
}

export function targetsSection({ index, classId, targets }) {
  if (!index.classes.length) return "";
  const total = targets.reduce((sum, r) => sum + r.target, 0);
  return [
    '<section class="card" data-part-of="targets"><h2>Periods a week</h2>',
    "<p>How many periods each class should have of each subject. Fill the rest works from these.</p>",
    field("class", "Class", select("class", "data-class", index.classes.map((c) => [c.id, c.name]), classId)),
    '<form data-targets-form><ul class="plain rows">',
    targets.map((r) => [
      `<li><label for="t-${r.subject_id}">${esc(r.subject)}<span class="quiet">${r.teachers.length ? esc(r.teachers.join(", ")) : "No teacher on Who teaches what"}</span></label>`,
      `<input id="t-${r.subject_id}" type="number" inputmode="numeric" min="0" max="20" name="target" data-subject="${r.subject_id}" value="${r.target}"></li>`,
    ].join("")).join(""),
    `</ul><p class="quiet">${count(total, "period")} a week when last saved.</p>`,
    index.classes.length > 1 ? [
      "<details><summary>Save the same numbers for other classes too</summary><div class=\"ticks\">",
      index.classes.filter((c) => String(c.id) !== String(classId)).map((c) =>
        `<label class="tick"><input type="checkbox" name="also" value="${c.id}"> <span>${esc(c.name)}</span></label>`).join(""),
      "</div></details>",
    ].join("") : "",
    '<div class="actions"><button type="submit">Save periods a week</button></div></form></section>',
  ].join("");
}

export function roomsSection({ index }) {
  const rows = index.all_rooms.map((r) =>
    `<li><span>${esc(r.name)}${r.is_active ? "" : ' <span class="tag">Not in use</span>'}</span>` +
    `${button("toggle-room", r.is_active ? "Stop using" : "Use again", `data-room="${r.id}" aria-label="${r.is_active ? "Stop using" : "Use"} ${esc(r.name)}${r.is_active ? "" : " again"}"`)}</li>`);
  return [
    '<section class="card" data-part-of="rooms"><h2>Rooms</h2><p>For laboratories and the ICT room. A room holds one lesson at a time.</p>',
    rows.length ? `<ul class="plain rows">${rows.join("")}</ul>` : "",
    `<form data-room-form class="inline">${field("room-name", "Add a room", '<input id="room-name" name="room" maxlength="40" required>')}<button type="submit">Add</button></form></section>`,
  ].join("");
}

export function maximumSection({ index }) {
  return '<section class="card" data-part-of="maximum"><h2>Most periods a teacher should have in a day</h2>' +
    "<p>A teacher over this is a warning. It never stops a lesson.</p>" +
    `<form data-maximum-form class="inline">${field("maximum", "Periods", `<input id="maximum" name="maximum" type="number" inputmode="numeric" min="1" max="20" value="${index.daily_maximum}" required>`)}` +
    '<button type="submit">Save</button></form></section>';
}

export function page(state) {
  const { index } = state;
  return [
    '<section class="state" data-state="setup"><h1>Timetable setup</h1>',
    `<p><a href="/timetable/?term=${esc(index.term_id)}">Back to the timetable</a></p>`,
    termField(index), said(state.note, state.problem),
    '<p class="quiet">Each term has its own bell schedule and periods a week.</p>',
    bellSection(state), targetsSection(state), roomsSection(state), maximumSection(state), "</section>",
  ].join("");
}
