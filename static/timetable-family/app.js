/** A parent's view: each of their own children's class week, from the published timetable. */

import { esc, keepTogether } from "../web/html.js";
import { REFUSAL, read } from "../timetable/api.js";
import { firstDay, grid, watchDays } from "../timetable/grid.js";
import * as shared from "../timetable/states.js";

const WHO = "This school has no children linked to you. If that is wrong, the school office can add you as a guardian.";

function childWeek(child, day) {
  const heading = `<h2>${esc(child.name)}${child.class_group ? `, ${esc(keepTogether(child.class_group))}` : ""}</h2>`;
  if (!child.class_group) return `${heading}<p class="blank">Not placed in a class this term yet.</p>`;
  if (!child.week) return `${heading}<p class="blank">The school has not published this class's timetable yet.</p>`;
  return heading + grid(child.week, { by: "class", day });
}

export function htmlFor(state, { portal = "" } = {}) {
  if (state.step !== "family") return shared.refused(state.step, { portal, who: WHO, family: true });
  return [
    '<section class="state" data-state="family"><h1>Class timetable</h1>',
    '<p><a href="/cards/">Back to report cards</a></p>',
    state.children.map((child) => `<section data-child>${childWeek(child, state.day)}</section>`).join(""), "</section>",
  ].join("");
}

export async function mount(root, { fetchImpl = fetch } = {}) {
  const portal = root.dataset.portal || "";
  let state = { step: REFUSAL.WRONG_HOST };
  const draw = () => {
    root.innerHTML = htmlFor(state, { portal });
  };
  if (root.dataset.onSchool === "yes") {
    const answer = await read("family/", {}, { fetchImpl });
    const first = answer.ok ? answer.body.children.find((c) => c.week) : null;
    state = answer.ok
      ? { step: "family", children: answer.body.children, week: first ? first.week : null, day: first ? firstDay(first.week) : null }
      : { step: answer.refusal || REFUSAL.BROKEN };
  }
  draw();
  watchDays(root, {
    getDays: () => (state.week ? state.week.days.map((d) => d.weekday) : []),
    getDay: () => state.day,
    show: (day) => {
      state = { ...state, day };
      draw();
    },
  });
  return state;
}

if (typeof document !== "undefined") {
  const root = document.getElementById("family-timetable");
  if (root) mount(root);
}
