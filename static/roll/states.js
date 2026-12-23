/**
 * Every screen the roll can show, as a pure function of an API body.
 *
 * **The two authorities are two booleans, and the page honours both
 * separately.** `may_admit` is ADMIN alone and `may_place` is principal or
 * admin, so a principal sees the roll, may move a child, and is offered no
 * admission form. Collapsing them into "is the office" would show her a form
 * that 403s on submit.
 *
 * **A child's guardians open in a panel**, loaded when asked for rather than
 * with the roll, so the roll costs nothing per child. `may_link` is the
 * panel's own boolean: ADMIN alone links and removes, and a principal reads.
 */

import { dayFirst, emptyState, esc } from "../web/html.js";
import { classOptions } from "../web/classes.js";

/** The roll: every child, where they sit, and what may be done about it. */
export function roll({
  term = "",
  children = [],
  classes = [],
  may_admit = false,
  may_place = false,
  may_take_off = false,
  notes = {},
  panel = null,
  details = null,
} = {}) {
  const child = details ? children.find((c) => String(c.student_membership_id) === String(details.childId)) : null;
  return [
    '<section class="state state-roll" data-state="roll">',
    "<h1>The roll</h1>",
    `<p class="term">${esc(term) || "No term is open"}</p>`,
    // A whole class from a spreadsheet: the same authority as admitting one.
    // Left off an empty roll, whose empty state carries the one button.
    may_admit && children.length
      ? '<p class="import"><a class="btn" href="/roll/import/">Import from a spreadsheet</a></p>'
      : "",
    panel ? guardiansPanel(panel) : "",
    details ? detailsPanel({ ...details, child, may_admit, may_take_off }) : "",
    notes.left ? `<p class="note" role="status">${esc(notes.left.detail)}</p>` : "",
    children.length
      ? `<ul class="children stack-list">${children
          .map((c) => childRow(c, { classes, may_place }))
          .join("")}</ul>`
      : emptyRoll({ classes, may_admit, may_place }),
    may_admit ? admitForm(classes, notes.admit) : notTheAdmissionsOffice(),
    notes.place ? `<p class="note" role="alert">${esc(notes.place.detail)}</p>` : "",
    "</section>",
  ].join("");
}

/**
 * Nobody on the roll yet. Before the school has a class that is the thing to
 * do first, since every student is placed in a class as they join: an
 * administrator is sent to that setup step, a principal to the setup page.
 */
export function emptyRoll({ classes = [], may_admit = false, may_place = false } = {}) {
  if (!classes.length) {
    return emptyState({
      key: "students-need-classes",
      icon: "i-sheet",
      title: "Add your classes first",
      text: "Each student is placed in a class as they join, so the roll needs your classes before anybody can be added.",
      action: may_admit
        ? { href: "/start/classes/", label: "Go to Add your classes" }
        : may_place
          ? { href: "/setup/#classes", label: "Add your classes" }
          : null,
      who: "The school administrator adds the classes.",
    });
  }
  return emptyState({
    key: "students",
    icon: "i-people",
    title: "No students yet",
    text: "Import your roll from an Excel or CSV file. Each student goes straight into their class.",
    action: may_admit ? { href: "/roll/import/", label: "Import students" } : null,
    who: "The school administrator adds students.",
  });
}

/**
 * One child.
 *
 * A child with no class shows **"Not in a class yet"** rather than an empty
 * cell: admitted in August and placed in September is ordinary, and a blank
 * would read as a page that failed to draw.
 */
function childRow(c, { classes, may_place }) {
  const unplaced = c.class_group_id === null || c.class_group_id === undefined;
  return [
    `<li class="child${unplaced ? " unplaced" : ""}">`,
    `<span class="name">${esc(c.student)}</span>`,
    `<span class="handle">${esc(c.username)}</span>`,
    c.reference ? `<span class="reference" data-label="Admission no.">${esc(c.reference)}</span>` : "",
    '<span class="class-line" data-label="Class">',
    may_place && classes.length
      ? classChooser(c, classes)
      : `<span class="standing">${
          unplaced ? "Not in a class yet" : esc(c.class_group)
        }</span>`,
    "</span>",
    c.learner_id ? `<span class="learner-id" data-label="Learner ID">${esc(c.learner_id)}</span>` : "",
    '<span class="row-actions">',
    `<button type="button" data-action="details" data-child="${esc(c.student_membership_id)}">`,
    "Details</button>",
    `<button type="button" data-action="guardians" data-child="${esc(c.student_membership_id)}">`,
    "Guardians</button>",
    "</span>",
    "</li>",
  ].join("");
}

