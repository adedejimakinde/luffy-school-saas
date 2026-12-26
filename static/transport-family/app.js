/** A parent's page: each of their own children's bus, stop and times, and the school's number. */

import { dayFirst, esc, keepTogether } from "../web/html.js";
import { getJson } from "../web/http.js";

const page = (name, title, text) =>
  `<section class="state state-${name}" data-state="${name}"><h1>${title}</h1><p>${text}</p></section>`;

const tel = (number) => `<a href="tel:${esc(number.replace(/[^\d+]/g, ""))}">${esc(number)}</a>`;

function child(one) {
  const { ride } = one;
  const heading = `<h2>${esc(one.name)}${one.class_name ? `, ${esc(keepTogether(one.class_name))}` : ""}</h2>`;
  if (!ride) return `<section class="card" data-child>${heading}<p class="blank">Not on a school bus.</p></section>`;
  const line = (label, value) => (value ? `<p>${label}: <b>${value}</b></p>` : "");
  return [
    `<section class="card" data-child>${heading}`,
    line("Bus", esc(ride.bus)), line("Route", esc(ride.route)),
    line("Stop", `${esc(ride.stop)}${ride.landmark ? `</b>, ${esc(ride.landmark)}<b>` : ""}`),
    line("Morning pickup", esc(ride.morning)), line("Afternoon drop", esc(ride.afternoon)),
    `<p class="quiet">From ${esc(dayFirst(ride.starts_on))}.</p>`,
    ride.driver_name ? line("Driver", `${esc(ride.driver_name)}${ride.driver_phone ? `, ${tel(ride.driver_phone)}` : ""}`) : "",
    "</section>",
  ].join("");
}

export function htmlFor(state, { portal = "" } = {}) {
  if (state.step === "signed-out") {
    return page("signed-out", "Please sign in", portal ? `<a href="//${esc(portal)}/sign-in/">Sign in again</a>` : "Go back to the sign-in page you came from.");
  }
  if (state.step === "wrong-host") {
    return page("wrong-host", "This page is on the school's own web address", "Open it again from your child's school's address.");
  }
  if (state.step === "not-yours") {
    return page("not-yours", "There is nothing to show here",
      "Either this school does not show its buses here, or no child here is linked to you. The school office can help.");
  }
  if (state.step !== "family") return page("broken", "This page is not working", "Please try again in a few minutes.");
  return [
    '<section class="state" data-state="family"><h1>School bus</h1><p><a href="/cards/">Back to report cards</a></p>',
    state.children.map(child).join(""),
    state.contact_number ? `<p data-contact>Questions about the bus? Call the school's transport number: ${tel(state.contact_number)}</p>` : "",
    "</section>",
  ].join("");
}

const STEPS = { 200: "family", 401: "signed-out", 403: "not-yours", 404: "not-yours" };

export async function mount(root, { fetchImpl = fetch } = {}) {
  let state = { step: "wrong-host" };
  if (root.dataset.onSchool === "yes") {
    try {
      const { status, body } = await getJson("/api/transport/family/", { fetchImpl });
      state = { ...(status === 200 ? body : {}), step: STEPS[status] || "broken" };
    } catch {
      state = { step: "broken" };
    }
  }
  root.innerHTML = htmlFor(state, { portal: root.dataset.portal || "" });
  return state;
}

if (typeof document !== "undefined") {
  const root = document.getElementById("transport-family");
  if (root) mount(root);
}
