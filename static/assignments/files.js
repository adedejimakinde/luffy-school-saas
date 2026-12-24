/**
 * Files on their way up: what a teacher adds to a post, and a pupil's photos of their work.
 *
 * They go up as they are chosen, one at a time, so a slow connection finishes the first
 * before it starts the second. One whose connection drops is kept, with a "Try again":
 * nothing chosen is lost while the page is open.
 */

import { dropUpload, fetchUpload, MAX_BYTES, REFUSAL, uploadFile } from "../shared/api.js";
import { kindOf, sizeOf } from "../shared/words.js";
import { esc } from "../web/html.js";
import { forgetToken } from "../web/http.js";

const POLL_MS = 1200;

/** Ask again with a new token where the old one was refused; what `web/http.js` does where the route names it. */
export async function freshly(act) {
  const answer = await act();
  if (answer.rejected !== "CSRF check Failed") return answer;
  forgetToken();
  return act();
}

export function makeTray({ base, max = 5, shrink, fetchImpl = fetch, wait, changed = () => {}, ended = () => {} }) {
  let files = [];
  let nextId = 1;
  let running = null;

  const set = (id, change) => {
    if (!files.some((f) => f.id === id)) return false;
    files = files.map((f) => (f.id === id ? { ...f, ...change } : f));
    changed();
    return true;
  };

  const send = async (id) => {
    const it = files.find((f) => f.id === id);
    set(id, { state: it.key ? "checking" : "sending", problem: "" });
    let answer = { ok: true, body: { key: it.key, state: "checking" } };
    if (!it.key) {
      const blob = it.blob || (await shrink(it.file));
      if (blob.size > MAX_BYTES) {
        return set(id, { state: "refused", problem: "That file is bigger than 20 MB. Save it smaller, or split it, and try again." });
      }
      set(id, { blob });
      answer = await freshly(() => uploadFile({ blob, base, fetchImpl }));
      // Removed while it was going up: taken back, not left counting against the school.
      if (answer.ok && !set(id, { ...answer.body, blob: null, file: null })) return dropUpload({ key: answer.body.key, base, fetchImpl });
    }
    while (answer.ok && answer.body.state === "checking") {
      await wait(POLL_MS);
      answer = await fetchUpload({ key: answer.body.key, base, fetchImpl });
      if (answer.ok && !set(id, answer.body)) return null;
    }
    if (answer.ok) return null;
    if (answer.rejected) return set(id, { state: "refused", problem: answer.rejected });
    const gone = answer.refusal === REFUSAL.NOT_HERE && files.some((f) => f.id === id && f.key);
    if (gone) return set(id, { state: "refused", problem: "This file is not here any more. Remove it and add it again." });
    set(id, { state: "lost" });
    return answer.refusal === REFUSAL.BROKEN ? null : ended(answer);
  };

  const each = async () => {
    for (let next; (next = files.find((f) => f.state === "waiting")); ) await send(next.id);
  };
  // Cleared a step later, never inside the call that sets it: with nothing to send, `each()` is over at once.
  const run = () => (running = running || each().finally(() => { running = null; }));

  return {
    get files() { return files; },
    get busy() { return files.some((f) => ["waiting", "sending", "checking"].includes(f.state)); },
    get lost() { return files.filter((f) => f.state === "lost").length; },
    /** Adds what there is room for. Returns how many were left out. */
    add(list) {
      const chosen = [...list];
      const taken = chosen.slice(0, Math.max(0, max - files.length));
      files = [...files, ...taken.map((file) => ({ id: nextId++, name: file.name || "Photo.jpg", state: "waiting", file }))];
      changed();
      run();
      return chosen.length - taken.length;
    },
    remove(id) {
      const gone = files.find((f) => f.id === id);
      files = files.filter((f) => f.id !== id);
      changed();
      if (gone && gone.key) dropUpload({ key: gone.key, base, fetchImpl });
    },
    retry() {
      files = files.map((f) => (f.state === "lost" ? { ...f, state: "waiting" } : f));
      changed();
      return run();
    },
    /** What is up already, to carry on with after a reload: a phone may close the page for its camera. */
    saved: () => files.filter((f) => f.key && f.state !== "refused").map(({ key, name, state, file_type, bytes }) => ({ key, name, state, file_type, bytes })),
    restore(list) {
      files = list.slice(0, max).map((f) => ({ ...f, id: nextId++, state: f.state === "ready" ? "ready" : "waiting" }));
      run();
    },
    /** Forget them. `drop` takes them back from the server too: nothing used them. */
    clear({ drop = false } = {}) {
      const had = files;
      files = [];
      if (drop) had.filter((f) => f.key).forEach((f) => dropUpload({ key: f.key, base, fetchImpl }));
    },
    payload: () => files.map((f) => ({ key: f.key, name: f.name })),
  };
}

const STATES = { waiting: "Waiting its turn", sending: "Sending it up", checking: "Being checked" };

function chosen(f) {
  const about = f.state === "refused"
    ? `<span class="note">${esc(f.problem)}</span>`
    : f.state === "lost"
      ? '<span class="note">Not sent yet. It is still here.</span>'
      : `<span class="hint">${f.state === "ready" ? `${esc(kindOf(f.file_type))}, ${esc(sizeOf(f.bytes))}. Ready` : `${STATES[f.state]}...`}</span>`;
  return [
    `<li class="sf-chosen"><span class="sf-chosen-text"><span class="sf-name">${esc(f.name)}</span>${about}</span>`,
    `<button type="button" class="btn-quiet" data-action="remove-file" data-file="${esc(f.id)}" aria-label="Remove ${esc(f.name)}">Remove</button></li>`,
  ].join("");
}

/** The two buttons and what has been chosen. `accept` and `hint` are the page's. */
export function trayPart(files, { max = 5, accept, hint, choose = "Choose files" }) {
  const lost = files.some((f) => f.state === "lost");
  const pick = (which, label, extra) =>
    `<label class="btn sf-pick">${label}<input type="file" data-pick="${which}" ${extra}></label>`;
  return [
    files.length ? `<ul class="sf-picked">${files.map(chosen).join("")}</ul>` : "",
    lost ? '<p class="problem" role="alert">The connection dropped. Nothing you chose is lost. <button type="button" data-action="retry-files">Try again</button></p>' : "",
    files.length < max
      ? `<div class="actions">${pick("photo", files.length ? "Take another photo" : "Take a photo", 'accept="image/jpeg" capture="environment"')}${pick("files", files.length ? "Add files" : choose, `accept="${accept}" multiple`)}</div><p class="hint">${esc(hint)}</p>`
      : `<p class="hint">That is ${max} files, the most there can be.</p>`,
  ].join("");
}

/** Files to open. One whose bytes have been removed (`homework/retention.py`) says so. */
export function fileList(files) {
  if (!files.length) return "";
  const row = (f) => f.url
    ? `<li><a class="btn sf-file" href="${esc(f.url)}" download="${esc(f.name)}"><span class="sf-name">${esc(f.name)}</span><span class="hint">${esc(kindOf(f.file_type))}, ${esc(sizeOf(f.bytes))}</span></a></li>`
    : `<li><span class="sf-name">${esc(f.name)}</span> <span class="hint">Removed 30 days after the work was returned.</span></li>`;
  return `<ul class="sf-files">${files.map(row).join("")}</ul>`;
}
