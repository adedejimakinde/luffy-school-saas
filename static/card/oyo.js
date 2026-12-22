/**
 * The Oyo State report sheet, as the family's page draws it.
 *
 * Everything comes off `payload.oyo` (`results/oyo_card.py`), the same object the
 * PDF is rendered from, and **every figure arrives as a string**: this renderer
 * does no arithmetic, so the page and the file cannot disagree, and no figure out
 * of 200 can appear (`docs/oyo-template.md`).
 */

import { esc } from "../web/html.js";

const dash = (value) => (value === null || value === undefined || value === "" ? "-" : esc(value));
const blankLine = (value) => (value ? esc(value) : '<span class="oyo-fill" aria-label="not recorded"></span>');

export function oyoCard(payload, { pdfUrl = null } = {}) {
  const o = payload.oyo;
  return [
    head(payload, o, pdfUrl),
    who(o),
    grid(o),
    below(o),
    traits(o),
    remarks(payload),
  ].join("");
}

function head(payload, o, pdfUrl) {
  const photo = o.photo
    ? `<img class="oyo-photo" src="${esc(o.photo)}" alt="Photo of ${esc(o.student_name)}" width="84" height="104">`
    : "";
  const crest = o.crest ? `<img class="oyo-crest" src="${esc(o.crest)}" alt="" width="64" height="64">` : "";
  return [
    '<header class="masthead oyo-head">',
    photo,
    crest,
    `<h1>${esc(o.school_name)}</h1>`,
    o.address ? `<p>${esc(o.address)}</p>` : "",
    o.motto ? `<p>Motto: ${esc(o.motto)}</p>` : "",
    o.approval_no ? `<p>Ministry approval no.: ${esc(o.approval_no)}</p>` : "",
    `<p class="term">${esc(payload.term_label)} &middot; ${esc(payload.academic_session)}</p>`,
    payload.is_revised ? '<p class="revised">Revised</p>' : "",
    pdfUrl
      ? `<p class="pdf-link"><a class="btn" href="${esc(pdfUrl)}" target="_blank" rel="noopener">Download PDF</a></p>`
      : "",
    "</header>",
  ].join("");
}

function who(o) {
  const item = (label, value) => `<div><dt>${label}</dt><dd>${value}</dd></div>`;
  const number = (v) => (v === null || v === undefined ? "" : esc(v));
  return [
    '<dl class="oyo-facts">',
    item("Name", esc(o.student_name)),
    item("Admission no.", esc(o.admission_number)),
    item("Class", esc(o.class_name)),
    item("Sex", esc(o.sex)),
    item("Date of birth", esc(o.date_of_birth)),
    item("State of origin", blankLine(o.state_of_origin)),
    item("LGA of origin", blankLine(o.lga_of_origin)),
    item("No. in class", esc(o.class_size)),
    o.position ? item(o.third_term ? "Position (on the cumulative average)" : "Position", esc(o.position)) : "",
    item("Days opened", number(o.days_opened)),
    item("Days present", number(o.days_present)),
    item("Days absent", number(o.days_absent)),
    item("Open Day attended", `${esc(o.open_day_attended)}${o.open_day_date ? ` (${esc(o.open_day_date)})` : ""}`),
    item("Term ended", esc(o.term_ended)),
    item("Next term begins", esc(o.next_term_begins)),
    o.third_term ? item("Promotion status", esc(o.promotion)) : "",
    "</dl>",
  ].join("");
}

