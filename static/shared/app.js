/**
 * `/shared/`: files shared with this member of staff, what they sent, and the form.
 *
 * One state, drawn whole, except while somebody is filling in the form: then only the
 * part that changed is drawn, so a file finishing its upload does not take the keyboard
 * away from the title being typed.
 */

import { esc } from "../web/html.js";
import * as api from "./api.js";
import { smaller } from "./photo.js";
import { joined, markOpened, receivedList, refused, said } from "./received.js";
import { blankForm, endPart, filesPart, payloadOf, sendPage, titleFrom, whatIsMissing, whoPart } from "./send.js";
import { sentList, sharePage } from "./sent.js";

const POLL_MS = 1200;

function home(state) {
  const { overview, tab, received, sent, note, problem } = state;
  const sees = overview.sees_everything;
  const button = (key, label) =>
    `<button type="button" data-action="tab" data-tab="${key}" aria-pressed="${tab === key}">${label}</button>`;
  const unread = received.shares.filter((s) => s.unread).length;
  return [
    '<section data-state="home">',
    '<div class="page-head"><h1>Shared files</h1>',
    overview.can_send ? '<button type="button" class="btn-primary" data-action="send">Share a file</button>' : "",
    "</div>",
    said(note, problem),
    overview.can_send
      ? `<div class="sf-tabs" role="group" aria-label="Which files">${button("received", `Shared with me${unread ? ` (${unread} new)` : ""}`)}${button("sent", sees ? "Sent by the school" : "Sent")}</div>`
      : "",
    tab === "sent" ? sentList(sent, { everybody: sees }) : receivedList(received),
    overview.storage ? `<p class="hint sf-storage">${esc(overview.storage.sentence)}</p>` : "",
    "</section>",
  ].join("");
}

export function htmlFor(state, { portal = "" } = {}) {
  if (state.step === "home") return home(state);
  if (state.step === "send") return sendPage(state.form, state.overview);
  if (state.step === "share") return sharePage(state.share, state);
  return refused(state.step, { portal });
}

