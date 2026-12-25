/**
 * The timetable: one class's, teacher's or room's week, for one term.
 *
 * `?term=`, `?by=` and `?key=` open a week directly. Staff read what is published. An
 * editor works on the draft: tap a period to add or change a lesson. **After every write
 * the week is fetched again**, so the grid is always what the database holds.
 */

import { esc, keepTogether } from "../web/html.js";
import { REFUSAL, read, remove, send, url } from "./api.js";
import * as editor from "./editor.js";
import { firstDay, grid, watchDays } from "./grid.js";
import { field, select, termField } from "./select.js";
import * as states from "./states.js";

const WHO = "The timetable is read by the school's staff. Parents see their own child's class from Report cards.";
const VIEWS = [["class", "Class"], ["teacher", "Teacher"], ["room", "Room"]];

/** What the second menu lists for a view: `[value, label]`. */
export const keysOf = (index, by) =>
  by === "room" ? index.rooms.map((r) => [r, r]) : (by === "teacher" ? index.teachers : index.classes).map((r) => [r.id, r.name]);

function printLinks({ index, by, key, draft }) {
  const link = (query, label) =>
    `<a class="btn" target="_blank" rel="noopener" href="${esc(url("print/", { term_id: index.term_id, draft, ...query }))}">${label}</a>`;
  return `<section class="print"><h2>Print</h2><div class="actions">${by === "room" ? "" : link({ by, key }, `This ${by}`)}` +
    `${link({ by: "class" }, "All classes")}${link({ by: "teacher" }, "All teachers")}</div></section>`;
}

function panel({ panel: open, index, preview, versions }) {
  if (open === "fill") return editor.fillPanel(preview);
  if (open === "publish") return editor.publishPanel(index);
  return open === "versions" ? editor.versionsPanel(versions) : "";
}

function weekPage(state) {
  const { index, week, by, key, draft, version, form, targets } = state;
  const keys = keysOf(index, by);
  const editing = Boolean(index.may_edit && draft && !version);
  let body;
  if (!index.may_edit && !index.published) {
    body = '<p class="blank" data-empty="unpublished">No timetable has been published for this term yet.</p>';
  } else if (editing && !index.has_bell) {
    body = `<p class="blank" data-empty="no-bell">Start with the bell schedule: the periods and breaks of each day.</p>` +
      `<p><a class="btn btn-primary" href="/timetable/setup/?term=${esc(index.term_id)}">Set the bell schedule</a></p>`;
  } else if (!keys.length) {
    body = `<p class="blank">There are no ${by === "class" ? "classes" : `${by}s`} to show${by === "room" && index.may_edit ? ". Add rooms on the setup page" : ""}.</p>`;
  } else {
    body = [
      `<h2>${esc(keepTogether(week.title))}</h2>`,
      grid(week, { by, day: state.day, editing, form, formHtml: form ? editor.lessonForm(index, week, form) : "" }),
      week.warnings.length ? `<section class="warnings"><h2>Worth checking</h2>${states.list(week.warnings.map(keepTogether))}</section>` : "",
      editing && targets ? editor.targets(targets) : "",
      printLinks(state),
    ].join("");
  }
  return [
    '<section class="state state-week" data-state="week"><h1>Timetable</h1>',
    '<div class="chooser">', termField(index),
    field("by", "Show by", select("by", "data-by", VIEWS, by)),
    keys.length ? field("key", VIEWS.find(([v]) => v === by)[1], select("key", "data-key", keys, key)) : "",
    "</div>",
    states.said(state.note, state.problem),
    index.may_edit ? editor.bar(state) : "",
    editing && index.can_copy_from ? `<p>This term has no lessons yet. <button type="button" data-action="copy">Copy ${esc(index.can_copy_from)}</button></p>` : "",
    panel(state), body, "</section>",
  ].join("");
}

export function htmlFor(state, { portal = "" } = {}) {
  if (state.step === "week") return weekPage(state);
  if (state.step === "no-term") return states.noTerm();
  return states.refused(state.step, { portal, who: WHO });
}

/** The lesson form's fields as the API takes them. */
export function readForm(form, classIds) {
  const number = (name) => (form[name] && form[name].value ? Number(form[name].value) : null);
  return {
    weekday: number("weekday"), first_period: number("first_period"), double: form.double.checked, split: form.split.checked,
    subject_id: number("subject_id"), teacher_membership_id: number("teacher_membership_id"), room_id: number("room_id"),
    class_group_ids: classIds,
  };
}

