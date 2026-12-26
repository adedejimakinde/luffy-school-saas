/**
 * Transport, for the office and the principal: routes, buses, who rides, and each bus's list.
 *
 * Every form is held in `state.form`, so a redraw loses nothing typed, and a text field is
 * never redrawn while it is being typed in: only the new total beside it is. What a save
 * would do to a bill is asked of the school each time the place or the day changes, and the
 * choices made on the old answer are cleared, because they were made about other figures.
 */

import {
  REFUSAL, assignUrl, endUrl, listUrl, newKey, overviewUrl, previewUrl, printUrl, pupilsUrl, read, ridersUrl, saveUrl, settingsUrl, write,
} from "./api.js";
import { takeList } from "./file.js";
import * as forms from "./forms.js";
import * as states from "./states.js";

const SCREENS = {
  home: states.home, riders: states.riders, list: states.list,
  place: forms.place, end: forms.end, bus: forms.bus, route: forms.route,
};

export const htmlFor = (state, about = {}) =>
  SCREENS[state.step] ? SCREENS[state.step](state) : states.refusal(state.step, about);

const NO_STOP = { id: null, name: "", landmark: "", morning_at: "", afternoon_at: "" };
const nairaText = (kobo) => (kobo % 100 ? (kobo / 100).toFixed(2) : String(kobo / 100));

export function busValues(bus) {
  return bus
    ? { name: bus.name, plate_number: bus.plate_number, seats: bus.seats, driver_name: bus.driver_name,
        driver_phone: bus.driver_phone, attendant_id: bus.attendant ? bus.attendant_id : null, in_use: bus.in_use }
    : { name: "", plate_number: "", seats: "", driver_name: "", driver_phone: "", attendant_id: null, in_use: true };
}

export function routeValues(route) {
  return route
    ? { name: route.name, bus_id: route.bus_id, one_way: nairaText(route.one_way_kobo), both_ways: nairaText(route.both_ways_kobo),
        in_use: route.in_use, stops: route.stops.map(({ id, name, landmark, morning_at, afternoon_at }) => ({ id, name, landmark, morning_at, afternoon_at })) }
    : { name: "", bus_id: "", one_way: "", both_ways: "", in_use: true, stops: [{ ...NO_STOP }] };
}

