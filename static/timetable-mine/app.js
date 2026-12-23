/** A teacher's own timetable: today's list first, then the week. Published only. */

import { dayFirst, esc } from "../web/html.js";
import { REFUSAL, read } from "../timetable/api.js";
import { firstDay, grid, watchDays } from "../timetable/grid.js";
import * as shared from "../timetable/states.js";

const WHO = "This page is for the school's teachers. Other staff can open the school's timetable from the menu.";

function todayList(body) {
  if (!body.today) return "<p class=\"blank\">It is the weekend. No lessons today.</p>";
  if (!body.lessons_today.length) return `<p class="blank">You have no lessons today, ${esc(body.today.day)}.</p>`;
  const rows = body.lessons_today.map((row) =>
    `<li><span class="when">${esc(row.time)}<span class="quiet">${esc(row.label)}</span></span><span>` +
    row.lessons.map((l) => `<strong>${esc(l.classes.join(", "))}</strong> ${esc(l.subject)}${l.room ? `, ${esc(l.room)}` : ""}`).join("<br>") +
    "</span></li>");
  return `<ol class="plain rows today">${rows.join("")}</ol>`;
}

export function htmlFor(state, { portal = "" } = {}) {
  if (state.step !== "mine") return shared.refused(state.step, { portal, who: WHO });
  const { body, day } = state;
  if (!body.week) {
    return '<section class="state" data-state="unpublished"><h1>My timetable</h1>' +
      '<p class="blank">The school has not published this term\'s timetable yet. It shows here as soon as it does.</p></section>';
  }
  return [
    '<section class="state" data-state="mine"><h1>My timetable</h1>',
    `<section class="card" data-today><h2>Today${body.today ? `, ${esc(body.today.day)}` : ""}</h2>${todayList(body)}</section>`,
    `<h2>My week</h2>${grid(body.week, { by: "teacher", day })}`,
    `<p class="quiet">${esc(body.term)}, published ${dayFirst(body.published.at)}.</p></section>`,
  ].join("");
}

export async function mount(root, { fetchImpl = fetch } = {}) {
  const portal = root.dataset.portal || "";
  let state = { step: REFUSAL.WRONG_HOST };
  const draw = () => {
    root.innerHTML = htmlFor(state, { portal });
  };
  if (root.dataset.onSchool === "yes") {
    const answer = await read("mine/", {}, { fetchImpl });
    state = answer.ok
      ? { step: "mine", body: answer.body, day: answer.body.week ? firstDay(answer.body.week) : null }
      : { step: answer.refusal || REFUSAL.BROKEN };
  }
  draw();
  watchDays(root, {
    getDays: () => (state.body && state.body.week ? state.body.week.days.map((d) => d.weekday) : []),
    getDay: () => state.day,
    show: (day) => {
      state = { ...state, day };
      draw();
    },
  });
  return state;
}

if (typeof document !== "undefined") {
  const root = document.getElementById("my-timetable");
  if (root) mount(root);
}
