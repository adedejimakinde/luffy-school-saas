/**
 * The office page's forms, as strings, and the arithmetic of a move (`docs/transport.md`,
 * "Moving or removing a pupil"). The school works out the suggestions and refuses a save
 * that does not come to the total shown here; this only adds up what was chosen.
 */

import { balanceWords, naira } from "../fees/money.js";
import { esc } from "../web/html.js";
import { back, clock, note } from "./states.js";

/** "16,154" or "₦16154.50" as kobo; null for anything that is not an amount above nothing. */
export function koboFrom(typed) {
  const text = String(typed ?? "").replace(/[₦,\s]/g, "");
  const hit = /^(\d{1,12})(?:\.(\d{1,2}))?$/.exec(text);
  const kobo = hit ? Number(hit[1]) * 100 + Number((hit[2] || "").padEnd(2, "0")) : 0;
  return kobo > 0 ? kobo : null;
}

/** The credit chosen, in kobo; null while nothing has been chosen or the amount will not do. */
export function creditOf(plan, { kind = "", amount = "" } = {}) {
  if (!plan.asks_credit || kind === "keep") return 0;
  const kobo = kind === "suggested" ? plan.credit_suggested_kobo : kind === "amount" ? koboFrom(amount) : null;
  return kobo && kobo <= plan.charged_kobo ? kobo : null;
}

/** What goes on the bill for the new place, the same way. */
export function chargeOf(plan, { kind = "", amount = "" } = {}) {
  if (!["first", "again", "move"].includes(plan.act)) return 0;
  if (!plan.asks_charge || kind === "full") return plan.fee_kobo;
  const kobo = kind === "suggested" ? plan.charge_suggested_kobo : kind === "amount" ? koboFrom(amount) : null;
  return kobo && kobo <= plan.fee_kobo ? kobo : null;
}

/** What they will owe if this is saved; null until every choice is made. */
export function newTotal(plan, credit, charge) {
  const [less, more] = [creditOf(plan, credit), chargeOf(plan, charge)];
  return less === null || more === null ? null : plan.balance_kobo - less + more;
}

/** What still has to be done before this can be saved; "" when it can. */
export function missing(plan, credit = {}, charge = {}) {
  if (!plan) return "Choose the pupil, the route, the stop and the day first.";
  if (plan.act === "same") return "They already have this place. There is nothing to save.";
  if (creditOf(plan, credit) === null) {
    return credit.kind === "amount" ? `Type a credit above zero and not more than ${naira(plan.charged_kobo)}.` : "Choose what happens to the old route's charge.";
  }
  if (chargeOf(plan, charge) === null) {
    return charge.kind === "amount" ? `Type a charge above zero and not more than ${naira(plan.fee_kobo)}.` : "Choose what to charge for the new route.";
  }
  return creditOf(plan, credit) && !(credit.reason || "").trim() ? "Say why the credit is given. The family sees it on their account." : "";
}

const options = (rows, chosen, blank) =>
  (blank ? `<option value="">${blank}</option>` : "") +
  rows.map(([value, label]) => `<option value="${esc(value)}"${String(value) === String(chosen ?? "") ? " selected" : ""}>${esc(label)}</option>`).join("");

const text = (name, label, value, { hint = "", more = "" } = {}) =>
  `<label class="field">${label}${hint ? ` <span class="hint">${hint}</span>` : ""}<input id="f-${name}" data-field="${name}" autocomplete="off" value="${esc(value)}"${more}></label>`;

const tick = (name, label, on, again = "") =>
  `<label class="tick"><input type="checkbox" id="f-${name}" data-field="${name}"${again}${on ? " checked" : ""}> ${label}</label>`;

const foot = (label) => `<p class="actions"><button type="submit" class="btn-primary">${label}</button><button type="button" data-action="home">Cancel</button></p>`;

export const totalLine = (plan, credit, charge) => {
  const total = newTotal(plan, credit, charge);
  return total === null ? "New total: choose above to see it." : `New total after saving: ${balanceWords(total).text}`;
};

const asChoices = (name, chosen, rows) =>
  rows.map(([kind, label]) =>
    `<label class="tick"><input type="radio" name="${name}" id="f-${name}-${kind}" data-choice="${name}" value="${kind}"${chosen.kind === kind ? " checked" : ""}> ${label}</label>`).join("") +
  (chosen.kind === "amount" ? text(`${name}-amount`, "Amount (₦)", chosen.amount || "", { more: ' inputmode="decimal"' }) : "");

