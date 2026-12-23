/**
 * Every screen the applicants page can show, as a pure function of what the API said.
 *
 * Nothing here is an authority question: the server refuses each act to whoever may not
 * do it, and `may_accept` and `moves` only decide which buttons are worth drawing.
 */

import { dayFirst, emptyState, esc, keepTogether } from "../web/html.js";
import { listUrl } from "./api.js";
import { actsFor, done, form, select, text } from "./panels.js";

/** Which of the design's label colours a status wears. */
const TONE = { new: "brand", invited: "warn", scored: "warn", offered: "brand", accepted: "ok", declined: "", withdrawn: "", not_admitted: "" };
export const pill = (status, label) => `<span class="pill${TONE[status] ? ` pill-${TONE[status]}` : " pill-plain"}">${esc(label)}</span>`;

const anyFilter = (f) => Boolean(f.status || f.className || f.q);

export function list(body, filters) {
  const total = body.statuses.reduce((n, s) => n + s.count, 0);
  const chip = (value, label, count) =>
    `<button type="button" class="chip" data-action="status" data-status="${esc(value)}" aria-pressed="${filters.status === value}">${esc(label)} <b>${count}</b></button>`;
  const head =
    '<div class="page-head"><h1>Applicants</h1><button type="button" data-action="settings">Admissions settings</button></div>' +
    `<p class="hint">${esc(keepTogether(body.open_sentence))}${body.is_open ? ' <a href="/apply/">See the form</a>' : ""}</p>`;
  if (!total && !anyFilter(filters)) {
    return head + emptyState({
      key: "applicants", icon: "i-people", title: "No applicants yet",
      text: body.is_open ? "Applications sent from your form will be listed here." : "Switch on online applications, and parents can apply on your school's site.",
      action: body.is_open ? null : { data: "settings", label: "Admissions settings" },
    });
  }
  return [
    head,
    `<div class="chips" role="group" aria-label="Status">${chip("", "All", total)}${body.statuses.map((s) => chip(s.value, s.label, s.count)).join("")}</div>`,
    '<form class="filters" data-filters role="search">',
    select("class_name", "Class", [{ value: "", label: "Every class" }, ...body.classes.map((c) => ({ value: c.value, label: `${c.label} (${c.count})` }))], filters.className),
    text("q", "Name, phone or reference", filters.q, { type: "search" }),
    '<button type="submit">Search</button></form>',
    body.rows.length
      ? `<div class="card"><ul class="applicants">${body.rows.map(row).join("")}</ul></div>`
      : '<p class="blank">Nobody matches. Choose another status or class.</p>',
    '<div class="actions under">',
    body.pages > 1
      ? `<button type="button" data-action="page" data-page="${body.page - 1}"${body.page <= 1 ? " disabled" : ""}>Newer</button><span class="hint">Page ${body.page} of ${body.pages}</span><button type="button" data-action="page" data-page="${body.page + 1}"${body.page >= body.pages ? " disabled" : ""}>Older</button>`
      : "",
    body.rows.length ? `<a class="btn" href="${esc(listUrl(filters, true))}" download>Download this list (CSV)</a>` : "",
    "</div>",
  ].join("");
}

const row = (a) =>
  `<li><a class="applicant" href="#${esc(a.id)}"><span class="who"><strong>${esc(a.child)}</strong>` +
  `<span class="hint">${esc(keepTogether(a.class_applied_for))}, ${esc(a.reference)}, sent ${esc(a.sent_on)}</span>` +
  `<span class="hint">${esc(a.guardian)}, ${esc(a.phone)}${a.fee_received ? ". Form fee received" : ""}</span></span>${pill(a.status, a.status_label)}</a></li>`;

const facts = (rows) =>
  `<dl class="facts">${rows.filter(([, value]) => value).map(([name, value]) => `<div><dt>${esc(name)}</dt><dd>${esc(value)}</dd></div>`).join("")}</dl>`;

