/**
 * Every screen of the national CA upload page, as a pure function of its state.
 *
 * One screen does the work: choose a term and a class (or every class), read
 * what stands in the way, download the file, and say when it went up. The
 * readiness check comes first and is always shown; the file is made from
 * approved scores whatever it says, so a class left out is named there.
 */

import { dayFirst, esc, keepTogether } from "../web/html.js";

function head() {
  return [
    '<div class="page-head"><div>',
    "<h1>National CA upload</h1>",
    "<p>Check each term&#39;s CA, download it, and upload it to the exam body&#39;s portal. ",
    "No file format has been published yet, so this is a file to upload by hand, not a link to the portal.</p>",
    '<p><a href="/results/ca-ledger/">CA ledger</a>: each student&#39;s CA across JSS 1 to SS 3, for WAEC CASS and NECO BECE.</p>',
    "</div></div>",
  ].join("");
}

function options(items, chosen, blank) {
  return [
    blank ? `<option value="">${esc(blank)}</option>` : "",
    ...items.map(
      (i) => `<option value="${esc(i.id)}"${String(chosen ?? "") === String(i.id) ? " selected" : ""}>${esc(i.name)}</option>`,
    ),
  ].join("");
}

function note(n) {
  return n
    ? `<div class="msg" role="alert"><span class="label label-stop">Not done</span><p>${esc(n)}</p></div>`
    : "";
}

function termName(t) {
  return `${t.label}, ${t.session}${t.is_current ? " (this term)" : ""}`;
}

function chooser({ door, picked, busy }) {
  const terms = (door.terms || []).map((t) => ({ id: t.term_id, name: termName(t) }));
  const classes = (door.classes || []).map((c) => ({ id: c.class_group_id, name: c.name }));
  return [
    '<form class="card chooser" data-form="choose">',
    '<div class="field"><label for="term_id">Term</label>',
    `<select id="term_id" name="term_id" required>${options(terms, picked.termId, "")}</select></div>`,
    '<div class="field"><label for="class_group_id">Class</label>',
    `<select id="class_group_id" name="class_group_id">${options(classes, picked.classGroupId, "All classes")}</select></div>`,
    `<button type="submit"${busy || !terms.length ? " disabled" : ""}>${busy ? "Checking&hellip;" : "Check"}</button>`,
    "</form>",
  ].join("");
}

function item(i) {
  const text = esc(keepTogether(i.text));
  return i.href ? `<li><a href="${esc(i.href)}">${text}</a></li>` : `<li>${text}</li>`;
}

function problem(p) {
  const fix = p.fix_href ? `<p><a class="btn" href="${esc(p.fix_href)}">${esc(p.fix_label || "Fix this")}</a></p>` : "";
  const items = p.items && p.items.length ? `<ul class="items">${p.items.map(item).join("")}</ul>` : "";
  return [
    `<li class="check-item" data-problem="${esc(p.key)}">`,
    `<p class="check-title">${esc(p.title)}</p>`,
    items,
    fix,
    "</li>",
  ].join("");
}

export function readiness(problems = []) {
  if (!problems.length) {
    return [
      '<section class="card readiness" data-readiness="clear" aria-labelledby="readiness-h">',
      '<h2 id="readiness-h">Readiness check</h2>',
      '<div class="msg"><span class="label label-ok">Ready</span><p>Nothing stands in the way of this upload.</p></div>',
      "</section>",
    ].join("");
  }
  return [
    '<section class="card readiness" data-readiness="problems" aria-labelledby="readiness-h">',
    '<h2 id="readiness-h">Readiness check</h2>',
    `<p>${problems.length === 1 ? "One thing to fix" : `${problems.length} things to fix`} before this upload. Each link opens the page where it is fixed.</p>`,
    `<ol class="check-list">${problems.map(problem).join("")}</ol>`,
    "</section>",
  ].join("");
}

/**
 * Who in each class still lacks an enrolment detail, under the readiness check.
 * Null when the reader is not the office, and then nothing is drawn.
 */
export function enrolmentCard(enrolment) {
  if (!enrolment) return "";
  const listed = enrolment.classes.filter((c) => c.students.length);
  return [
    '<section class="card enrolment" aria-labelledby="enrolment-h">',
    '<h2 id="enrolment-h">Enrolment details</h2>',
    "<p>Students still missing a name as on the birth certificate, date of birth, state or LGA of origin, " +
      "photo, NIN or NLIN. Each name opens the student&#39;s record.</p>",
    listed.length
      ? listed.map(enrolmentClass).join("") +
        `<p><a class="btn" href="${esc(enrolment.exportUrl)}" download>Download CSV</a></p>`
      : '<div class="msg"><span class="label label-ok">Complete</span><p>Nothing is missing.</p></div>',
    "</section>",
  ].join("");
}