/**
 * Which class this child is in.
 *
 * One control for placing and moving, because which of the two it is depends
 * on the child rather than on the person choosing — the server asks
 * `placement_of()` and picks. A screen with separate "place" and "move"
 * buttons would be making the office declare something it should not have to
 * know.
 */
function classChooser(c, classes) {
  const current = c.class_group_id === null || c.class_group_id === undefined
    ? ""
    : String(c.class_group_id);
  return [
    `<select data-child="${esc(c.student_membership_id)}" `,
    `aria-label="Class for ${esc(c.student)}">`,
    `<option value=""${current === "" ? " selected" : ""}>Not in a class yet</option>`,
    classOptions(classes, current),
    "</select>",
  ].join("");
}

/**
 * Admitting a child.
 *
 * The handle is typed, never generated: `User.username` is school-issued —
 * "STM/2026/0042" is the model's own example — and a scheme this page invented
 * is one the school would have to live with on every register and every card.
 */
function admitForm(classes, note) {
  return [
    `<form class="admit${note ? ` ${esc(note.kind)}` : ""}" data-form="admit">`,
    "<h2>Admit a child</h2>",
    '<label for="full_name">Name</label>',
    '<input id="full_name" name="full_name" required>',
    '<label for="username">Handle your school gives them</label>',
    '<input id="username" name="username" placeholder="STM/2026/0042" required>',
    '<label for="reference">Admission number (optional)</label>',
    '<input id="reference" name="reference">',
    '<label for="class_group_id">Class (optional)</label>',
    '<select id="class_group_id" name="class_group_id">',
    '<option value="">Not yet</option>',
    classOptions(classes),
    "</select>",
    '<button type="submit">Admit</button>',
    note ? `<p class="note" role="alert">${esc(note.detail)}</p>` : "",
    "</form>",
  ].join("");
}

/**
 * A principal reading the roll.
 *
 * She may move a child between classes and may not admit one — ADMIN alone
 * hands out memberships. Said out loud rather than shown as a missing form,
 * because an absent form reads as a page that did not finish loading.
 */
function notTheAdmissionsOffice() {
  return (
    '<p class="quiet">Children are admitted by an administrator of the ' +
    "school. You can still move them between classes.</p>"
  );
}

/**
 * One child's guardians.
 *
 * **What a guardian is here comes from the server and is not decided here.**
 * `status` is read from the guardian's membership at this school, and a link
 * starts `pending verification` whoever the guardian is — a parent verified at
 * another school included (#135). This renderer says what the server said; a
 * page that assumed "not live" would pass every test that only looked at new
 * guardians, and would go on saying it after a guardian had answered.
 *
 * `name` and `contact` are what this school typed, and nothing else until the
 * guardian is live here — see `GuardianOut` for why.
 */
export function guardiansPanel({ body = {}, note = null, confirming = null } = {}) {
  const { student = "", guardians = [], may_link = false, relationships = [] } = body;
  return [
    '<section class="guardians" data-panel="guardians">',
    `<h2>Guardians of ${esc(student)}</h2>`,
    guardians.length
      ? `<ul class="guardian-list">${guardians
          .map((g) => guardianRow(g, { may_link, confirming, student }))
          .join("")}</ul>`
      : '<p class="blank">No guardian is linked to this child yet.</p>',
    may_link
      ? linkForm(relationships, note)
      : '<p class="quiet">Guardians are linked by an administrator of the school.</p>',
    !may_link && note ? `<p class="note" role="alert">${esc(note.detail)}</p>` : "",
    '<button type="button" data-action="close-guardians">Close</button>',
    "</section>",
  ].join("");
}