export function one(a, { act = "", problem = "", accept = null, typed = {}, result = null } = {}) {
  const acts = actsFor(a);
  const test = a.test_on ? `${dayFirst(a.test_on)}, ${a.test_at}, ${a.test_venue}` : "";
  return [
    '<p class="back"><a href="#">Back to applicants</a></p>',
    `<div class="page-head"><h1>${esc(a.child)}</h1>${pill(a.status, a.status_label)}</div>`,
    `<p class="hint">${esc(a.reference)}, sent ${esc(a.sent_on)}</p>`,
    result ? done(result) : "",
    act
      ? form(act, a, { problem, accept, typed })
      : `${problem ? `<p class="problem" role="alert">${esc(problem)}</p>` : ""}<div class="actions acts">${acts.map((x) => `<button type="button" data-action="open" data-act="${x.act}"${x.main ? ' class="btn-primary"' : ""}>${esc(x.label)}</button>`).join("")}` +
        `${a.letter_url ? `<a class="btn" href="${esc(a.letter_url)}" download>Offer letter (PDF)</a>` : ""}</div>` +
        (a.status === "offered" && !a.may_accept ? '<p class="hint">When the family accepts, your school&#39;s administrator adds the child to the roll from here.</p>' : ""),
    '<section class="card"><h2>The child</h2>',
    facts([
      ["Class applied for", keepTogether(a.class_applied_for)], ["Date of birth", dayFirst(a.date_of_birth)], ["Sex", a.sex],
      ["Previous school", a.previous_school], ["State of origin", a.state_of_origin], ["LGA of origin", a.lga_of_origin],
      ["Entrance test", test], ["Test score", a.score ? `${a.score} out of ${a.out_of}` : ""],
      ["Class offered", keepTogether(a.offered_class)], ["Resumption date", a.resumes_on ? dayFirst(a.resumes_on) : ""],
    ]),
    a.student_membership_id ? '<p><a href="/roll/">Open the roll</a></p>' : "",
    '</section><section class="card"><h2>Parent or guardian</h2>',
    facts([["Name", a.guardian], ["Relationship", a.relationship], ["Phone", a.phone], ["Email", a.email], ["Address", a.address]]),
    `<details><summary>Agreed to the privacy notice on ${esc(a.consented_at)}</summary><p class="notice-text">${esc(a.notice_text)}</p></details>`,
    '</section><section class="card"><h2>Papers</h2>',
    papers(a),
    '</section><section class="card"><h2>Form fee</h2>',
    a.fee_note ? `<p>${esc(a.fee_note)}</p>` : '<p class="blank">Not noted.</p>',
    '<p class="hint">A note only. It is not in your fee books.</p>',
    act === "fee" ? "" : `<div class="actions"><button type="button" data-action="open" data-act="fee">${a.fee_note ? "Correct the note" : "Form fee received"}</button>${a.fee_note ? '<button type="button" class="again" data-action="fee-off">Take the note back</button>' : ""}</div>`,
    '</section><section class="card"><h2>What happened</h2><ol class="events">',
    a.events.map((e) => `<li><strong>${esc(keepTogether(e.summary))}</strong><span class="hint">${esc(e.by)}, ${esc(e.at)}</span>${e.note ? `<span>${esc(e.note)}</span>` : ""}</li>`).join(""),
    "</ol></section>",
  ].join("");
}

function papers(a) {
  const line = (p) =>
    p.ready
      ? `<li><a href="${esc(p.url)}" target="_blank" rel="noopener">${esc(p.label)}</a></li>`
      : `<li>${esc(p.label)}: ${p.processing ? "still being checked. Open this page again in a minute." : esc(p.problem || "could not be used.")}</li>`;
  const lost = a.papers_not_kept.map((label) => `<li>${esc(label)}: there was no room to keep it, so the parent was asked to bring it.</li>`);
  const all = [...a.papers.map(line), ...lost];
  return all.length ? `<ul class="papers">${all.join("")}</ul>` : '<p class="blank">None sent. The parent can bring them to the school.</p>';
}