/** What a save would do to the bill, with each suggestion to accept, change or ignore. */
export function bill(plan, credit = {}, charge = {}) {
  const weeks = `${plan.weeks_left} of ${plan.weeks_total} weeks left`;
  if (plan.act === "same") return '<section class="card" data-bill><p>They already have this place. There is nothing to save.</p></section>';
  if (plan.act === "stop") return '<section class="card" data-bill><p>Only the stop changes. Nothing is added to the bill.</p></section>';
  const gives = credit.kind === "suggested" || credit.kind === "amount";
  return [
    '<section class="card bill" data-bill><h2>What this does to the bill</h2>',
    `<p>Now: ${balanceWords(plan.balance_kobo).text}</p>`,
    plan.act === "first" ? `<p>Added: ${naira(plan.fee_kobo)}, the term's fee for ${esc(plan.new_route)}.</p>` : `<p class="quiet">${weeks}, from the day chosen.</p>`,
    plan.asks_credit
      ? `<fieldset><legend>Old route: ${esc(plan.old_route)}, charged ${naira(plan.charged_kobo)}</legend>${asChoices("credit", credit, [
        ["keep", "Keep the charge. No credit"],
        ...(plan.credit_suggested_kobo ? [["suggested", `Credit ${naira(plan.credit_suggested_kobo)}, for ${weeks}`]] : []),
        ["amount", "Credit another amount"],
      ])}${gives ? text("credit-reason", "Reason for the credit", credit.reason || "", { hint: "The family sees it.", more: ' maxlength="150" required' }) : ""}</fieldset>`
      : ["move", "end"].includes(plan.act) ? '<p>The old route has no charge left to credit.</p>' : "",
    plan.asks_charge
      ? `<fieldset><legend>New route: ${esc(plan.new_route)}, ${naira(plan.fee_kobo)} for the term</legend>${asChoices("charge", charge, [
        ["full", `Charge the full fee, ${naira(plan.fee_kobo)}`],
        ...(plan.charge_suggested_kobo && plan.charge_suggested_kobo !== plan.fee_kobo
          ? [["suggested", `Charge ${naira(plan.charge_suggested_kobo)}, for ${weeks}`]] : []),
        ["amount", "Charge another amount"],
      ])}</fieldset>` : "",
    `<p class="standing" data-total role="status">${totalLine(plan, credit, charge)}</p>`,
    '<p class="quiet">Nothing changes the bill until you save. A charge is never deleted.</p></section>',
  ].join("");
}

/** Put a pupil on a route, or move them to another. */
export function place({ data, form, ...said }) {
  const routes = data.routes.filter((r) => r.in_use);
  const route = routes.find((r) => String(r.id) === String(form.routeId));
  const { plan } = form;
  return [
    `<section class="state" data-state="place">${back()}<h1>${form.from ? `Move ${esc(form.name)}` : "Put a pupil on a bus"}</h1>`,
    '<form class="card sheet" data-form="place">',
    form.from ? `<p>Now on ${esc(form.from)}.</p>` : [
      `<label class="field">Class <select id="f-classId" data-field="classId" data-again>${options(data.classes.map((c) => [c.id, c.name]), form.classId, "Choose a class")}</select></label>`,
      form.pupils ? form.pupils.length
        ? `<label class="field">Pupil <select id="f-studentId" data-field="studentId" data-again>${options(form.pupils.map((p) =>
          [p.student_membership_id, p.place ? `${p.student}, on ${p.place.route}` : p.student]), form.studentId, "Choose a pupil")}</select></label>`
        : '<p class="blank">No pupil is placed in this class this term.</p>' : "",
    ].join(""),
    `<label class="field">Route <select id="f-routeId" data-field="routeId" data-again>${options(routes.map((r) => [r.id, r.name]), form.routeId, "Choose a route")}</select></label>`,
    route ? `<label class="field">Stop <select id="f-stopId" data-field="stopId" data-again>${options(route.stops.map((s) =>
      [s.id, `${s.name}, ${clock(s.morning_at)} and ${clock(s.afternoon_at)}`]), form.stopId, "Choose a stop")}</select></label>` : "",
    `<fieldset class="how"><legend>When do they ride?</legend>${tick("morning", "Morning", form.morning, " data-again")}${tick("afternoon", "Afternoon", form.afternoon, " data-again")}</fieldset>`,
    `<label class="field">From <input type="date" id="f-day" data-field="day" data-again value="${esc(form.day)}" min="${esc(data.term.starts_on)}" max="${esc(data.term.ends_on)}" required></label>`,
    plan ? bill(plan, form.credit, form.charge) : "",
    plan && plan.seats_warning ? `<p data-over role="alert"><span class="label label-warn">More riders than seats</span>${esc(plan.seats_warning)} You can still save.</p>` : "",
    note(said), foot("Save"), "</form></section>",
  ].join("");
}