function grid(o) {
  const third = o.third_term;
  const heads = [
    "Subject", "Att", "NB", "OD", "TB", "ST", "TT", "CA /60", "CA /30", "Exam /70", "Total /100", "Grade", "Remark",
    ...(third ? ["T1", "T2", "T3", "Cum.", "C.Gr"] : []),
  ];
  const row = (s) =>
    [
      `<tr><th scope="row">${esc(s.name)}</th>`,
      ...s.parts.map((p) => `<td class="n">${dash(p)}</td>`),
      `<td class="n">${dash(s.ca_60)}</td><td class="n">${dash(s.ca_30)}</td><td class="n">${dash(s.exam)}</td>`,
      `<td class="n">${dash(s.total)}</td><td class="n">${esc(s.grade)}</td><td>${esc(s.remark)}</td>`,
      third
        ? `<td class="n">${dash(s.first)}</td><td class="n">${dash(s.second)}</td><td class="n">${dash(s.third)}</td>` +
          `<td class="n">${dash(s.cumulative)}</td><td class="n">${esc(s.cumulative_grade)}</td>`
        : "",
      "</tr>",
    ].join("");
  const t = o.totals;
  return [
    '<section class="oyo-grid"><div class="scroll"><table>',
    `<thead><tr>${heads.map((h) => `<th scope="col">${h}</th>`).join("")}</tr></thead><tbody>`,
    ...o.subjects.map(row),
    '<tr class="total"><th scope="row">Total</th>',
    ...t.parts.map((p) => `<td class="n">${dash(p)}</td>`),
    `<td class="n">${dash(t.ca_60)}</td><td class="n">${dash(t.ca_30)}</td><td class="n">${dash(t.exam)}</td>`,
    `<td class="n">${dash(t.total)}</td><td></td><td></td>`,
    third ? `<td></td><td></td><td></td><td class="n">${dash(o.cumulative_average)}</td><td class="n">${esc(o.cumulative_grade)}</td>` : "",
    "</tr></tbody></table></div></section>",
  ].join("");
}

function below(o) {
  return [
    '<section class="oyo-below">',
    `<p>No. of subjects: ${esc(o.subject_count)}. Total: ${dash(o.totals.total)} out of ${esc(o.totals.out_of)}. Average: ${dash(o.average)}.` +
      (o.third_term
        ? ` Cumulative average: ${dash(o.cumulative_average)}${o.cumulative_grade ? ` (${esc(o.cumulative_grade)})` : ""}.`
        : "") +
      "</p>",
    ...o.cumulative_notes.map((n) => `<p>${esc(n)}</p>`),
    `<p>Key: ${o.column_key.map(esc).join("; ")}.</p>`,
    `<p>${esc(o.ca_note)}</p>`,
    `<p>Grading: ${o.grade_key.map(esc).join("; ")}.</p>`,
    "</section>",
  ].join("");
}

function traits(o) {
  if (!o.traits.length) return "";
  const points = [5, 4, 3, 2, 1];
  return [
    '<section class="oyo-pair">',
    ...o.traits.map((g) =>
      [
        `<div><h2>${esc(g.label)}</h2><div class="scroll"><table class="oyo-traits">`,
        `<thead><tr><th scope="col">Trait</th>${points.map((p) => `<th scope="col" class="n">${p}</th>`).join("")}</tr></thead><tbody>`,
        ...g.traits.map(
          (t) =>
            `<tr><th scope="row">${esc(t.name)}</th>${points
              .map((p) => `<td class="n">${t.score === p ? '<span aria-label="marked">X</span>' : ""}</td>`)
              .join("")}</tr>`,
        ),
        "</tbody></table></div></div>",
      ].join(""),
    ),
    "</section>",
    o.key.length ? `<p class="oyo-key">Rating: ${o.key.map((p) => `${esc(p.value)} ${esc(p.label)}`).join("; ")}.</p>` : "",
  ].join("");
}

function remarks(payload) {
  const by = Object.fromEntries((payload.comments || []).map((c) => [c.author, c.body]));
  const row = (label, body) =>
    `<div class="oyo-remark"><h2>${label}</h2><p>${body ? esc(body) : '<span class="blank">Not written.</span>'}</p></div>`;
  return [
    '<section class="oyo-remarks">',
    row("Class teacher&#39;s comment", by.class_teacher),
    row("Principal&#39;s comment", by.principal),
    "</section>",
  ].join("");
}
