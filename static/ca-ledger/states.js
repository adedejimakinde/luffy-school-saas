/**
 * Every screen of the CA ledger page, as a pure function of its state.
 *
 * One screen: choose the sheet, the session and the class; read what to look at;
 * open or download a subject's sheet; say when it was submitted.
 */

import { dayFirst, esc, keepTogether } from "../web/html.js";

const JSS3 = [
  [0, "Leave out"],
  [1, "First term"],
  [2, "First and second terms"],
];

function options(items, chosen) {
  return items
    .map(([v, l]) => `<option value="${esc(v)}"${String(chosen ?? "") === String(v) ? " selected" : ""}>${esc(l)}</option>`)
    .join("");
}

function field(name, label, items, chosen) {
  return [
    `<div class="field"><label for="${name}">${label}</label>`,
    `<select id="${name}" name="${name}" required>${options(items, chosen)}</select></div>`,
  ].join("");
}

function alertNote(n) {
  return n ? `<div class="msg" role="alert"><span class="label label-stop">Not done</span><p>${esc(n)}</p></div>` : "";
}

function chooser({ door, picked, busy }) {
  const classes = (door.classes || []).filter((c) => c.exam === picked.exam).map((c) => [c.class_group_id, c.name]);
  return [
    '<form class="card chooser" data-form="choose">',
    field("exam", "Sheet", [["waec", "WAEC CASS (SS 1 to SS 3)"], ["neco", "NECO BECE (JSS 1 and JSS 2)"]], picked.exam),
    field("session", "Session", (door.sessions || []).map((s) => [s, s]), picked.session),
    field("class_group_id", "Class", classes, picked.classGroupId),
    picked.exam === "neco" ? field("jss3_terms", "JSS 3 terms before the exam", JSS3, picked.jss3Terms) : "",
    `<button type="submit"${busy || !classes.length ? " disabled" : ""}>${busy ? "Working&hellip;" : "Check"}</button>`,
    classes.length ? "" : '<p class="muted">No class here is named as one of these years, like SS 2A or JSS 1.</p>',
    "</form>",
  ].join("");
}

function item(i) {
  const text = esc(keepTogether(i.text));
  return i.href ? `<li><a href="${esc(i.href)}">${text}</a></li>` : `<li>${text}</li>`;
}

export function readiness(problems = []) {
  return [
    `<section class="card readiness" data-readiness="${problems.length ? "problems" : "clear"}" aria-labelledby="readiness-h">`,
    '<h2 id="readiness-h">Readiness check</h2>',
    problems.length
      ? `<p>${problems.length === 1 ? "One thing" : `${problems.length} things`} to look at. The sheets can still be downloaded.</p>`
      : '<div class="msg"><span class="label label-ok">Ready</span><p>Nothing to fix on these sheets.</p></div>',
    '<ol class="check-list">',
    ...problems.map((p) =>
      [
        `<li class="check-item" data-problem="${esc(p.key)}"><p class="check-title">${esc(p.title)}</p>`,
        p.items && p.items.length ? `<ul class="items">${p.items.map(item).join("")}</ul>` : "",
        p.fix_href ? `<p><a class="btn" href="${esc(p.fix_href)}">${esc(p.fix_label || "Fix this")}</a></p>` : "",
        "</li>",
      ].join(""),
    ),
    "</ol></section>",
  ].join("");
}

function reasonForm({ form, id, label, button, note, before = "" }) {
  return [
    `<form class="reopen" data-form="${form}" data-id="${esc(id)}">${before}`,
    `<label for="reason_${esc(id)}">${esc(label)}</label>`,
    `<textarea id="reason_${esc(id)}" name="reason" rows="3" maxlength="1000" required></textarea>`,
    alertNote(note),
    `<div class="actions"><button type="submit">${button}</button>`,
    '<button type="button" class="btn-quiet" data-action="cancel">Cancel</button></div></form>',
  ].join("");
}

function repeatRow(r, { door, asking, askNote }) {
  const id = `${r.student_membership_id}-${r.year}`;
  const open = asking === `session:${id}`;
  const others = r.sessions.filter((s) => s !== r.used).map((s) => [s, s]);
  return [
    `<li class="class-row"><p class="class-name">${esc(r.name)}, ${esc(r.label)}</p>`,
    `<p>${r.sessions.map(esc).join(" and ")}. The sheets use <b>${esc(r.used)}</b>.</p>`,
    r.reason ? `<p class="muted">Chosen by ${esc(r.chosen_by)}: ${esc(r.reason)}</p>` : "",
    door.may_submit && !open
      ? `<div class="actions"><button type="button" class="btn-quiet" data-action="ask" data-ask="session:${esc(id)}">Use another session</button></div>`
      : "",
    open
      ? reasonForm({
          form: "session", id, label: "Why is this session used?", button: "Use this session", note: askNote,
          before: field("use_session", "Session to use", others, others[0] && others[0][0]),
        })
      : "",
    "</li>",
  ].join("");
}

