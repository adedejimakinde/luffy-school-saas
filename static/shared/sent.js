/** What a sender and the principal see: each share, who opened it and when, and who has not. */

import { emptyState, esc, keepTogether } from "../web/html.js";
import { counted, kindOf, older, said, sizeOf } from "./received.js";

function line(s, everybody) {
  const standing = s.withdrawn
    ? '<span class="label label-stop">Withdrawn</span>'
    : `<span class="hint">${esc(s.opened)} of ${esc(s.recipients)} opened</span>`;
  return [
    `<li><button type="button" class="sf-line" data-action="show" data-share="${esc(s.id)}">`,
    `<span class="sf-line-text"><span class="sf-name">${esc(s.title)}</span>`,
    `<span class="hint">${esc(keepTogether(s.sent_to))}, ${esc(s.sent_at)}${everybody && !s.mine ? `, by ${esc(s.sender)}` : ""}</span></span>`,
    standing,
    "</button></li>",
  ].join("");
}

export function sentList({ shares = [], more = false, section = "" } = {}, { everybody = false } = {}) {
  if (!shares.length && section) {
    return emptyState({
      key: "sent", icon: "i-sheet", title: `Nothing shared for ${section} yet`,
      text: "Files for the parents of your other classes are under their own section, at the top.",
      action: { data: "send", label: "Share a file" },
    });
  }
  if (!shares.length) {
    return emptyState({
      key: "sent", icon: "i-sheet", title: "Nothing shared yet",
      text: "Send a circular, a timetable or a form, and see here who has opened it.",
      action: { data: "send", label: "Share a file" },
    });
  }
  return `<ul class="sf-lines">${shares.map((s) => line(s, everybody)).join("")}</ul>${more ? older("sent") : ""}`;
}

/** Each file once, at the time it was first opened, and how often if more. */
export function openingsInWords(openings, manyFiles) {
  const byFile = new Map();
  openings.forEach((o) => byFile.set(o.file, [...(byFile.get(o.file) || []), o.at]));
  return [...byFile].map(([name, times]) =>
    `${manyFiles ? `${name}: ` : ""}${times[0]}${times.length > 1 ? `, and ${counted(times.length - 1, "more time", "more times")}` : ""}`);
}

const person = (p, manyFiles) => [
  `<li><span class="sf-name">${esc(p.name)}</span>`,
  p.about ? ` <span class="hint">${esc(p.about)}</span>` : "",
  openingsInWords(p.openings, manyFiles).map((o) => `<span class="hint sf-when">${esc(o)}</span>`).join(""),
  "</li>",
].join("");

function acts(s, { asking, busy }) {
  if (s.withdrawal) return "";
  if (asking) {
    return [
      '<div class="card" role="group" aria-label="Withdraw this share">',
      "<p>Withdraw it? Nobody will be able to open the files from now. This cannot be undone. Who opened it stays here.</p>",
      `<p class="actions"><button type="button" class="btn-primary" data-action="withdraw"${busy ? " disabled" : ""}>Withdraw</button>`,
      '<button type="button" class="btn-quiet" data-action="keep">Keep it</button></p></div>',
    ].join("");
  }
  return [
    '<p class="actions">',
    s.cannot_remind ? "" : `<button type="button" class="btn-primary" data-action="remind"${busy ? " disabled" : ""}>Remind the ${esc(s.not_opened_by.length)} who ${s.not_opened_by.length === 1 ? "has" : "have"} not opened it</button>`,
    '<button type="button" data-action="ask-withdraw">Withdraw</button></p>',
    s.cannot_remind ? `<p class="hint">${esc(s.cannot_remind)}</p>` : "",
  ].join("");
}

export function sharePage(s, { asking = false, busy = false, note = "", problem = "" } = {}) {
  const manyFiles = s.files.length > 1;
  const people = (title, list) =>
    list.length ? `<h2>${title} (${list.length})</h2><ul class="sf-people">${list.map((p) => person(p, manyFiles)).join("")}</ul>` : "";
  const percent = s.recipients ? Math.round((100 * s.opened) / s.recipients) : 0;
  const emails = [
    s.by_email ? `${counted(s.emails_sent, "email")} sent` : "",
    s.emails_waiting ? `${counted(s.emails_waiting, "email")} waiting to go` : "",
  ].filter(Boolean).join(", ");
  return [
    '<section data-state="share">',
    '<p><button type="button" class="btn-quiet sf-back" data-action="home">Back to shared files</button></p>',
    `<h1>${esc(s.title)}</h1>`,
    said(note, problem),
    s.withdrawal
      ? `<p class="msg"><span class="label label-stop">Withdrawn</span><span>By ${esc(s.withdrawal.by)}, ${esc(s.withdrawal.at)}. Nobody can open it. Its files are deleted 30 days after that.</span></p>`
      : "",
    `<p class="hint">${esc(keepTogether(s.sent_to))}. Sent by ${esc(s.sender)}, ${esc(s.sent_at)}.${emails ? ` ${esc(emails)}.` : ""}</p>`,
    s.message ? `<p class="sf-message">${esc(s.message)}</p>` : "",
    `<ul class="sf-plain">${s.files.map((f) => `<li><span class="sf-name">${esc(f.name)}</span> <span class="hint">${esc(kindOf(f.file_type))}, ${esc(sizeOf(f.bytes))}, opened by ${esc(f.opened)}</span></li>`).join("")}</ul>`,
    `<p><strong>${esc(s.opened)} of ${esc(s.recipients)} opened it</strong></p>`,
    `<div class="scorebar" aria-hidden="true"><span style="width: ${percent}%"></span></div>`,
    acts(s, { asking, busy }),
    people("Not opened yet", s.not_opened_by),
    people("Opened", s.opened_by),
    s.reminders.length
      ? `<h2>Reminders</h2><ul class="sf-plain">${s.reminders.map((r) => `<li>${esc(r.at)}, by ${esc(r.by)}: ${esc(counted(r.emails, "email"))}</li>`).join("")}</ul>`
      : "",
    "</section>",
  ].join("");
}