export function settings(s, { problem = "", noticeProblem = "", saved = "", typed = null } = {}) {
  const v = typed || s;
  return [
    '<p class="back"><a href="#">Back to applicants</a></p><h1>Admissions settings</h1>',
    `<p class="hint">${esc(keepTogether(s.open_sentence))}</p>`,
    saved ? `<p class="saved-line" role="status">${esc(saved)}</p>` : "",
    '<form class="card act" data-notice novalidate><h2>Privacy notice</h2>',
    "<p>Parents agree to this when they apply, and each application keeps the exact words they agreed to.</p>",
    s.notice_saved ? `<p class="hint">${esc(s.notice_saved_line)}</p>` : `<p class="starter">${esc(s.starter_label)}</p>`,
    noticeProblem ? `<p class="problem" role="alert">${esc(noticeProblem)}</p>` : "",
    `<div class="field"><label for="notice_text">Your school's privacy notice</label><textarea id="notice_text" name="notice_text" rows="14" maxlength="6000"${s.may_save_notice ? "" : " readonly"}>${esc(v.notice_text ?? s.notice_text)}</textarea></div>`,
    s.may_save_notice ? '<div class="actions"><button type="submit">Save the notice</button></div>' : '<p class="hint">The principal or the administrator saves this.</p>',
    '</form><form class="card act" data-settings novalidate><h2>Online applications</h2>',
    problem ? `<p class="problem" role="alert">${esc(problem)}</p>` : "",
    s.notice_saved ? "" : '<p class="hint">Save the privacy notice above first. Until then, online applications cannot be switched on.</p>',
    `<label class="choice"><input type="checkbox" name="is_on"${v.is_on ? " checked" : ""}${s.notice_saved || v.is_on ? "" : " disabled"}><span><strong>Accept online applications</strong><span class="hint">Parents apply at ${esc(s.form_url)}</span></span></label>`,
    '<fieldset><legend>Classes open for admission</legend><div class="years">',
    s.years.length
      ? s.years.map((y) => `<label class="choice"><input type="checkbox" name="open_classes" value="${esc(y)}"${v.open_classes.includes(y) ? " checked" : ""}><span>${esc(y)}</span></label>`).join("")
      : '<p class="blank">No classes yet. They are made on the Setup page.</p>',
    "</div></fieldset>",
    text("closes_on", "Closing date (optional)", v.closes_on || "", { type: "date", hint: "The last day a parent can apply." }),
    text("form_fee", "Application form fee in naira (optional)", v.form_fee, { mode: "decimal", hint: "Shown on the form. Staff note on each application when it is paid. It is not added to your fee books." }),
    text("reference_letters", "Letters for the reference", v.reference_letters, { max: 8, hint: `Blank uses ${s.default_letters}, as in ${s.default_letters}-APP-2027-0042.` }),
    `<div class="field"><label for="offer_text">Your words on the offer letter</label><textarea id="offer_text" name="offer_text" rows="6" maxlength="1500">${esc(v.offer_text || s.default_offer_text)}</textarea><p class="hint">The letter already has your crest, the child's name, the class and the resumption date.</p></div>`,
    '<div class="actions"><button type="submit">Save the settings</button></div></form>',
  ].join("");
}

const refused = (title, said) => `<section class="state state-refused" role="alert"><h1>${title}</h1><p>${said}</p></section>`;

export const notYours = ({ detail = "" } = {}) =>
  refused("This page is not yours", esc(detail) || "Applicants are seen by the principal, the vice principal and the administrator.");
export const missing = () => refused("Not found", 'There is no such applicant at this school. <a href="/applicants/">See your applicants</a>');
export const signedOut = ({ portal = "", expired = false } = {}) =>
  refused(expired ? "Your session has ended" : "You are signed out", `${portal ? `<a href="//${esc(portal)}/staff-sign-in/">Sign in</a>` : "Sign in"} again to carry on.`);
export const broken = () => refused("Something went wrong", "This page could not be loaded. Please try again in a moment.");