function enrolmentClass({ name, size, students }) {
  return [
    `<h3>${esc(keepTogether(name))}</h3>`,
    `<p class="muted">${students.length} of ${size} ${size === 1 ? "student" : "students"} incomplete.</p>`,
    '<ul class="items">',
    students
      .map(
        (s) =>
          `<li><a href="/roll/?child=${esc(s.student_membership_id)}">${esc(keepTogether(s.name))}</a>: ` +
          `${esc(s.missing.join(", "))}</li>`,
      )
      .join(""),
    "</ul>",
  ].join("");
}

function uploadedLine(c) {
  if (!c.uploaded) return "";
  const line = `Uploaded on ${dayFirst(c.uploaded.at)} by ${esc(c.uploaded.by)}`;
  if (!c.reopened) return `<p class="uploaded" data-uploaded="${esc(c.class_group_id)}">${line}</p>`;
  return [
    `<p class="uploaded" data-uploaded="${esc(c.class_group_id)}">${line}</p>`,
    `<p class="reopened">Reopened on ${dayFirst(c.reopened.at)} by ${esc(c.reopened.by)}: ${esc(c.reopened.reason)}</p>`,
  ].join("");
}

function reopenForm(c, n) {
  return [
    `<form class="reopen" data-form="reopen" data-class="${esc(c.class_group_id)}">`,
    `<label for="reason_${esc(c.class_group_id)}">Why is ${esc(c.name)}&#39;s CA being reopened?</label>`,
    `<textarea id="reason_${esc(c.class_group_id)}" name="reason" rows="3" maxlength="1000" required></textarea>`,
    note(n),
    '<div class="actions"><button type="submit">Reopen</button>',
    '<button type="button" class="btn-quiet" data-action="cancel-reopen">Cancel</button></div>',
    "</form>",
  ].join("");
}

function classRow(c, { door, reopening, reopenNote }) {
  const locked = c.uploaded && !c.reopened;
  const actions = [];
  if (!c.uploaded && c.approved && door.may_mark_uploaded) {
    actions.push(`<button type="button" data-action="mark" data-class="${esc(c.class_group_id)}">Mark as uploaded</button>`);
  }
  if (locked && door.may_reopen && String(reopening) !== String(c.class_group_id)) {
    actions.push(
      `<button type="button" class="btn-quiet" data-action="open-reopen" data-class="${esc(c.class_group_id)}">Reopen for changes</button>`,
    );
  }
  return [
    `<li class="class-row" data-class-row="${esc(c.class_group_id)}">`,
    `<p class="class-name">${esc(keepTogether(c.name))}</p>`,
    `<p class="muted">${esc(c.children)} ${c.children === 1 ? "child" : "children"}. Results ${esc(c.state)}.</p>`,
    uploadedLine(c),
    locked ? '<p class="muted">CA marks covered by this upload cannot be changed.</p>' : "",
    actions.length ? `<div class="actions">${actions.join("")}</div>` : "",
    String(reopening) === String(c.class_group_id) ? reopenForm(c, reopenNote) : "",
    "</li>",
  ].join("");
}

function exportCard({ check, busy, download }) {
  const approved = (check.classes || []).some((c) => c.approved);
  return [
    '<section class="card export" aria-labelledby="export-h">',
    '<h2 id="export-h">Download the file</h2>',
    approved
      ? "<p>One row per child per subject, from approved scores only. Each download is written in the setup log.</p>"
      : "<p>No class here has approved results yet, so there is nothing to download.</p>",
    '<div class="actions">',
    `<button type="button" data-action="export" data-format="xlsx"${approved && !busy ? "" : " disabled"}>Download Excel</button>`,
    `<button type="button" class="btn-quiet" data-action="export" data-format="csv"${approved && !busy ? "" : " disabled"}>Download CSV</button>`,
    "</div>",
    download
      ? `<p class="download"><a class="btn" href="${esc(download.url)}" download="${esc(download.name)}">Save ${esc(download.name)}</a></p>`
      : "",
    "</section>",
  ].join("");
}