function guardianRow(g, { may_link, confirming, student }) {
  const channels = g.channels || [];
  return [
    `<li class="guardian" data-status="${esc(g.status)}">`,
    `<span class="name">${esc(g.name) || "-"}</span>`,
    channels.length ? "" : `<span class="contact">${esc(g.contact) || "-"}</span>`,
    `<span class="relationship">${esc(g.relationship)}</span>`,
    channels.length
      ? `<ul class="channels">${channels.map((c) => channelLine(g, c, may_link)).join("")}</ul>`
      : "",
    `<p class="standing">${standing(g, student)}</p>`,
    may_link && g.status === "live" && channels.length < 2 ? contactForm(g) : "",
    may_link ? removeControl(g, confirming, student) : "",
    "</li>",
  ].join("");
}

/**
 * One channel: what it is, its state as this school may see it, what happened
 * to the last code this school sent it, and the button that sends one.
 *
 * **The button's words follow the state, and the server picks the code.** A
 * dormant phone is "reopened": D9 puts a person in front of a number that may
 * have changed hands, and the office pressing this is that person, having
 * checked with the family. Everything else is "send a code".
 */
function channelLine(g, c, may_link) {
  const kind = c.channel_type === "email" ? "Email" : "Phone";
  const last = c.last_message
    ? ` <span class="last-message">Last code from this school: ${esc(c.last_message)}.</span>`
    : "";
  const label = c.state === "dormant" ? "Send a code to reopen it" : "Send a code";
  const button =
    may_link && c.may_send
      ? ` <button type="button" data-action="send-code" data-link="${esc(g.link_id)}" ` +
        `data-channel="${esc(c.channel_type)}">${label}</button>`
      : "";
  return [
    `<li class="channel" data-state="${esc(c.state)}">`,
    `<span class="channel-type">${kind}</span> `,
    `<span class="contact">${esc(c.value)}</span> `,
    `<span class="channel-state">${esc(c.state)}</span>`,
    last,
    button,
    "</li>",
  ].join("");
}

/** A live guardian's other channel: an email beside a phone, or the reverse (#111). */
function contactForm(g) {
  return [
    '<form class="add-contact" data-form="contact">',
    `<input type="hidden" name="link_id" value="${esc(g.link_id)}">`,
    `<label for="new_contact_${esc(g.link_id)}">Add their other phone number or email</label>`,
    `<input id="new_contact_${esc(g.link_id)}" name="new_contact" required>`,
    '<button type="submit">Add</button>',
    "</form>",
  ].join("");
}

/**
 * The link, in a sentence. **"Not live yet" is said out loud**, because an
 * administrator who links a parent and walks away believing they are done has
 * done half a job. It says what finishes the job: send the code, and the
 * guardian answers it on the sign-in page.
 */
function standing(g, student) {
  if (g.status === "live") {
    return g.channel === "dormant"
      ? "Live, but their phone has been quiet for 180 days, so they cannot sign " +
          "in with it until the school sends a code to reopen it."
      : `Live: they can see ${esc(student)}.`;
  }
  if (g.status === "suspended") {
    return `Suspended by the school: they cannot see ${esc(student)}.`;
  }
  return (
    `Pending verification: not live yet. They cannot see ${esc(student)} ` +
    "until they confirm with this school: send them a code, and they type it " +
    "on the sign-in page."
  );
}

/**
 * Removing a guardian takes **two clicks**. D11 calls it an authority
 * decision, and a slipped hand on a list of parents is not one.
 */
function removeControl(g, confirming, student) {
  if (String(confirming) === String(g.link_id)) {
    return [
      '<p class="confirm" role="alert">',
      `Remove ${esc(g.name) || "this guardian"} from ${esc(student)}? `,
      `<button type="button" data-action="remove-guardian" data-link="${esc(g.link_id)}">`,
      "Yes, remove</button> ",
      '<button type="button" data-action="cancel-remove">Cancel</button>',
      "</p>",
    ].join("");
  }
  return (
    `<button type="button" data-action="ask-remove" data-link="${esc(g.link_id)}">` +
    "Remove</button>"
  );
}

/**
 * Linking a guardian. **A refused link keeps what was typed** — a mistyped
 * number is one field to fix, not a name and a number to type again.
 */
