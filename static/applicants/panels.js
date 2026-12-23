/** The forms on one applicant's page, each a pure function of what the API said. */

import { esc } from "../web/html.js";

const text = (id, label, value = "", { type = "text", hint = "", max = "", mode = "" } = {}) =>
  `<div class="field"><label for="${id}">${esc(label)}</label>` +
  `<input id="${id}" name="${id}" type="${type}" value="${esc(value)}"${max ? ` maxlength="${max}"` : ""}${mode ? ` inputmode="${mode}"` : ""}>` +
  `${hint ? `<p class="hint">${esc(hint)}</p>` : ""}</div>`;

const select = (id, label, choices, value = "") =>
  `<div class="field"><label for="${id}">${esc(label)}</label><select id="${id}" name="${id}">` +
  choices.map((c) => `<option value="${esc(c.value)}"${String(c.value) === String(value) ? " selected" : ""}>${esc(c.label)}</option>`).join("") +
  "</select></div>";

const note = () => text("note", "Note (optional)", "", { max: 500 });

/** One panel: its form, its problem, its button and Cancel. */
const panel = (act, title, body, button, problem) =>
  `<form class="card act" data-act="${act}" novalidate><h2>${esc(title)}</h2>` +
  `${problem ? `<p class="problem" role="alert">${esc(problem)}</p>` : ""}${body}` +
  `<div class="actions"><button type="submit">${esc(button)}</button><button type="button" class="again" data-action="cancel">Cancel</button></div></form>`;

/** What each act's button says on the applicant's page, given the status it is at. */
export function actsFor(applicant) {
  const has = new Set(applicant.moves);
  const at = applicant.status;
  const acts = [];
  if (at === "offered" && applicant.may_accept) acts.push({ act: "accept", label: `Accept as a ${applicant.child_word}`, main: true });
  if (has.has("offered")) acts.push({ act: "offer", label: at === "offered" ? "Change the offer" : "Make an offer", main: at === "scored" });
  if (has.has("invited")) acts.push({ act: "test", label: at === "invited" ? "Change the test date" : "Invite for a test", main: at === "new" });
  if (has.has("scored")) acts.push({ act: "score", label: at === "scored" ? "Correct the score" : "Enter the test score", main: at === "invited" });
  for (const [to, label] of [["declined", "Family declined"], ["withdrawn", "Withdrawn"], ["not_admitted", "Not admitted"], ["new", "Reopen"]]) {
    if (has.has(to)) acts.push({ act: `close-${to}`, label });
  }
  return acts;
}

const CLOSING = {
  declined: ["Mark as declined?", "The family said no to the offer."],
  withdrawn: ["Mark as withdrawn?", "The family no longer wants the place."],
  not_admitted: ["Mark as not admitted?", "Nothing is sent to the family. Tell them yourself."],
  new: ["Reopen this application?", "It goes back to New. Everything already recorded stays."],
};

export function form(act, applicant, { problem = "", accept = null, typed = {} } = {}) {
  const was = (name, value) => typed[name] ?? value ?? "";
  if (act === "test") {
    return panel(act, "Entrance test", [
      text("on", "Date", was("on", applicant.test_on), { type: "date" }),
      text("at", "Time", was("at", applicant.test_at), { type: "time" }),
      text("venue", "Venue", was("venue", applicant.test_venue), { max: 200 }),
      `<p class="hint">${applicant.email ? `The date, time and venue are emailed to ${esc(applicant.email)}.` : "They gave no email address, so tell them yourself."}</p>`,
      note(),
    ].join(""), "Save the test date", problem);
  }
  if (act === "score") {
    return panel(act, "Test score", [
      `<div class="pair">${text("score", "Score", was("score", applicant.score), { mode: "decimal" })}${text("out_of", "Out of", was("out_of", applicant.out_of || "100"), { mode: "decimal" })}</div>`,
      note(),
    ].join(""), "Save the score", problem);
  }
  if (act === "offer") {
    return panel(act, "Offer a place", [
      select("offered_level", "Class offered", applicant.levels, was("offered_level", applicant.level)),
      text("resumes_on", "Resumption date", was("resumes_on", applicant.resumes_on), { type: "date" }),
      '<p class="hint">You can print the offer letter next. It is not emailed.</p>',
      note(),
    ].join(""), applicant.status === "offered" ? "Save the offer" : "Make the offer", problem);
  }
  if (act === "fee") {
    return panel(act, "Form fee received", [
      text("amount", "Amount in naira", was("amount", applicant.fee_setting), { mode: "decimal" }),
      select("method", "How it was paid", applicant.fee_methods, was("method", "cash")),
      text("reference", "Receipt or transfer reference (optional)", was("reference"), { max: 80 }),
      '<p class="hint">This is a note on the application only. It is not a payment in your fee books: record it there as well if you keep form fees in them.</p>',
    ].join(""), "Save the note", problem);
  }
  if (act.startsWith("close-")) {
    const [title, says] = CLOSING[act.slice(6)];
    return panel(act, title, `<p>${esc(says)}</p>${note()}`, act === "close-new" ? "Reopen" : "Yes, mark it", problem);
  }
  if (act === "accept") return acceptForm(applicant, { problem, accept, was });
  return "";
}