/** The one working screen. `check` is null until the first check comes back. */
/**
 * The school's national numbers: the NSIN every record carries, the WAEC and
 * NECO centre numbers and the EMIS officer. The principal and an administrator
 * change them here; the EMIS officer reads them. All optional.
 */
export function numbersCard({ numbers = {}, keeps = false, busy = false, n = null, saved = false } = {}) {
  const fields = [
    ["nsin", "NSIN (National School Identification Number)", 64],
    ["waec_centre_number", "WAEC centre number", 32],
    ["neco_centre_number", "NECO centre number", 32],
  ];
  const parts = ['<section class="card numbers" aria-labelledby="national">', '<h2 id="national">National numbers</h2>'];
  if (!keeps) {
    parts.push(
      '<dl class="numbers-list">',
      ...fields.map(([key, label]) => `<dt>${esc(label)}</dt><dd>${esc(numbers[key]) || "Not set"}</dd>`),
      "</dl>",
      '<p class="muted">The principal or an administrator changes these.</p>',
      "</section>",
    );
    return parts.join("");
  }
  const staff = numbers.staff || [];
  parts.push(
    '<form class="numbers-form" data-form="national">',
    ...fields.map(
      ([key, label, max]) =>
        `<div class="field"><label for="${key}">${esc(label)}</label><input id="${key}" name="${key}" value="${esc(numbers[key] || "")}" maxlength="${max}" autocomplete="off"></div>`,
    ),
    '<div class="field"><label for="emis_officer">EMIS officer</label>',
    `<select id="emis_officer" name="emis_officer">${options(
      staff.map((m) => ({ id: m.membership_id, name: m.label })),
      numbers.emis_officer,
      "Nobody",
    )}</select>`,
    '<span class="muted">One member of staff, who may then use this page and keep the children&#39;s NIN and NLIN.</span></div>',
    note(n),
    saved ? '<div class="msg" role="status"><span class="label label-ok">Saved</span><p>The national numbers are saved.</p></div>' : "",
    `<button type="submit"${busy ? " disabled" : ""}>Save national numbers</button>`,
    "</form>",
    "</section>",
  );
  return parts.join("");
}

export function page({
  door = {},
  picked = {},
  check = null,
  note: n = null,
  busy = false,
  download = null,
  reopening = null,
  reopenNote = null,
  numbersNote = null,
  numbersSaved = false,
  enrolment = null,
} = {}) {
  const parts = ['<section class="state state-page" data-state="page">', head(), chooser({ door, picked, busy })];
  if (!(door.terms || []).length) parts.push("<p>No term has been set up yet. Terms are added on the setup page.</p>");
  parts.push(note(n));
  if (check) {
    parts.push(`<p class="term">${esc(check.term)}</p>`);
    parts.push(readiness(check.problems || []));
    parts.push(enrolmentCard(enrolment));
    parts.push(exportCard({ check, busy, download }));
    parts.push(
      '<section class="card classes" aria-labelledby="classes-h">',
      '<h2 id="classes-h">Upload by class</h2>',
      "<p>Once a class&#39;s file is on the portal, mark it as uploaded. Its CA marks are then locked against change.</p>",
      `<ul class="class-rows">${(check.classes || []).map((c) => classRow(c, { door, reopening, reopenNote })).join("")}</ul>`,
      "</section>",
    );
  }
  if (door.numbers) parts.push(numbersCard({ numbers: door.numbers, keeps: door.may_keep_numbers, busy, n: numbersNote, saved: numbersSaved }));
  parts.push("</section>");
  return parts.join("");
}

export function notYours({ detail = "" } = {}) {
  return `<section class="state" data-state="not-yours"><h1>This page is not yours</h1><p>${esc(detail) || "The national CA upload is for the principal, an administrator and the school's EMIS officer."}</p></section>`;
}

export function wrongHost() {
  return '<section class="state" data-state="wrong-host"><h1>This page lives on your school&#39;s own web address</h1></section>';
}

export function signedOut({ portal = "", expired = false } = {}) {
  const back = portal ? `<p><a href="//${esc(portal)}/staff-sign-in/">Sign in again</a></p>` : "";
  return `<section class="state" data-state="signed-out"><h1>${expired ? "Your session has ended" : "Please sign in"}</h1>${back}</section>`;
}

export function broken() {
  return '<section class="state" data-state="broken"><h1>This page is not working</h1><p>Please try again in a few minutes.</p></section>';
}