function linkForm(relationships, note) {
  const typed = (note && note.typed) || {};
  const chosen = typed.relationship || "guardian";
  return [
    `<form class="link-guardian${note ? ` ${esc(note.kind)}` : ""}" data-form="guardian">`,
    "<h3>Link a guardian</h3>",
    '<label for="guardian_name">Name</label>',
    `<input id="guardian_name" name="guardian_name" value="${esc(typed.full_name)}" required>`,
    '<label for="guardian_contact">Phone number or email</label>',
    '<input id="guardian_contact" name="guardian_contact" placeholder="0803 123 4567" ',
    `value="${esc(typed.contact)}" required>`,
    '<label for="relationship">Relationship</label>',
    '<select id="relationship" name="relationship">',
    relationships
      .map(
        (r) =>
          `<option value="${esc(r)}"${r === chosen ? " selected" : ""}>${esc(
            r.charAt(0).toUpperCase() + r.slice(1),
          )}</option>`,
      )
      .join(""),
    "</select>",
    '<button type="submit">Link guardian</button>',
    note ? `<p class="note" role="alert">${esc(note.detail)}</p>` : "",
    "</form>",
  ].join("");
}

/**
 * One child's details: learner's ID, sex, date of birth and passport photo.
 *
 * The office keeps them; `may_edit` is the server's answer to whether this
 * reader may change them, and a reader who may not sees them as text. A
 * refused save keeps what was typed, as the guardian form does.
 */
export function detailsPanel({
  body = {},
  note = null,
  child = null,
  may_admit = false,
  may_take_off = false,
  national = null,
  prior = null,
} = {}) {
  const {
    student = "",
    student_membership_id: id = "",
    learner_id = "",
    sex = "",
    date_of_birth = null,
    state_of_origin = "",
    lga_of_origin = "",
    name_as_on_birth_certificate: certificate = "",
    photo_flags = [],
    has_photo = false,
    photo_version = null,
    photo_processing = false,
    photo_problem = "",
    may_edit = false,
  } = body;
  const typed = (note && note.typed) || {};
  const shown = (key, value) => (typed[key] !== undefined ? typed[key] : value) || "";
  const photo = has_photo
    ? `<img class="photo" src="/api/enrolment/roll/${esc(id)}/photo/?v=${esc(photo_version || "")}" ` +
      `alt="Photo of ${esc(student)}" width="140" height="180">`
    : '<p class="blank">No photo yet.</p>';
  const sexLabel = { female: "Female", male: "Male" };
  const flags = photo_processing
    ? ""
    : photo_flags.map((f) => `<p class="note" role="status">${esc(f)}</p>`).join("");
  return [
    '<section class="details" data-panel="details">',
    `<h2>Details of ${esc(student)}</h2>`,
    `<div class="photo-box">${photo}</div>`,
    flags,
    may_edit
      ? [
          `<form class="child-details${note && note.form === "details" ? ` ${esc(note.kind)}` : ""}" data-form="details">`,
          '<label for="name_as_on_birth_certificate">Name as on birth certificate (optional)</label>',
          `<input id="name_as_on_birth_certificate" name="name_as_on_birth_certificate" value="${esc(shown("name_as_on_birth_certificate", certificate))}" maxlength="200" autocomplete="off">`,
          `<span class="hint">Type it exactly as written. Usual name: ${esc(student)}.</span>`,
          '<label for="learner_id">Learner ID (optional)</label>',
          `<input id="learner_id" name="learner_id" value="${esc(shown("learner_id", learner_id))}" maxlength="32" autocomplete="off">`,
          '<label for="sex">Sex</label>',
          '<select id="sex" name="sex">',
          ["", "female", "male"]
            .map(
              (v) =>
                `<option value="${v}"${shown("sex", sex) === v ? " selected" : ""}>${
                  v ? sexLabel[v] : "Not given"
                }</option>`,
            )
            .join(""),
          "</select>",
          '<label for="date_of_birth">Date of birth</label>',
          `<input id="date_of_birth" name="date_of_birth" type="date" data-dates="birth" value="${esc(shown("date_of_birth", date_of_birth))}">`,
          '<label for="state_of_origin">State of origin (optional)</label>',
          `<input id="state_of_origin" name="state_of_origin" value="${esc(shown("state_of_origin", state_of_origin))}" maxlength="40" autocomplete="off">`,
          '<label for="lga_of_origin">LGA of origin (optional)</label>',
          `<input id="lga_of_origin" name="lga_of_origin" value="${esc(shown("lga_of_origin", lga_of_origin))}" maxlength="60" autocomplete="off">`,
          '<button type="submit">Save details</button>',
          note && note.form === "details" ? `<p class="note" role="alert">${esc(note.detail)}</p>` : "",
          "</form>",
          `<form class="child-photo${note && note.form === "photo" ? ` ${esc(note.kind)}` : ""}" data-form="photo" enctype="multipart/form-data">`,
          '<label for="photo">Passport photo</label>',
          '<span class="hint">Plain light background, face centred, no cap.</span>',
          '<input id="photo" name="photo" type="file" accept="image/png,image/jpeg,image/webp,image/heic,image/heif" required>',
          '<span class="hint">JPG, PNG, WebP or iPhone HEIC, up to 15 MB. It is cropped to a passport frame, ' +
            "and its location and camera details are removed.</span>",
          '<span class="actions">',
          '<button type="submit">Upload photo</button>',
          has_photo ? '<button type="button" data-action="remove-photo">Remove photo</button>' : "",
          "</span>",
          note && note.form === "photo" ? `<p class="note" role="alert">${esc(note.detail)}</p>` : "",
          !(note && note.form === "photo") && photo_processing
            ? '<p class="note" role="status">The new photo is being prepared. This takes a few seconds.</p>'
            : "",
          !(note && note.form === "photo") && !photo_processing && photo_problem
            ? `<p class="note rejected" role="alert">${esc(photo_problem)}</p>`
            : "",
          "</form>",
        ].join("")
      : [
          '<dl class="facts">',
          `<dt>Name as on birth certificate</dt><dd>${esc(certificate) || "-"}</dd>`,
          `<dt>Learner ID</dt><dd>${esc(learner_id) || "-"}</dd>`,
          `<dt>Sex</dt><dd>${esc(sexLabel[sex] || "") || "-"}</dd>`,
          `<dt>Date of birth</dt><dd>${esc(dayFirst(date_of_birth)) || "-"}</dd>`,
          `<dt>State of origin</dt><dd>${esc(state_of_origin) || "-"}</dd>`,
          `<dt>LGA of origin</dt><dd>${esc(lga_of_origin) || "-"}</dd>`,
          "</dl>",
          note ? `<p class="note" role="alert">${esc(note.detail)}</p>` : "",
        ].join(""),
    national ? nationalSection(national, note) : "",
    prior ? priorSection(prior, note) : "",
    may_admit ? admissionNumberForm(child, note) : "",
    may_take_off ? leaveForm(note) : "",
    '<button type="button" data-action="close-details">Close</button>',
    "</section>",
  ].join("");
}

