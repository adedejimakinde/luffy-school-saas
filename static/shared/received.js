/** What staff and parents both see: the files shared with them, and why a page cannot be shown. */

import { emptyState, esc, keepTogether } from "../web/html.js";
import { REFUSAL } from "./api.js";

const KINDS = {
  pdf: "PDF", doc: "Word", docx: "Word", xls: "Excel", xlsx: "Excel", ppt: "PowerPoint", pptx: "PowerPoint",
  jpg: "Photo", png: "Picture",
};
export const kindOf = (type) => KINDS[type] || "File";

export function sizeOf(bytes) {
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  return `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

export const counted = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/** What the last action did, or why it could not. */
export const said = (note, problem) =>
  (note ? `<p class="msg" role="status">${esc(note)}</p>` : "") +
  (problem ? `<p class="problem" role="alert">${esc(problem)}</p>` : "");

function file(f) {
  return [
    `<li><a class="btn sf-file" href="${esc(f.url)}" data-open="${esc(f.url)}">`,
    `<span class="sf-name">${esc(f.name)}</span>`,
    `<span class="hint">${esc(kindOf(f.file_type))}, ${esc(sizeOf(f.bytes))}${f.opened ? ", opened" : ""}</span>`,
    "</a></li>",
  ].join("");
}

function share(s) {
  return [
    `<li class="card sf-share" data-share="${esc(s.id)}">`,
    `<h2>${esc(s.title)}${s.unread ? ' <span class="label label-brand">New</span>' : ""}</h2>`,
    `<p class="hint">From ${esc(s.sender)}, ${esc(s.sent_at)}. ${esc(keepTogether(s.sent_to))}${s.about ? ` (${esc(s.about)})` : ""}.</p>`,
    s.message ? `<p class="sf-message">${esc(s.message)}</p>` : "",
    `<ul class="sf-files">${s.files.map(file).join("")}</ul>`,
    "</li>",
  ].join("");
}

export const older = (what) => `<p><button type="button" data-action="older-${esc(what)}">Show older</button></p>`;

export function receivedList({ shares = [], more = false } = {}, { family = false } = {}) {
  if (!shares.length) {
    return emptyState({
      key: "received",
      icon: family ? "" : "i-sheet",
      title: "Nothing shared with you yet",
      text: family
        ? "When the school sends you a circular, a timetable or a form, it will be here."
        : "When somebody at school sends you a file, it will be here.",
    });
  }
  return `<ul class="sf-shares">${shares.map(share).join("")}</ul>${more ? older("received") : ""}`;
}

/** The same list with one file marked as opened, for when its link has been followed. */
export function markOpened(received, url) {
  return {
    ...received,
    shares: received.shares.map((s) =>
      s.files.some((f) => f.url === url)
        ? { ...s, unread: false, files: s.files.map((f) => (f.url === url ? { ...f, opened: true } : f)) }
        : s),
  };
}

/** A longer list, without a share that moved between pages being shown twice. */
export function joined(before, next) {
  const have = new Set(before.shares.map((s) => s.id));
  return { shares: [...before.shares, ...next.shares.filter((s) => !have.has(s.id))], more: next.more };
}

export function refused(refusal, { portal = "", family = false } = {}) {
  const says = (title, text) =>
    `<section class="state state-refused" role="alert" data-state="${esc(refusal)}"><h1>${title}</h1><p>${text}</p></section>`;
  if (refusal === REFUSAL.NOT_HERE) {
    return says("No shared files here", "Open this page from your school&#39;s own address, signed in as staff or as a parent.");
  }
  if (refusal === REFUSAL.EXPIRED || refusal === REFUSAL.SIGNED_OUT) {
    const link = portal ? `<a href="//${esc(portal)}/${family ? "sign-in" : "staff-sign-in"}/">Sign in</a>` : "Sign in";
    return says(refusal === REFUSAL.EXPIRED ? "Your session has ended" : "Please sign in", `${link} to see the files shared with you.`);
  }
  return says("Something went wrong", "This page could not be loaded. Please try again in a moment.");
}