function subjectRow(s, { door, check, busy, asking, askNote }) {
  const id = esc(s.subject_id);
  const open = asking === `reopen:${s.subject_id}`;
  const off = busy ? " disabled" : "";
  return [
    `<li class="class-row" data-subject="${id}"><p class="class-name">${esc(s.name)}</p>`,
    `<p class="muted">${esc(s.students)} of ${esc(check.students)} students in the class.</p>`,
    s.submitted ? `<p class="uploaded">Submitted on ${dayFirst(s.submitted.at)} by ${esc(s.submitted.by)}</p>` : "",
    s.reopened
      ? `<p class="reopened">Reopened on ${dayFirst(s.reopened.at)} by ${esc(s.reopened.by)}: ${esc(s.reopened.reason)}</p>`
      : "",
    s.locked ? '<p class="muted">The CA on this sheet cannot be changed.</p>' : "",
    s.locked && s.may_submit ? "<p>A newer term is on it now. Mark it again once that is submitted too.</p>" : "",
    '<div class="actions">',
    `<button type="button" class="btn-quiet" data-action="view" data-subject="${id}"${off}>View</button>`,
    door.may_submit && s.may_submit
      ? `<button type="button" data-action="submit" data-subject="${id}"${off}>Mark as submitted</button>`
      : "",
    door.may_reopen && s.locked && !open
      ? `<button type="button" class="btn-quiet" data-action="ask" data-ask="reopen:${id}">Reopen for changes</button>`
      : "",
    "</div>",
    open
      ? reasonForm({ form: "reopen", id: s.subject_id, label: `Why is ${s.name} being reopened?`, button: "Reopen", note: askNote })
      : "",
    "</li>",
  ].join("");
}

/** One subject's sheet, as the Excel file has it. It scrolls sideways inside its own box. */
export function sheetView(sheet) {
  return [
    `<section class="card sheet-view" aria-labelledby="sheet-h"><h2 id="sheet-h">${esc(sheet.subject)}</h2>`,
    `<p class="muted">${esc(sheet.title)}</p>`,
    `<div class="table-scroll" tabindex="0" role="region" aria-labelledby="sheet-h"><table><thead><tr>${sheet.headings
      .map((h) => `<th scope="col">${esc(h)}</th>`)
      .join("")}</tr></thead><tbody>`,
    ...sheet.rows.map((r) => `<tr>${r.map((v, i) => (i ? `<td>${esc(v)}</td>` : `<th scope="row">${esc(v)}</th>`)).join("")}</tr>`),
    "</tbody></table></div>",
    ...(sheet.notes || []).map((n) => `<p class="muted">${esc(n)}</p>`),
    '<div class="actions"><button type="button" class="btn-quiet" data-action="close-sheet">Close</button></div></section>',
  ].join("");
}

function downloads({ check, busy, download }) {
  const off = check.subjects.length && !busy ? "" : " disabled";
  const button = ([format, label], i) =>
    `<button type="button"${i ? ' class="btn-quiet"' : ""} data-action="export" data-format="${format}"${off}>Download ${label}</button>`;
  return [
    '<section class="card export" aria-labelledby="export-h"><h2 id="export-h">Download the sheets</h2>',
    check.subjects.length
      ? `<p>${esc(check.title)}. One sheet for each subject, in one file, from approved scores only. This is not an official form. Each download is written in the setup log.</p>`
      : "<p>This class has no approved CA yet, so there is no sheet to download.</p>",
    `<div class="actions">${[["xlsx", "Excel"], ["csv", "CSV"], ["pdf", "PDF"]].map(button).join("")}</div>`,
    download
      ? `<p class="download"><a class="btn" href="${esc(download.url)}" download="${esc(download.name)}">Save ${esc(download.name)}</a></p>`
      : "",
    "</section>",
  ].join("");
}

export function page(state = {}) {
  const { door = {}, check = null, note = null, sheet = null } = state;
  const parts = [
    '<section class="state state-page" data-state="page">',
    '<div class="page-head"><div><h1>CA ledger</h1>',
    "<p>Each student&#39;s CA from JSS 1 to SS 3, from scores the school has approved. Nothing here can be edited: a wrong mark is corrected where it was entered.</p>",
    '<p><a href="/results/national-ca/">Back to National CA</a></p></div></div>',
    (door.sessions || []).length ? chooser(state) : "<p>No term has been set up yet. Terms are added on the setup page.</p>",
    alertNote(note),
  ];
  if (check) {
    parts.push(`<p class="term">${esc(check.class_name)}, ${esc(check.session)}</p>`, readiness(check.problems));
    if (check.left.length) {
      parts.push(`<p class="muted">Left during the session, so not on these sheets: ${check.left.map(esc).join("; ")}.</p>`);
    }
    if (check.repeats.length) {
      parts.push(
        '<section class="card classes" aria-labelledby="repeats"><h2 id="repeats">Repeated years</h2>',
        `<ul class="class-rows">${check.repeats.map((r) => repeatRow(r, state)).join("")}</ul></section>`,
      );
    }
    parts.push(downloads(state));
    if (sheet) parts.push(sheetView(sheet));
    if (check.subjects.length) {
      parts.push(
        '<section class="card classes" aria-labelledby="subjects-h"><h2 id="subjects-h">Sheets by subject</h2>',
        "<p>Once a sheet is entered on the portal, mark it as submitted. The CA on it is then locked against change.</p>",
        `<ul class="class-rows">${check.subjects.map((s) => subjectRow(s, state)).join("")}</ul></section>`,
      );
    }
  }
  parts.push("</section>");
  return parts.join("");
}

function plainState(name, heading, more = "") {
  return `<section class="state" data-state="${name}"><h1>${heading}</h1>${more}</section>`;
}

export function notYours({ detail = "" } = {}) {
  return plainState(
    "not-yours", "This page is not yours",
    `<p>${esc(detail) || "The CA ledger is for the principal, an administrator and the school&#39;s EMIS officer."}</p>`,
  );
}

export function wrongHost() {
  return plainState("wrong-host", "This page lives on your school&#39;s own web address");
}

export function signedOut({ portal = "", expired = false } = {}) {
  return plainState(
    "signed-out", expired ? "Your session has ended" : "Please sign in",
    portal ? `<p><a href="//${esc(portal)}/staff-sign-in/">Sign in again</a></p>` : "",
  );
}

export function broken() {
  return plainState("broken", "This page is not working", "<p>Please try again in a few minutes.</p>");
}