function sectionNote(note, form) {
  if (!note || note.form !== form) return "";
  return `<p class="note" role="${note.kind === "saved" ? "status" : "alert"}">${esc(note.detail)}</p>`;
}

/**
 * The child's NLIN and NIN (`docs/national-ca.md`). Only drawn for a reader the
 * server answered: the principal, an administrator or the EMIS officer. The NIN
 * is never part of a link or a note; a refused save puts what was typed back in
 * the field it came from.
 */
export function nationalSection({ nlin = "", nin, may_edit = false } = {}, note = null) {
  const mine = note && note.form === "national" && note.kind !== "saved";
  const typed = (mine && note.typed) || {};
  const shown = (key, value) => (typed[key] !== undefined ? typed[key] : value) || "";
  const showsNin = nin !== undefined;
  if (!may_edit) {
    return [
      '<section class="national" aria-labelledby="national-h">',
      '<h3 id="national-h">National numbers</h3>',
      '<dl class="facts">',
      `<dt>NLIN</dt><dd>${esc(nlin) || "-"}</dd>`,
      showsNin ? `<dt>NIN</dt><dd>${esc(nin) || "-"}</dd>` : "",
      "</dl>",
      "</section>",
    ].join("");
  }
  return [
    `<form class="national${mine ? ` ${esc(note.kind)}` : ""}" data-form="national" aria-labelledby="national-h">`,
    '<h3 id="national-h">National numbers</h3>',
    '<label for="nlin">NLIN (National Learner Identification Number, optional)</label>',
    `<input id="nlin" name="nlin" value="${esc(shown("nlin", nlin))}" maxlength="64" autocomplete="off">`,
    '<span class="hint">Kept apart from the state learner ID above.</span>',
    showsNin
      ? [
          '<label for="nin">NIN (11 digits, optional)</label>',
          `<input id="nin" name="nin" value="${esc(shown("nin", nin))}" inputmode="numeric" maxlength="13" autocomplete="off">`,
          '<span class="hint">Seen only by the principal, an administrator and the EMIS officer.</span>',
        ].join("")
      : "",
    '<button type="submit">Save national numbers</button>',
    sectionNote(note, "national"),
    "</form>",
  ].join("");
}

