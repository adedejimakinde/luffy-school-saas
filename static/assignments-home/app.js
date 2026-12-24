/**
 * `/assignments/mine/`: a pupil's or a parent's assignments and notes.
 *
 * The address says what is open (`#<child>/<post>`), so Back works and a reload stays put.
 * "Submitted" is drawn from the server's own answer and from nothing else.
 */

import { makeTray } from "../assignments/files.js";
import { smaller } from "../shared/photo.js";
import * as api from "./api.js";
import { makeDrafts } from "./draft.js";
import { endPart, filesPart, listPage, LOST, postPage, refused, signInPage, whatIsMissing } from "./states.js";

const MAX_FILES = 5;
/** Written work still reads at this size, and two photos go up in seconds rather than minutes. */
const forWork = (file) => smaller(file, { side: 1600, enough: 400 * 1024 });

export async function mount(root, {
  fetchImpl = fetch, shrink = forWork, wait = (ms) => new Promise((r) => setTimeout(r, ms)),
  store = globalThis.sessionStorage, place = globalThis.location, on = (name, act) => globalThis.addEventListener && globalThis.addEventListener(name, act),
} = {}) {
  const portal = root.dataset.portal || "";
  const drafts = makeDrafts(store);
  let home = null;
  let tab = "due";
  /** The list on the screen, so a tab changes at once and asks the server nothing. */
  let list = null;
  let open = null; // { child, id, post, known, unsure }
  let form = { text: "", open: false, sending: false, problem: "" };
  let turn = 0;

  const part = (name, html) => {
    const spot = root.querySelector(`[data-part="${name}"]`);
    if (spot) spot.innerHTML = html;
  };
  const show = (html) => {
    root.innerHTML = html;
    if (globalThis.scrollTo) globalThis.scrollTo(0, 0);
  };
  const keep = () => open && drafts.write(open.child, open.id, { text: form.text, files: tray.saved() });
  const drawForm = (...parts) => {
    if (!open || !open.post) return;
    if (parts.includes("files")) part("files", filesPart(tray.files, MAX_FILES));
    part("end", endPart({ ...form, busy: tray.busy, again: Boolean(open.post.work) }));
  };
  const signIn = (more = {}) => {
    home = null;
    show(signInPage({ portal, ...more }));
  };
  const ended = () => {
    keep();
    signIn({ note: "You have been signed out. Sign in again: what you typed is still here." });
  };
  const failed = (answer) =>
    answer.refusal === api.REFUSAL.SIGNED_OUT || answer.refusal === api.REFUSAL.EXPIRED
      ? home ? ended() : signIn()
      : show(refused(answer.refusal || api.REFUSAL.BROKEN));

  const tray = makeTray({
    base: api.BASE, max: MAX_FILES, shrink, fetchImpl, wait, ended,
    changed: () => {
      keep();
      drawForm("files");
    },
  });

  const drawPost = (note = "") => show(postPage({ post: open.post, form: { ...form, files: tray.files, max: MAX_FILES, busy: tray.busy }, note }));

  const drawList = () => show(listPage({ home, child: list.child, items: list.items, tab }));

  /** Draw what the address says. */
  const go = async () => {
    const mine = ++turn;
    if (!home) {
      const answer = await api.fetchHome({ fetchImpl });
      if (mine !== turn) return null;
      if (!answer.ok) return failed(answer);
      home = answer.body;
    }
    const [childId, postId] = place.hash.replace(/^#/, "").split("/").map(Number);
    const child = home.children.find((c) => c.id === childId) || home.children[0];
    keep();
    open = null;
    tray.clear();
    if (!child) return show(listPage({ home, child: null, items: [], tab }));
    if (!postId) {
      const answer = await api.fetchItems({ child: child.id, fetchImpl });
      if (mine !== turn) return null;
      if (!answer.ok) return failed(answer);
      open = null;
      list = answer.body;
      return drawList();
    }
    const answer = await api.fetchPost({ child: child.id, post: postId, fetchImpl });
    if (mine !== turn) return null;
    if (!answer.ok) return failed(answer);
    const draft = drafts.read(child.id, postId);
    form = { text: draft.text, open: Boolean(draft.text || draft.files.length), sending: false, problem: "" };
    open = { child: child.id, id: postId, post: answer.body, unsure: false };
    tray.restore(draft.files);
    return drawPost();
  };

  const versionOf = (post) => (post.work ? post.work.version : 0);

  /** The school has it: `post` is its own answer, with the work in it. */
  const accepted = (post) => {
    drafts.drop(open.child, open.id);
    tray.clear();
    form = { text: "", open: false, sending: false, problem: "" };
    open = { ...open, post, unsure: false };
    drawPost(post.work.late ? "Submitted late. The school has your work." : "Submitted. The school has your work.");
  };

  const submit = async () => {
    const problem = whatIsMissing(open.post, { ...form, files: tray.files });
    if (problem) {
      form.problem = problem;
      return drawForm();
    }
    const here = open;
    const payload = open.post.answer_by === "typed" ? { text: form.text } : { files: tray.payload() };
    form = { ...form, problem: "", sending: true };
    drawForm();
    const still = () => open === here;
    if (here.unsure) {
      // The last try may have arrived and only its answer been lost. Look before sending twice.
      const now = await api.fetchPost({ child: here.child, post: here.id, fetchImpl });
      if (!still()) return null;
      const work = now.ok && versionOf(now.body) > versionOf(here.post) ? now.body.work : null;
      if (work && work.files.length === tray.files.length && work.text.trim() === (payload.text || "").trim()) return accepted(now.body);
    }
    const answer = await api.sendWork({ child: here.child, post: here.id, payload, fetchImpl });
    if (!still()) return null;
    if (answer.ok && answer.body.work) return accepted(answer.body);
    if (answer.refusal === api.REFUSAL.SIGNED_OUT || answer.refusal === api.REFUSAL.EXPIRED) return ended();
    here.unsure = Boolean(answer.refusal);
    form = { ...form, sending: false, problem: answer.rejected || LOST };
    return drawForm();
  };

  const enter = async (fields) => {
    const number = fields.admission_number.value;
    const pin = fields.pin.value;
    if (!number.trim() || !pin.trim()) return signIn({ number, problem: "Type your admission number and your PIN." });
    signIn({ number, busy: true });
    const answer = await api.signIn({ admission_number: number, pin, fetchImpl });
    if (!answer.ok) return signIn({ number, problem: answer.rejected });
    home = answer.body;
    return go();
  };

  root.addEventListener("submit", (event) => {
    if (event.preventDefault) event.preventDefault();
    const which = event.target.dataset.form;
    if (which === "sign-in") return enter(event.target.elements);
    return which === "work" && open && !form.sending && !tray.busy ? submit() : null;
  });
  root.addEventListener("input", (event) => {
    if (event.target.name !== "text" || !open) return;
    form.text = event.target.value;
    keep();
  });
  root.addEventListener("change", (event) => {
    if (!event.target.dataset || !event.target.dataset.pick || !open) return;
    const left = tray.add(event.target.files || []);
    form.problem = left ? `There can be ${MAX_FILES} files. The rest were left out.` : "";
    drawForm("files");
  });

  const act = {
    child: (hit) => { place.hash = `#${hit.dataset.child}`; },
    tab: (hit) => {
      tab = hit.dataset.tab;
      return drawList();
    },
    replace: () => {
      form.open = true;
      drawPost();
    },
    "remove-file": (hit) => tray.remove(Number(hit.dataset.file)),
    "retry-files": () => tray.retry(),
    reload: () => go(),
    "sign-out": async () => {
      const answer = await api.signOut({ fetchImpl });
      if (answer.refusal === api.REFUSAL.BROKEN) return show(refused(answer.refusal));
      // Nothing is open and nobody is here before the address changes, or the draft is written back.
      open = null;
      home = null;
      tray.clear();
      drafts.forgetAll();
      place.hash = "";
      return signIn({ note: "You are signed out." });
    },
  };
  root.addEventListener("click", (event) => {
    const hit = event.target.closest("[data-action]");
    return hit && act[hit.dataset.action] ? act[hit.dataset.action](hit) : null;
  });
  on("hashchange", () => home && go());
  // Back in signal: what was waiting goes up without being asked.
  on("online", () => tray.lost && tray.retry());

  await go();
}

if (typeof document !== "undefined") {
  const root = document.getElementById("my-assignments");
  if (root) mount(root);
}