/** Take a pupil off their route. */
export function end({ data, form, ...said }) {
  return [
    `<section class="state" data-state="end">${back()}<h1>Take ${esc(form.name)} off the bus</h1><form class="card sheet" data-form="end">`,
    `<p>On ${esc(form.from)}.</p>`,
    `<label class="field">First day off the bus <input type="date" id="f-day" data-field="day" data-again value="${esc(form.day)}" min="${esc(data.term.starts_on)}" max="${esc(data.term.ends_on)}" required></label>`,
    form.plan ? bill(form.plan, form.credit) : "", note(said), foot("Take off the bus"), "</form></section>",
  ].join("");
}

export function bus({ data, form, ...said }) {
  const f = form.values;
  return [
    `<section class="state" data-state="bus">${back()}<h1>${form.id ? `Change ${esc(form.name)}` : "Add a bus"}</h1><form class="card sheet" data-form="bus">`,
    text("name", "Name", f.name, { more: ' maxlength="60" required' }),
    text("plate_number", "Plate number", f.plate_number, { more: ' maxlength="20" required' }),
    text("seats", "Seats for pupils", f.seats, { more: ' inputmode="numeric" required' }),
    text("driver_name", "Driver's name", f.driver_name, { more: ' maxlength="120"' }),
    text("driver_phone", "Driver's phone", f.driver_phone, { more: ' inputmode="tel" maxlength="30"' }),
    `<label class="field">Attendant <span class="hint">A member of staff. They open this bus's list on their phone.</span><select id="f-attendant_id" data-field="attendant_id">${options(data.staff.map((s) => [s.id, s.name]), f.attendant_id, "Nobody yet")}</select></label>`,
    form.id ? tick("in_use", "In use", f.in_use) : "", note(said), foot("Save bus"), "</form></section>",
  ].join("");
}

const stopRow = (stop, i, all) => {
  const field = (name, label, type = "text", more = "") =>
    `<label class="field">${label} <input type="${type}" id="f-stop-${i}-${name}" data-stop="${i}" data-field="${name}" autocomplete="off" value="${esc(stop[name])}"${more}></label>`;
  return [
    `<fieldset class="stop-row" data-stop-row="${i}"><legend>Stop ${i + 1}</legend>`,
    field("name", "Name", "text", ' maxlength="80" required'), field("landmark", "Landmark", "text", ' maxlength="120"'),
    `<div class="times">${field("morning_at", "Morning pickup", "time", " required")}${field("afternoon_at", "Afternoon drop", "time", " required")}</div>`,
    `<p class="actions">${i ? `<button type="button" data-action="stop-up" data-id="${i}">Move up</button>` : ""}${all.length > 1 ? `<button type="button" data-action="stop-remove" data-id="${i}">Remove</button>` : ""}</p></fieldset>`,
  ].join("");
};

export function route({ data, form, ...said }) {
  const f = form.values;
  return [
    `<section class="state" data-state="route">${back()}<h1>${form.id ? `Change ${esc(form.name)}` : "Add a route"}</h1><form class="card sheet" data-form="route">`,
    text("name", "Name", f.name, { more: ' maxlength="80" required' }),
    `<label class="field">Bus <select id="f-bus_id" data-field="bus_id" required>${options(data.buses.filter((b) => b.in_use || b.id === f.bus_id).map((b) => [b.id, b.name]), f.bus_id, "Choose a bus")}</select></label>`,
    text("one_way", "Fee for a term, one way (₦)", f.one_way, { more: ' inputmode="decimal" required' }),
    text("both_ways", "Fee for a term, both ways (₦)", f.both_ways, { more: ' inputmode="decimal" required' }),
    form.id ? '<p class="quiet">A new fee is for pupils put on the route from now on. Bills already made do not change.</p>' : "",
    "<h2>Stops, in the order the bus reaches them in the morning</h2>", f.stops.map(stopRow).join(""),
    '<p class="actions"><button type="button" data-action="stop-add">Add a stop</button></p>',
    form.id ? tick("in_use", "In use", f.in_use) : "", note(said), foot("Save route"), "</form></section>",
  ].join("");
}