/**
 * Accepting: the arm, the term and the number; and, when somebody on the roll may be
 * this child or their brother or sister, a choice that has to be made first.
 */
function acceptForm(applicant, { problem, accept, was }) {
  if (!accept) return '<div class="card act" role="status"><p>Checking your roll&hellip;</p></div>';
  const word = applicant.child_word;
  if (!accept.terms.length || !accept.groups.length) {
    const needed = accept.groups.length ? "a term" : `a class in ${accept.section}`;
    return panel("cancel", `Accept as a ${word}`, `<p>Add ${esc(needed)} on the Setup page first.</p>`, "Close", problem);
  }
  const who = was("who");
  const row = (d) =>
    `<li><label class="choice"><input type="radio" name="who" value="${esc(d.student_membership_id)}"${who === String(d.student_membership_id) ? " checked" : ""}>` +
    `<span><strong>${esc(d.name)}</strong> is the same child<span class="hint">${esc([d.class_name, d.admission_number, d.on_the_roll ? "" : "has left"].filter(Boolean).join(", "))}${d.class_name || d.admission_number || !d.on_the_roll ? ". " : ""}${esc(d.why)}</span></span></label></li>`;
  const duplicates = accept.duplicates.length
    ? `<fieldset class="duplicates"><legend>Is this child already on your roll?</legend><ul>${accept.duplicates.map(row).join("")}` +
      `<li><label class="choice"><input type="radio" name="who" value="new"${who === "new" ? " checked" : ""}><span><strong>No, a different child</strong><span class="hint">A new ${esc(word)} is added.</span></span></label></li></ul></fieldset>`
    : "";
  return panel("accept", `Accept ${accept.child}`, [
    `<p>This adds the child to your roll, links their parent and puts them in a class. Each ${esc(word)} counts towards your school&#39;s Classnode bill.</p>`,
    duplicates,
    select("class_group_id", "Class", accept.groups, was("class_group_id", accept.groups[0].value)),
    select("term_id", "Term", accept.terms, was("term_id", (accept.terms.find((t) => t.label.endsWith("(current)")) || accept.terms[0]).value)),
    text("admission_number", "Admission number (optional)", was("admission_number"), { max: 50, hint: "As on your roll. Leave it blank to add one later." }),
    note(),
  ].join(""), "Accept", problem);
}

/** What accepting did, above the applicant once it is done. */
export function done(result, word) {
  const said = result.already
    ? ""
    : result.created
      ? `<p>${esc(result.student)} is a ${esc(word)} now. Their username is <strong>${esc(result.username)}</strong>.</p><p>To let their parent sign in, send the parent a code from the Roll.</p>`
      : `<p>This application is now linked to ${esc(result.student)}, who was already a ${esc(word)}. Nobody new was added.</p>`;
  return `<div class="card done" role="status">${said}${result.notes.map((n) => `<p>${esc(n)}</p>`).join("")}<p><a href="/roll/">Open the roll</a></p></div>`;
}

export { select, text };
