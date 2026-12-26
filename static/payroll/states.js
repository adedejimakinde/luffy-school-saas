/** What the payroll pages share: their addresses, refusals, months and list of changes (docs/payroll.md). */

import { REFUSAL } from "../money/api.js";
import { esc, keepTogether } from "../web/html.js";

export const BASE = "/api/payroll/";
const NAMES = "January February March April May June July August September October November December".split(" ");

/** "March 2026" for "2026-03-01" or "2026-03", on one line. */
export const month = (iso) => `${NAMES[Number(iso.slice(5, 7)) - 1]}&nbsp;${iso.slice(0, 4)}`;
export const monthText = (iso) => month(iso).replace("&nbsp;", " ");

const page = (name, title, text) =>
  `<section class="state state-${name}" data-state="${name}"><h1>${title}</h1><p>${text}</p></section>`;

export function refusal(step, { portal = "", mine = false } = {}) {
  const signIn = portal
    ? `<a href="//${esc(portal)}/staff-sign-in/">Sign in again</a>`
    : "Go back to the sign-in page you came from.";
  if (step === REFUSAL.NOT_YOURS) {
    return page("not-yours", "This is not something you can open", mine
      ? "Payslips are for members of staff, once the school uses payroll here. If that should include you, ask your school office."
      : "Payroll is for the administrator, and for the bursar or the principal if the administrator allows it.");
  }
  if (step === REFUSAL.WRONG_HOST) {
    return page("wrong-host", "Payroll is on your school's own web address",
      "This page is open on the sign-in site. Open it again from your school's own address.");
  }
  if (step === REFUSAL.EXPIRED) return page("signed-out", "Your session has ended", signIn);
  if (step === REFUSAL.SIGNED_OUT) return page("signed-out", "Please sign in", signIn);
  return page("broken", "This page is not working",
    "Something went wrong on our side. Please try again in a few minutes, and tell whoever runs this system for your school.");
}

/** Words from the server, a date or a masked number never split over two lines. */
export const said = (text) => esc(keepTogether(text)).replaceAll("•••• ", "••••&nbsp;");

export const pill = (tone, text) => `<span class="pill pill-${tone}">${esc(text)}</span>`;

const TOLD = { "Not emailed": "warn", Emailed: "ok" };

function detail(d, added) {
  if (d.now === "Taken off") return `${esc(d.label)}: <b>taken off</b>, was ${said(d.was)}`;
  return `${esc(d.label)}: ${added || d.was === "None" ? "" : `${said(d.was)} is now `}<b>${said(d.now)}</b>`;
}

/** One change to somebody's pay or bank details: what, who and when. */
export const changeRow = (c, { named = true } = {}) => [
  `<li class="change"${named ? ` data-change="${esc(c.staff_id)}"` : ""}>`,
  named ? `<b>${esc(c.staff)}</b>` : "",
  c.told ? ` ${pill(TOLD[c.told] || "brand", c.told)}` : "",
  c.added ? "<p>Added to the payroll.</p>" : "",
  c.details.length
    ? `<ul>${c.details.map((d) => `<li>${detail(d, c.added)}</li>`).join("")}</ul>`
    : "",
  `<p class="quiet">${esc(c.by)}, ${said(c.at)}</p></li>`,
].join("");

export const changeList = (rows, about) => `<ul class="changes">${rows.map((c) => changeRow(c, about)).join("")}</ul>`;

export { esc };
