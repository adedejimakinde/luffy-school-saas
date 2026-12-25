/**
 * One week, drawn. The server lays it out (`timetable/grid.py`): periods down, days
 * across. On a phone the stylesheet shows one day of the same table, the one its
 * `data-day` names, and `watchDays()` moves it by a tap or a swipe.
 */

import { esc, keepTogether } from "../web/html.js";

/** The weekday to open on: today, or Monday at the weekend and where today has no lessons. */
export function firstDay(week, now = new Date()) {
  const days = week.days.map((d) => d.weekday);
  return days.includes(now.getDay()) ? now.getDay() : days[0] || 1;
}

function lesson(l, by, editing) {
  const who = by === "class" ? l.teacher : l.classes.join(", ");
  const and = by === "class" && l.classes.length > 1 ? `With ${l.classes.join(", ")}` : by === "room" ? l.teacher : "";
  const marks = [l.double && "Double", l.split && "Elective split"].filter(Boolean);
  const inside =
    `<span class="subject">${esc(l.subject)}</span><span>${esc(keepTogether(who))}</span>` +
    [and, l.room && by !== "room" ? l.room : "", marks.join(", ")].filter(Boolean).map((t) => `<span class="quiet">${esc(keepTogether(t))}</span>`).join("") +
    (l.warnings || []).map((w) => `<span class="warn">${esc(keepTogether(w))}</span>`).join("");
  return editing
    ? `<button type="button" class="lesson" data-action="edit" data-lesson="${esc(l.lesson_id)}">${inside}</button>`
    : `<div class="lesson">${inside}</div>`;
}

function cell(row, c, day, { by, editing, form }) {
  const open = form && form.weekday === c.weekday && form.first_period === row.period;
  const add = editing && c.open && !c.lessons.length
    ? `<button type="button" class="add" data-action="add" data-weekday="${c.weekday}" data-period="${row.period}" ` +
      `aria-label="Add a lesson, ${esc(day)} ${esc(row.label)}">Add</button>`
    : "";
  const free = !c.open || editing ? "" : '<span class="quiet">Free</span>';
  return (
    `<td class="day d${c.weekday}${open ? " is-open" : ""}">` +
    (c.time ? `<span class="quiet">${esc(c.time)}</span>` : "") +
    (c.lessons.map((l) => lesson(l, by, editing)).join("") || add || free) +
    (open && form.problem ? `<p class="problem" role="alert">${esc(form.problem)}</p>` : "") +
    "</td>"
  );
}

function breakRow(row, week) {
  const cells = row.across
    ? `<td class="across" colspan="${week.days.length}">${esc(row.label)}</td>`
    : row.cells.map((c) => `<td class="day d${c.weekday}">${c.open ? esc(`${c.label}${c.time ? ` ${c.time}` : ""}`) : ""}</td>`).join("");
  return `<tr class="break"><th scope="row">${esc(row.time)}</th>${cells}</tr>`;
}

/**
 * `by` is class, teacher or room. `form` is the open editor's lesson, whose cell shows
 * what refused it, and `formHtml` its form, drawn in a row under that cell.
 */
export function grid(week, { by = "class", day = null, editing = false, form = null, formHtml = "" } = {}) {
  if (!week.rows.length) return '<p class="blank">This term has no bell schedule yet.</p>';
  const shown = day || firstDay(week);
  const names = Object.fromEntries(week.days.map((d) => [d.weekday, d.day]));
  const days = week.days.map(
    (d) =>
      `<button type="button" data-action="day" data-weekday="${d.weekday}" aria-pressed="${d.weekday === shown}" ` +
      `aria-label="${esc(d.day)}">${esc(d.day.slice(0, 3))}</button>`,
  );
  const rows = week.rows.map((row) => {
    if (!row.period) return breakRow(row, week);
    const own = form && form.first_period === row.period && formHtml
      ? `<tr class="editing"><td colspan="${week.days.length + 1}">${formHtml}</td></tr>` : "";
    return (
      `<tr><th scope="row">${esc(row.label)}<span class="times">${esc(row.time)}</span></th>` +
      `${row.cells.map((c) => cell(row, c, names[c.weekday], { by, editing, form })).join("")}</tr>${own}`
    );
  });
  return [
    `<div class="days" role="group" aria-label="Day">${days.join("")}</div>`,
    `<div class="scroll wide" tabindex="0" role="region" aria-label="${esc(week.title)}, the week">`,
    `<table class="week" data-day="${shown}"><thead><tr><th>Period</th>`,
    week.days.map((d) => `<th class="day d${d.weekday}">${esc(d.day)}</th>`).join(""),
    `</tr></thead><tbody>${rows.join("")}</tbody></table></div>`,
    week.elective_note ? `<p class="quiet">${esc(week.elective_note)}</p>` : "",
  ].join("");
}

/** A swipe's step: 1 for the next day, -1 for the one before, 0 for a tap or a scroll. */
export function stepOf(dx, dy) {
  return Math.abs(dx) < 50 || Math.abs(dx) < 1.5 * Math.abs(dy) ? 0 : dx < 0 ? 1 : -1;
}

/** Tap or swipe between days. `getDays` and `getDay` read the page's state; `show` changes it. */
export function watchDays(root, { getDays, getDay, show }) {
  let from = null;
  root.addEventListener("click", (event) => {
    const hit = event.target.closest('[data-action="day"]');
    if (hit) show(Number(hit.dataset.weekday));
  });
  root.addEventListener("touchstart", (event) => {
    const touch = event.touches[0];
    from = event.target.closest(".week") && !event.target.closest(".editing") ? [touch.clientX, touch.clientY] : null;
  }, { passive: true });
  root.addEventListener("touchend", (event) => {
    if (!from || !window.matchMedia("(max-width: 639.98px)").matches) return;
    const touch = event.changedTouches[0];
    const step = stepOf(touch.clientX - from[0], touch.clientY - from[1]);
    from = null;
    const days = getDays();
    const next = days[days.indexOf(getDay()) + step];
    if (step && next) show(next);
  }, { passive: true });
}