const TERMS = [
  ["first", "First term"],
  ["second", "Second term"],
  ["third", "Third term"],
];

const CLASS_YEARS = ["JSS 1", "JSS 2", "JSS 3", "SS 1", "SS 2", "SS 3"];

/**
 * CA from the school the child came from: history, shown and added to, never
 * changed or removed. A later row for the same subject and term is the one the
 * national CA file carries; the earlier stays here, marked.
 */
export function priorSection({ rows = [], may_add = false, subjects = [] } = {}, note = null) {
  const mine = note && note.form === "prior-ca" && note.kind !== "saved";
  const typed = (mine && note.typed) || {};
  const list = rows.length
    ? `<ul class="prior-rows stack-list">${rows
        .map(
          (r) =>
            `<li${r.replaced ? ' class="replaced"' : ""}><strong>${esc(r.subject)}</strong>, ${r.class_year ? `${esc(r.class_year)}, ` : ""}${esc(r.term)} ${esc(r.session)}: ` +
            `${esc(r.ca_total)} of ${esc(r.ca_maximum)}. ${esc(r.previous_school_name)}` +
            `${r.previous_school_nsin ? ` (NSIN ${esc(r.previous_school_nsin)})` : ""}` +
            `${r.teacher_name ? `, taught by ${esc(r.teacher_name)}` : ""}. ` +
            `<span class="hint">Recorded on ${esc(dayFirst(r.recorded_on))} by ${esc(r.recorded_by)}` +
            `${r.replaced ? "; a later entry replaces it in the file" : ""}.</span></li>`,
        )
        .join("")}</ul>`
    : '<p class="blank">No CA from a previous school.</p>';
  const form = may_add
    ? [
        `<form class="prior-ca${mine ? ` ${esc(note.kind)}` : ""}" data-form="prior-ca">`,
        "<h4>Add CA from the previous school</h4>",
        '<p class="hint">Once added it cannot be changed or removed. Check it against the transfer papers first.</p>',
        '<label for="prior-session">Session</label>',
        `<input id="prior-session" name="session" placeholder="2026/2027" value="${esc(typed.session || "")}" maxlength="9" required>`,
        '<label for="prior-term">Term</label>',
        `<select id="prior-term" name="term_name">${TERMS.map(
          ([v, l]) => `<option value="${v}"${typed.term_name === v ? " selected" : ""}>${l}</option>`,
        ).join("")}</select>`,
        '<label for="prior-year">Class that year</label>',
        `<select id="prior-year" name="class_year" required><option value="">Choose</option>${CLASS_YEARS.map((l) => {
          const v = l.replace(" ", "").toLowerCase();
          return `<option value="${v}"${typed.class_year === v ? " selected" : ""}>${l}</option>`;
        }).join("")}</select>`,
        '<label for="prior-subject">Subject</label>',
        `<select id="prior-subject" name="subject_id" required>${subjects
          .map(
            (s) =>
              `<option value="${esc(s.subject_id)}"${String(typed.subject_id) === String(s.subject_id) ? " selected" : ""}>${esc(s.name)}</option>`,
          )
          .join("")}</select>`,
        '<label for="prior-total">CA total</label>',
        `<input id="prior-total" name="ca_total" inputmode="numeric" value="${esc(typed.ca_total ?? "")}" required>`,
        '<label for="prior-max">CA maximum</label>',
        `<input id="prior-max" name="ca_maximum" inputmode="numeric" value="${esc(typed.ca_maximum ?? "")}" required>`,
        '<label for="prior-school">Previous school</label>',
        `<input id="prior-school" name="previous_school_name" value="${esc(typed.previous_school_name || "")}" maxlength="200" required>`,
        '<label for="prior-nsin">Previous school&#39;s NSIN (optional)</label>',
        `<input id="prior-nsin" name="previous_school_nsin" value="${esc(typed.previous_school_nsin || "")}" maxlength="64">`,
        '<label for="prior-teacher">Subject teacher there (optional)</label>',
        `<input id="prior-teacher" name="teacher_name" value="${esc(typed.teacher_name || "")}" maxlength="200">`,
        '<button type="submit">Add</button>',
        sectionNote(note, "prior-ca"),
        "</form>",
      ].join("")
    : sectionNote(note, "prior-ca");
  return [
    '<section class="prior" aria-labelledby="prior-h">',
    '<h3 id="prior-h">CA from a previous school</h3>',
    list,
    form,
    "</section>",
  ].join("");
}