export async function mount(root, { fetchImpl = fetch, take = takeList, mint = newKey } = {}) {
  const portal = root.dataset.portal || "";
  const how = { fetchImpl };
  let state = { step: REFUSAL.WRONG_HOST };
  let data = null;
  let asked = 0;

  const draw = () => {
    const on = typeof document !== "undefined" && document.activeElement ? document.activeElement.id : "";
    root.innerHTML = htmlFor(state, { portal });
    const field = on && document.getElementById(on);
    if (field) field.focus();
  };
  const show = (next) => {
    state = next;
    draw();
  };
  const say = (more) => show({ ...state, note: "", warning: "", problem: "", ...more });
  /** A refusal is a sentence where the person is, or the whole page. */
  const refused = (answer) => (answer.refusal ? show({ step: answer.refusal }) : say({ problem: answer.sentence }));

  const home = async (said = {}) => {
    const answer = await read(overviewUrl(), how);
    if (!answer.ok) return refused(answer);
    data = answer.body;
    return show({ step: "home", data, ...said });
  };
  const top = () => typeof window !== "undefined" && window.scrollTo && window.scrollTo(0, 0);

  const riders = async (routeId) => {
    const answer = await read(ridersUrl(routeId), how);
    if (!answer.ok) return refused(answer);
    return show({ step: "riders", data, route: data.routes.find((r) => r.id === routeId), found: answer.body });
  };
  const list = async (busId, way, day, said = {}) => {
    const answer = await read(listUrl(busId, way, day), how);
    if (!answer.ok) return refused(answer);
    return show({ step: "list", busId, way, day, found: answer.body, ...said });
  };

  const setForm = (more) => {
    state = { ...state, form: { ...state.form, ...more } };
  };

  /** Ask what a save would do now, and clear the choices made on the last answer. */
  const preview = async (said = {}) => {
    const { form, step } = state;
    const ending = step === "end";
    const ready = form.studentId && form.day && (ending || (form.stopId && (form.morning || form.afternoon)));
    const mine = (asked += 1);
    const cleared = { plan: null, credit: { ...form.credit, kind: "" }, charge: { ...form.charge, kind: "" } };
    if (!ready) {
      setForm(cleared);
      return say(said);
    }
    const answer = await write(previewUrl(), {
      student_id: Number(form.studentId), day: form.day,
      ...(ending ? {} : { stop_id: Number(form.stopId), morning: form.morning, afternoon: form.afternoon }),
    }, how);
    if (mine !== asked || state.step !== step) return null; // A later answer is on its way.
    if (answer.refusal) return refused(answer);
    setForm({ ...cleared, plan: answer.ok ? answer.body : null });
    return say(answer.ok ? said : { problem: said.problem || answer.sentence });
  };

  const openPlace = (more = {}) =>
    show({ step: "place", data, form: {
      key: mint(), classId: "", pupils: null, studentId: "", routeId: "", stopId: "", morning: true, afternoon: true,
      day: data.term.day, plan: null, credit: {}, charge: {}, ...more,
    } });

  const save = async () => {
    const { form, step } = state;
    if (step === "bus" || step === "route") {
      const f = form.values;
      const payload = step === "bus"
        ? { ...f, seats: Number(f.seats), attendant_id: f.attendant_id ? Number(f.attendant_id) : null }
        : { ...f, bus_id: Number(f.bus_id) };
      const answer = await write(saveUrl(step === "bus" ? "buses" : "routes", form.id), payload, how);
      return answer.ok ? home({ note: answer.body.detail }) : refused(answer);
    }
    const { plan, credit, charge } = form;
    const problem = forms.missing(plan, credit, charge);
    if (problem) return say({ problem });
    const sent = { day: form.day, form_key: form.key, saw_total_kobo: forms.newTotal(plan, credit, charge) };
    const choice = ({ kind, amount = "", reason = "" }) => ({ kind, amount: kind === "amount" ? amount : "", reason });
    if (plan.asks_credit) sent.credit = choice(credit);
    if (plan.asks_charge) sent.charge = choice(charge);
    const answer = step === "end"
      ? await write(endUrl(form.riderId), sent, how)
      : await write(assignUrl(), {
        ...sent, student_id: Number(form.studentId), stop_id: Number(form.stopId), morning: form.morning, afternoon: form.afternoon,
      }, how);
    if (answer.ok) return home({ note: answer.body.detail, warning: answer.body.seats_warning });
    // The bill moved since it was shown: show it as it is now, and ask again.
    return answer.status === 409 ? preview({ problem: answer.sentence }) : refused(answer);
  };

  if (root.dataset.onSchool !== "yes") {
    draw();
    return state;
  }
  await home();

  const typed = (field) => {
    const { field: name, stop, choice } = field.dataset;
    if (choice) return setForm({ [choice]: { ...state.form[choice], kind: field.value } });
    const value = field.type === "checkbox" ? field.checked : field.value;
    const part = /^(credit|charge)-(amount|reason)$/.exec(name);
    if (part) return setForm({ [part[1]]: { ...state.form[part[1]], [part[2]]: value } });
    if (stop !== undefined) {
      const stops = state.form.values.stops.map((s, i) => (i === Number(stop) ? { ...s, [name]: value } : s));
      return setForm({ values: { ...state.form.values, stops } });
    }
    if (state.form.values) return setForm({ values: { ...state.form.values, [name]: value } });
    return setForm({ [name]: value });
  };

  root.addEventListener("input", (event) => {
    const field = event.target.closest("[data-field]");
    if (!field || !state.form || field.dataset.again !== undefined) return;
    typed(field);
    const { plan, credit, charge } = state.form;
    const line = plan && root.querySelector("[data-total]");
    if (line) line.textContent = forms.totalLine(plan, credit, charge);
  });

  root.addEventListener("change", async (event) => {
    const field = event.target.closest("[data-field], [data-choice]");
    if (!field) return null;
    if (field.dataset.field === "list-day") return field.value ? list(state.busId, state.way, field.value) : null;
    if (!state.form) return null;
    typed(field);
    if (field.dataset.choice) return say({});
    if (field.dataset.again === undefined) return null;
    if (field.dataset.field === "classId") {
      setForm({ studentId: "", pupils: null, plan: null });
      if (!field.value) return say({});
      const answer = await read(pupilsUrl(field.value), how);
      if (!answer.ok) return refused(answer);
      setForm({ pupils: answer.body });
    }
    if (field.dataset.field === "routeId") setForm({ stopId: "" });
    return preview();
  });

  root.addEventListener("submit", async (event) => {
    event.preventDefault();
    const sheet = event.target;
    const go = sheet.querySelector && sheet.querySelector('[type="submit"]');
    if (go) go.disabled = true;
    if (sheet.dataset.form === "settings") {
      const sent = {};
      for (const field of sheet.querySelectorAll("[data-setting]")) {
        sent[field.dataset.setting] = field.type === "checkbox" ? field.checked : field.value;
      }
      const answer = await write(settingsUrl(), sent, how);
      return answer.ok ? home({ note: "The settings are saved." }).then(top) : refused(answer);
    }
    await save();
    return state.step === "home" ? top() : null;
  });

  root.addEventListener("click", async (event) => {
    const hit = event.target.closest("[data-action]");
    if (!hit) return null;
    const { action } = hit.dataset;
    const id = Number(hit.dataset.id);
    if (action === "home") return home();
    if (action === "riders") return riders(id);
    if (action === "list") return list(id, "morning", data.term ? data.term.day : new Date().toISOString().slice(0, 10));
    if (action === "way") return list(state.busId, hit.dataset.id, state.day);
    if (action === "print") {
      hit.disabled = true;
      const made = await take(printUrl(state.busId, state.way, state.day), how);
      return say(made.ok ? { note: `Saved ${made.name}. Who printed it and when is recorded.` } : { problem: made.sentence });
    }
    if (action === "place") return openPlace();
    if (action === "move" || action === "end") {
      const r = state.found.riders.find((one) => one.rider_id === id);
      const who = { studentId: r.student_membership_id, riderId: r.rider_id, name: r.student, from: `${r.route}, ${r.stop}, ${r.ways}` };
      openPlace({ ...who, morning: r.morning, afternoon: r.afternoon });
      if (action === "move") return null;
      state = { ...state, step: "end" };
      return preview();
    }
    if (action === "bus" || action === "route") {
      const one = (action === "bus" ? data.buses : data.routes).find((x) => x.id === id);
      return show({ step: action, data, form: {
        id: one ? one.id : null, name: one ? one.name : "", values: action === "bus" ? busValues(one) : routeValues(one),
      } });
    }
    if (action.startsWith("stop-")) {
      const stops = [...state.form.values.stops];
      if (action === "stop-add") stops.push({ ...NO_STOP });
      else if (action === "stop-remove") stops.splice(id, 1);
      else stops.splice(id - 1, 0, ...stops.splice(id, 1));
      setForm({ values: { ...state.form.values, stops } });
      return say({});
    }
    return null;
  });
  return state;
}

if (typeof document !== "undefined") {
  const root = document.getElementById("transport");
  if (root) {
    import("../web/dates.js").then((dates) => dates.enhanceDates(root), () => {});
    import("../web/picker.js").then((picker) => picker.enhanceSelects(root), () => {});
    mount(root);
  }
}