export async function mount(root, { fetchImpl = fetch, search = "" } = {}) {
  const portal = root.dataset.portal || "";
  const params = new URLSearchParams(search);
  const how = { fetchImpl };
  let state = { step: "loading" };
  const draw = () => {
    root.innerHTML = htmlFor(state, { portal });
  };
  const focus = () => {
    const title = root.querySelector("[data-form-title]");
    if (title && title.focus) title.focus();
  };
  const stop = (refusal) => {
    state = { step: refusal };
    draw();
  };

  if (root.dataset.onSchool !== "yes") {
    stop(REFUSAL.WRONG_HOST);
    return state;
  }

  /** The index for a term, then the chosen week in it. `keep` is what outlives the redraw. */
  const show = async ({ termId = null, by = "class", key = null, draft = null, version = null, ...keep } = {}) => {
    const answer = await read("", { term_id: termId }, how);
    if (!answer.ok) return stop(answer.refusal || REFUSAL.BROKEN);
    const index = answer.body;
    if (index.term_id === null) {
      state = { step: "no-term" };
      return draw();
    }
    const isDraft = index.may_edit && (draft !== false || !index.published);
    const keys = keysOf(index, by).map(([value]) => String(value));
    const chosen = keys.includes(String(key)) ? String(key) : keys[0];
    let week = null;
    let targets = null;
    if (chosen !== undefined && (isDraft ? index.has_bell : index.published)) {
      const [got, wanted] = await Promise.all([
        read("week/", { term_id: index.term_id, by, key: chosen, draft: isDraft && !version, version }, how),
        isDraft && !version && by === "class" ? read("targets/", { term_id: index.term_id, class_group_id: chosen }, how) : null,
      ]);
      if (!got.ok) return stop(got.refusal || REFUSAL.BROKEN);
      week = got.body;
      targets = wanted && wanted.ok ? wanted.body.rows : null;
    }
    state = {
      step: "week", index, week, targets, by, key: chosen, draft: isDraft, version,
      day: (week && keep.day) || (week ? firstDay(week) : null), note: keep.note || "", problem: keep.problem || "",
      form: null, panel: null,
    };
    return draw();
  };

  /** The same week again, from the server. */
  const again = (change = {}) => {
    const { index, by, key, draft, version, day } = state;
    return show({ termId: index.term_id, by, key, draft, version, day, ...change });
  };

  /** A write's answer: a fresh week and a sentence, a sentence alone, or a state. */
  const after = async (answer, note) => {
    if (answer.ok) return again({ note });
    if (answer.refusal) return stop(answer.refusal);
    state = { ...state, panel: null, note: "", problem: answer.body.detail };
    return draw();
  };

  const open = (form) => {
    state = { ...state, form, note: "", problem: "", panel: null };
    draw();
    focus();
  };
  const openPanel = (name, more = {}) => {
    state = { ...state, panel: name, form: null, note: "", problem: "", ...more };
    draw();
    focus();
  };
  const blank = (weekday, period) => ({
    lesson_id: null, weekday, first_period: period, double: false, split: false, subject_id: null, room_id:
      state.by === "room" ? (state.index.all_rooms.find((r) => r.name === state.key) || {}).id || null : null,
    teacher_membership_id: state.by === "teacher" ? Number(state.key) : null,
    class_group_ids: state.by === "class" ? [Number(state.key)] : [],
  });
  const lessonOf = (id) => {
    for (const row of state.week.rows) {
      for (const c of row.cells) {
        const l = c.lessons.find((x) => String(x.lesson_id) === String(id));
        if (l) {
          return {
            lesson_id: l.lesson_id, by_fill: l.by_fill, weekday: c.weekday, first_period: l.first_period, double: l.double, split: l.split,
            subject_id: l.subject_id, teacher_membership_id: l.teacher_id, room_id: l.room_id, class_group_ids: l.class_ids,
          };
        }
      }
    }
    return null;
  };

  await show({
    termId: params.get("term"), by: VIEWS.some(([v]) => v === params.get("by")) ? params.get("by") : "class", key: params.get("key"),
  });

  watchDays(root, {
    getDays: () => (state.week ? state.week.days.map((d) => d.weekday) : []),
    getDay: () => state.day,
    show: (day) => {
      state = { ...state, day, form: null };
      draw();
    },
  });

  root.addEventListener("change", async (event) => {
    const box = event.target;
    if (!box || !box.dataset || state.step !== "week") return;
    const { index, by, key, draft } = state;
    if (box.dataset.term !== undefined) await show({ termId: box.value, by, key, draft });
    else if (box.dataset.by !== undefined) await again({ by: box.value, key: null });
    else if (box.dataset.key !== undefined) await again({ key: box.value });
    else if (box.dataset.subject !== undefined && box.form) {
      // Who teaches what fills in the teacher, unless somebody has been chosen already.
      const down = (state.week.assigned || []).find((a) => String(a.subject_id) === String(box.value));
      const teacher = box.form.teacher_membership_id;
      if (down && teacher && !teacher.value && index.may_edit) {
        teacher.value = String(down.teacher_ids[0]);
        if (teacher.dispatchEvent) teacher.dispatchEvent(new Event("change", { bubbles: true }));
      }
    }
  });

  root.addEventListener("submit", async (event) => {
    const box = event.target;
    if (!box || !box.dataset || box.dataset.lessonForm === undefined) return;
    if (event.preventDefault) event.preventDefault();
    if (state.saving) return; // a second tap while the first is on its way
    const ticked = [...box.class_group_ids.length === undefined ? [box.class_group_ids] : box.class_group_ids];
    const typed = readForm(box, ticked.filter((c) => c.checked).map((c) => Number(c.value)));
    const form = { ...typed, lesson_id: state.form.lesson_id };
    const missing = !typed.subject_id ? "Choose a subject." : !typed.teacher_membership_id ? "Choose a teacher."
      : typed.class_group_ids.length ? "" : "Choose at least one class.";
    state.saving = !missing;
    const answer = missing ? { ok: false, refusal: null, body: { detail: missing } } : await send(
      form.lesson_id ? "PUT" : "POST", form.lesson_id ? `lessons/${form.lesson_id}/` : "lessons/",
      { term_id: state.index.term_id, ...typed }, how,
    );
    if (answer.ok || answer.refusal) return void (await after(answer, "Saved to the draft."));
    // The clash is shown in the cell the lesson was meant for, over the form as it was filled in.
    state = { ...state, saving: false, day: form.weekday, note: "", form: { ...form, problem: answer.body.detail } };
    draw();
  });

  const actions = {
    add: (hit) => open(blank(Number(hit.dataset.weekday), Number(hit.dataset.period))),
    edit: (hit) => open(lessonOf(hit.dataset.lesson)),
    beside: () => open({ ...blank(state.form.weekday, state.form.first_period), class_group_ids: state.form.class_group_ids, teacher_membership_id: null, split: true }),
    cancel: () => {
      state = { ...state, form: null };
      draw();
    },
    remove: async () => after(await remove(`lessons/${state.form.lesson_id}/`, { term_id: state.index.term_id }, how), "That period is free now."),
    source: (hit) => again({ draft: hit.dataset.draft === "yes", version: null }),
    copy: async () => {
      const answer = await send("POST", `terms/${state.index.term_id}/copy/`, {}, how);
      await after(answer, answer.ok ? editor.copiedSentence(answer.body) : "");
    },
    fill: async () => {
      const answer = await send("POST", `terms/${state.index.term_id}/fill/preview/`, {}, how);
      if (answer.ok) openPanel("fill", { preview: answer.body });
      else await after(answer);
    },
    "fill-now": async () => {
      const lessons = state.preview.lessons.map(({ says, ...lesson }) => lesson);
      const answer = await send("POST", `terms/${state.index.term_id}/fill/confirm/`, { revision: state.preview.revision, lessons }, how);
      await after(answer, `Placed ${states.count(lessons.length, "lesson")}. You can undo this in one step.`);
    },
    "undo-fill": async () => {
      const answer = await send("POST", `terms/${state.index.term_id}/fill/undo/`, {}, how);
      await after(answer, `Undone: ${states.count(answer.body.count, "lesson")} taken out of the draft.`);
    },
    publish: () => openPanel("publish"),
    "publish-now": async () => {
      const answer = await send("POST", `terms/${state.index.term_id}/publish/`, { revision: state.index.revision }, how);
      await after(answer, `Published as version ${answer.body.number}.`);
    },
    versions: async () => {
      const answer = await read("versions/", { term_id: state.index.term_id }, how);
      if (answer.ok) openPanel("versions", { versions: answer.body });
      else await after(answer);
    },
    "open-version": (hit) => again({ version: Number(hit.dataset.version) }),
    "close-panel": () => openPanel(null),
  };
  root.addEventListener("click", async (event) => {
    const hit = event.target.closest("[data-action]");
    if (!hit || state.step !== "week" || !actions[hit.dataset.action]) return;
    if (hit.disabled) return;
    hit.disabled = true; // one press, one request: the redraw brings the button back
    await actions[hit.dataset.action](hit);
  });

  return state;
}

if (typeof document !== "undefined") {
  const root = document.getElementById("timetable");
  if (root) {
    // An enhancement: if it cannot load, each select opens the system menu.
    import("../web/picker.js").then((picker) => picker.enhanceSelects(root), () => {});
    mount(root, { search: window.location.search });
  }
}