/** The administrator changes a child's admission number. One number, one child (G-14). */
function admissionNumberForm(child, note) {
  const mine = note && note.form === "admission-number";
  const typed = mine && note.typed ? note.typed.reference : undefined;
  const value = typed !== undefined ? typed : (child && child.reference) || "";
  return [
    `<form class="admission-number${mine ? ` ${esc(note.kind)}` : ""}" data-form="admission-number">`,
    '<label for="reference">Admission number</label>',
    `<input id="reference" name="reference" value="${esc(value)}" maxlength="64" autocomplete="off">`,
    '<span class="hint">Each child has their own. Leave it empty to take the number away.</span>',
    '<button type="submit">Save admission number</button>',
    mine ? `<p class="note" role="alert">${esc(note.detail)}</p>` : "",
    "</form>",
  ].join("");
}

/**
 * The principal takes a child off the roll mid-session (G-16): a reason, the day
 * they left, and what it does said before it is pressed.
 */
function leaveForm(note) {
  const mine = note && note.form === "leave";
  const typed = (mine && note.typed) || {};
  return [
    `<form class="leave${mine ? ` ${esc(note.kind)}` : ""}" data-form="leave">`,
    "<h3>Has left the school</h3>",
    '<p class="hint">They come off the roll and out of every class of a term they have not finished. ' +
      "Their marks, attendance and fees are kept, and their family can still read the report cards " +
      "that went home. Recorded with your name and the reason.</p>",
    '<label for="leave-reason">Why are they leaving?</label>',
    `<textarea id="leave-reason" name="reason" required maxlength="1000">${esc(typed.reason || "")}</textarea>`,
    '<label for="left_on">The day they left</label>',
    `<input id="left_on" name="left_on" type="date" value="${esc(typed.left_on || "")}">`,
    '<button type="submit">Take off the roll</button>',
    mine ? `<p class="note" role="alert">${esc(note.detail)}</p>` : "",
    "</form>",
  ].join("");
}

/** Signed in, and with no part in the roll. */
export function notTheOffice({ detail = "" } = {}) {
  return [
    '<section class="state state-not-the-office" data-state="not-the-office">',
    "<h1>You cannot open the roll</h1>",
    `<p>${esc(detail) ||
      "Children are put in classes by a principal or an administrator of the " +
        "school."}</p>`,
    "<p>If that should be you, whoever runs this system for your school can ",
    "arrange it.</p>",
    "</section>",
  ].join("");
}

/** This host is not a school's. */
export function wrongHost() {
  return [
    '<section class="state state-wrong-host" data-state="wrong-host">',
    "<h1>The roll lives on your school's own web address</h1>",
    "<p>This page is open on the sign-in site. Open it again from your ",
    "school's own address, the link on the page you signed in on.</p>",
    "</section>",
  ].join("");
}

/** Signed out, or never signed in. The way back is on another host. */
export function signedOut({ portal = "", expired = false } = {}) {
  return [
    '<section class="state state-signed-out" data-state="signed-out">',
    `<h1>${expired ? "Your session has ended" : "Please sign in"}</h1>`,
    expired
      ? "<p>You were signed out after a period of inactivity. Anything you had " +
        "already saved was saved.</p>"
      : "<p>Sign in with your password to open the roll.</p>",
    wayBack(portal),
    "</section>",
  ].join("");
}

function wayBack(portal) {
  if (!portal) return "<p>Go back to the sign-in page you came from.</p>";
  return `<p><a href="//${esc(portal)}/staff-sign-in/">Sign in again</a></p>`;
}

/** Anything the page cannot explain. */
export function broken() {
  return [
    '<section class="state state-broken" data-state="broken">',
    "<h1>This page is not working</h1>",
    "<p>Something went wrong on our side. Please try again in a few minutes, ",
    "and tell whoever runs this system for your school.</p>",
    "</section>",
  ].join("");
}
