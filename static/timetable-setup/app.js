/**
 * The timetable's setup, for the roles that edit it.
 *
 * The bell is edited here and saved whole. If it would drop lessons the server says which
 * and changes nothing, and the page asks: the ids the person was shown are what it sends
 * back as agreed.
 */

import { REFUSAL, read, send } from "../timetable/api.js";
import * as shared from "../timetable/states.js";
import * as states from "./states.js";

const WHO = "The timetable is set by the principal, the vice principal (academic) and the administrators.";

export function htmlFor(state, { portal = "" } = {}) {
  if (state.step === "setup") return states.page(state);
  if (state.step === "no-term") return shared.noTerm();
  return shared.refused(state.step, { portal, who: WHO });
}

/** "10:20" and 40 minutes is "11:00"; nothing runs past the end of the day. */
export function later(clock, minutes) {
  const [h, m] = clock.split(":").map(Number);
  const at = Math.min(h * 60 + m + minutes, 23 * 60 + 59);
  return `${String(Math.floor(at / 60)).padStart(2, "0")}:${String(at % 60).padStart(2, "0")}`;
}

export async function mount(root, { fetchImpl = fetch, search = "" } = {}) {
  const portal = root.dataset.portal || "";
  const how = { fetchImpl };
  let state = { step: "loading" };
  const draw = () => {
    root.innerHTML = htmlFor(state, { portal });
  };
  const change = (more) => {
    state = { ...state, note: "", problem: "", ...more };
    draw();
  };
  const stop = (refusal) => {
    state = { step: refusal };
    draw();
  };

  if (root.dataset.onSchool !== "yes") {
    stop(REFUSAL.WRONG_HOST);
    return state;
  }

  const show = async ({ termId = null, classId = null, day = 1, note = "" } = {}) => {
    const got = await read("", { term_id: termId }, how);
    if (!got.ok) return stop(got.refusal || REFUSAL.BROKEN);
    const index = got.body;
    if (!index.may_edit) return stop(REFUSAL.NOT_YOURS);
    if (index.term_id === null) return stop("no-term");
    const chosen = (index.classes.find((c) => String(c.id) === String(classId)) || index.classes[0] || {}).id || null;
    const [bell, targets] = await Promise.all([
      read("bell/", { term_id: index.term_id }, how),
      chosen ? read("targets/", { term_id: index.term_id, class_group_id: chosen }, how) : { ok: true, body: { rows: [] } },
    ]);
    const bad = [bell, targets].find((a) => !a.ok);
    if (bad) return stop(bad.refusal || REFUSAL.BROKEN);
    state = {
      step: "setup", index, classId: chosen, bell: bell.body, targets: targets.body.rows, day, dirty: false, dropped: null, note, problem: "",
    };
    return draw();
  };

  const again = (more = {}) => show({ termId: state.index.term_id, classId: state.classId, day: state.day, ...more });
  const after = async (answer, note) => {
    if (answer.ok) return again({ note });
    if (answer.refusal) return stop(answer.refusal);
    return change({ problem: answer.body.detail });
  };

  /** Today's slots changed by `edit`, renumbered, and not yet saved. */
  const slotsNow = () => state.bell.days.find((d) => d.weekday === state.day).slots;
  const setDays = (days, more = {}) =>
    change({ bell: { ...state.bell, days: days.map((d) => ({ ...d, slots: states.numbered(d.slots) })) }, dirty: true, dropped: null, ...more });
  const setSlots = (slots) => setDays(state.bell.days.map((d) => (d.weekday === state.day ? { ...d, slots } : d)));

  const saveBell = async (confirmed = []) => {
    const days = state.bell.days.map((d) => ({
      weekday: d.weekday,
      slots: d.slots.map(({ kind, starts_at, ends_at, label }) => ({ kind, starts_at, ends_at, label: kind === "period" ? "" : label || "" })),
    }));
    const answer = await send("PUT", "bell/", { term_id: state.index.term_id, days, confirmed }, how);
    if (answer.status === 409 && answer.body.dropped) return change({ dropped: answer.body });
    return after(answer, answer.ok && answer.body.dropped
      ? `Bell schedule saved. ${shared.count(answer.body.dropped, "lesson")} dropped from the draft.` : "Bell schedule saved.");
  };

  await show({ termId: new URLSearchParams(search).get("term") });

  root.addEventListener("change", async (event) => {
    const box = event.target;
    if (!box || !box.dataset || state.step !== "setup") return;
    if (box.dataset.term !== undefined) await show({ termId: box.value });
    else if (box.dataset.class !== undefined) await again({ classId: box.value });
    else if (box.dataset.slot !== undefined && box.dataset.part) {
      const i = Number(box.dataset.slot);
      const { part } = box.dataset;
      // A changed kind takes its own name; a half-typed time waits for the rest.
      if (box.value) setSlots(slotsNow().map((s, n) => (n === i ? { ...s, [part]: box.value, label: part === "kind" ? "" : s.label } : s)));
    }
  });

  root.addEventListener("submit", async (event) => {
    const box = event.target;
    if (!box || !box.dataset || state.step !== "setup") return;
    if (event.preventDefault) event.preventDefault();
    if (box.dataset.targetsForm !== undefined) {
      const rows = [...box.querySelectorAll("[name=target]")];
      const also = [...box.querySelectorAll("[name=also]")].filter((c) => c.checked).map((c) => Number(c.value));
      const answer = await send("PUT", "targets/", {
        term_id: state.index.term_id, class_group_ids: [Number(state.classId), ...also],
        targets: rows.map((r) => ({ subject_id: Number(r.dataset.subject), periods: Number(r.value || 0) })),
      }, how);
      await after(answer, `Periods a week saved for ${also.length ? `${also.length + 1} classes` : "1 class"}.`);
    } else if (box.dataset.roomForm !== undefined) {
      await after(await send("POST", "rooms/", { name: box.room.value }, how), "Room added.");
    } else if (box.dataset.maximumForm !== undefined) {
      await after(await send("PUT", "settings/", { daily_maximum: Number(box.maximum.value) }, how), "Saved.");
    }
  });

  const actions = {
    day: (hit) => change({ day: Number(hit.dataset.weekday), dropped: null }),
    "remove-slot": (hit) => setSlots(slotsNow().filter((_, n) => n !== Number(hit.dataset.slot))),
    "add-slot": (hit) => {
      const slots = slotsNow();
      const from = slots.length ? slots[slots.length - 1].ends_at : "08:00";
      setSlots([...slots, { kind: hit.dataset.kind, starts_at: from, ends_at: later(from, hit.dataset.kind === "period" ? 40 : 20), label: "" }]);
    },
    "copy-monday": () => {
      const monday = state.bell.days.find((d) => d.weekday === 1).slots;
      setDays(state.bell.days.map((d) => ({ ...d, slots: monday })), { note: "Monday copied to all days. Save to keep it." });
    },
    "save-bell": () => saveBell(),
    "drop-and-save": () => saveBell(state.dropped.dropped.map((d) => d.lesson_id)),
    "keep-bell": () => change({ dropped: null }),
    "toggle-room": async (hit) => {
      const room = state.index.all_rooms.find((r) => String(r.id) === hit.dataset.room);
      await after(await send("PUT", `rooms/${room.id}/`, { name: room.name, is_active: !room.is_active }, how), "Saved.");
    },
  };
  root.addEventListener("click", async (event) => {
    const hit = event.target.closest("[data-action]");
    if (!hit || state.step !== "setup" || !actions[hit.dataset.action]) return;
    await actions[hit.dataset.action](hit);
  });

  return state;
}

if (typeof document !== "undefined") {
  const root = document.getElementById("timetable-setup");
  if (root) {
    // An enhancement: if it cannot load, each select opens the system menu.
    import("../web/picker.js").then((picker) => picker.enhanceSelects(root), () => {});
    mount(root, { search: window.location.search });
  }
}