export async function mount(root, { fetchImpl = fetch, shrink = smaller, wait = (ms) => new Promise((r) => setTimeout(r, ms)) } = {}) {
  const portal = root.dataset.portal || "";
  let state = { step: api.REFUSAL.BROKEN };
  let nextId = 1;
  const draw = () => {
    root.innerHTML = htmlFor(state, { portal });
  };
  const go = (next) => {
    state = { ...state, note: "", problem: "", asking: false, busy: false, ...next };
    draw();
    if (globalThis.scrollTo) globalThis.scrollTo(0, 0);
  };
  const refuse = (answer) => go({ step: answer.refusal });
  /** A sentence where the person is, or the whole page if they may not be here at all. */
  const failed = (answer) => {
    if (answer.refusal) return refuse(answer);
    state = { ...state, busy: false, problem: answer.rejected };
    return draw();
  };

  const load = async (next = {}) => {
    const [overview, received, sent] = await Promise.all([
      api.fetchOverview({ fetchImpl }), api.fetchReceived({ fetchImpl }), api.fetchSent({ fetchImpl }),
    ]);
    const bad = [overview, received, sent].find((answer) => !answer.ok);
    if (bad) return refuse({ refusal: bad.refusal || api.REFUSAL.BROKEN });
    return go({ step: "home", overview: overview.body, received: received.body, sent: sent.body, tab: state.tab || "received", ...next });
  };

  // -- the form ---------------------------------------------------------------------

  const part = (name, html) => {
    const place = root.querySelector(`[data-part="${name}"]`);
    if (place) place.innerHTML = html;
  };
  const drawForm = (...parts) => {
    if (state.step !== "send") return;
    if (parts.includes("files")) part("files", filesPart(state.form, state.overview.max_files));
    if (parts.includes("who")) part("who", whoPart(state.form, state.overview));
    part("end", endPart(state.form));
  };
  const setForm = (change, ...parts) => {
    state = { ...state, form: { ...state.form, ...change } };
    drawForm(...parts);
  };
  const setFile = (form, id, change) => {
    // The form a file was chosen in may be gone by the time it is up.
    if (!state.form || state.form.token !== form) return false;
    const files = state.form.files.map((f) => (f.id === id ? { ...f, ...change } : f));
    if (!files.some((f) => f.id === id)) return false;
    setForm({ files }, "files");
    return true;
  };

  const add = async (file, form) => {
    const id = nextId++;
    setForm({ files: [...state.form.files, { id, name: file.name || "Photo.jpg", state: "sending" }], problem: "" }, "files");
    const refusedFile = (problem) => setFile(form, id, { state: "refused", problem });
    const blob = await shrink(file);
    if (blob.size > api.MAX_BYTES) return refusedFile("That file is bigger than 20 MB. Save it smaller, or split it, and try again.");
    let answer = await api.uploadFile({ blob, fetchImpl });
    if (answer.ok && !setFile(form, id, answer.body)) return api.dropUpload({ key: answer.body.key, fetchImpl });
    while (answer.ok && answer.body.state === "checking") {
      await wait(POLL_MS);
      answer = await api.fetchUpload({ key: answer.body.key, fetchImpl });
      if (answer.ok && !setFile(form, id, answer.body)) return null;
    }
    if (answer.ok) return null;
    return refusedFile(answer.rejected || (answer.refusal === api.REFUSAL.BROKEN
      ? "That file could not be sent. Check your connection, remove it and try again."
      : "You have been signed out. Sign in again to share a file."));
  };

  const choose = (input) => {
    const room = state.overview.max_files - state.form.files.length;
    const files = [...(input.files || [])];
    const token = state.form.token;
    if (files[0] && !state.form.title.trim() && input.dataset.pick === "files") {
      const title = titleFrom(files[0].name);
      const field = root.querySelector('input[name="title"]');
      if (title) {
        state.form.title = title;
        if (field) field.value = title;
      }
    }
    files.slice(0, room).forEach((file) => add(file, token));
    if (files.length > room) setForm({ problem: `One share can have ${state.overview.max_files} files. The rest were left out.` });
  };

  const send = async () => {
    const problem = whatIsMissing(state.form);
    if (problem) return setForm({ problem });
    setForm({ problem: "", sending: true });
    const answer = await api.sendShare({ payload: payloadOf(state.form), fetchImpl });
    if (!answer.ok) {
      const lost = answer.refusal && "It could not be shared just now. Check your connection, and that you are still signed in, then try again.";
      return setForm({ sending: false, problem: answer.rejected || lost });
    }
    return load({ tab: "sent", form: null, note: answer.body.detail });
  };

  root.addEventListener("input", (event) => {
    const { name, value } = event.target;
    if (state.step === "send" && (name === "title" || name === "message")) state.form[name] = value;
  });

  root.addEventListener("change", (event) => {
    const input = event.target;
    if (state.step !== "send") return;
    if (input.dataset && input.dataset.pick) choose(input);
    else if (input.name === "audience") setForm({ audience: input.value, problem: "" }, "who");
    else if (input.name === "by_email") state.form.byEmail = input.checked;
    else if (["classes", "roles", "staff"].includes(input.name)) {
      const value = input.name === "roles" ? input.value : Number(input.value);
      const others = state.form[input.name].filter((v) => v !== value);
      state.form[input.name] = input.checked ? [...others, value] : others;
    }
  });

  root.addEventListener("submit", (event) => {
    if (event.preventDefault) event.preventDefault();
    if (state.step === "send" && !state.form.sending) return send();
    return null;
  });

  // -- the lists and one share ---------------------------------------------------------

  const more = async (which, ask) => {
    const answer = await ask({ offset: state[which].shares.length, fetchImpl });
    if (!answer.ok) return failed(answer);
    state = { ...state, [which]: joined(state[which], answer.body) };
    return draw();
  };

  const leaveForm = () => {
    // What was uploaded and not shared is taken back, not left counting against the school.
    (state.form ? state.form.files : []).filter((f) => f.key).forEach((f) => api.dropUpload({ key: f.key, fetchImpl }));
    state = { ...state, form: null };
  };

  const act = {
    tab: (hit) => go({ tab: hit.dataset.tab }),
    send: () => go({ step: "send", form: { ...blankForm(state.overview), token: nextId++ } }),
    home: () => {
      leaveForm();
      return load();
    },
    "older-received": () => more("received", api.fetchReceived),
    "older-sent": () => more("sent", api.fetchSent),
    "remove-file": (hit) => {
      const id = Number(hit.dataset.file);
      const gone = state.form.files.find((f) => f.id === id);
      setForm({ files: state.form.files.filter((f) => f.id !== id), problem: "" }, "files");
      if (gone && gone.key) api.dropUpload({ key: gone.key, fetchImpl });
    },
    show: async (hit) => {
      const answer = await api.fetchShare({ id: Number(hit.dataset.share), fetchImpl });
      return answer.ok ? go({ step: "share", share: answer.body }) : failed(answer);
    },
    "ask-withdraw": () => go({ asking: true }),
    keep: () => go({}),
    remind: async () => {
      state = { ...state, busy: true };
      draw();
      const { id } = state.share;
      const answer = await api.remind({ id, fetchImpl });
      const fresh = await api.fetchShare({ id, fetchImpl });
      if (fresh.ok) state = { ...state, share: fresh.body };
      return answer.ok ? go({ note: answer.body.detail }) : failed(answer);
    },
    withdraw: async () => {
      state = { ...state, busy: true };
      draw();
      const answer = await api.withdraw({ id: state.share.id, fetchImpl });
      return answer.ok ? go({ share: answer.body, note: "Withdrawn. Nobody can open it now." }) : failed(answer);
    },
  };

  root.addEventListener("click", (event) => {
    const link = event.target.closest("[data-open]");
    if (link) {
      // The browser follows the link itself; the page only stops calling it new.
      state = { ...state, received: markOpened(state.received, link.dataset.open) };
      setTimeout(() => state.step === "home" && draw(), 0);
      return null;
    }
    const hit = event.target.closest("[data-action]");
    return hit && act[hit.dataset.action] ? act[hit.dataset.action](hit) : null;
  });

  await load();
  return state;
}

if (typeof document !== "undefined") {
  const root = document.getElementById("shared-files");
  if (root) mount(root);
}
