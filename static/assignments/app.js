/**
 * `/assignments/`: a class's notes and assignments, for the staff who post, mark and read them.
 *
 * The address says what is open: `#class/<id>`, `#new`, `#post/<id>`, `#post/<id>/<pupil>`
 * and `#post/<id>/ca`. So Back works, and a reload stays where the teacher was.
 */

import { emptyState, esc } from "../web/html.js";
import { smaller } from "../shared/photo.js";
import { said } from "../shared/words.js";
import * as api from "./api.js";
import { caPage, shownIn } from "./ca.js";
import { makeTray } from "./files.js";
import { markOf, nextToMark, postPage, pupilPage } from "./mark.js";
import {
  armOf, blankForm, classOptions, endPart, filesPart, formPage, listPart, onArm, payloadOf, whatIsMissing, whatPart, workPart,
} from "./post.js";

export function homePage({ overview, classId, list, note = "" }) {
  const { classes, arms } = overview;
  return [
    '<section data-state="home"><div class="page-head"><h1>Assignments</h1>',
    arms.length ? '<a class="btn btn-primary" href="#new">Post to a class</a>' : "",
    "</div>",
    said(note, ""),
    overview.storage ? `<p class="msg" role="status">${esc(overview.storage)}</p>` : "",
    overview.cannot_post ? `<p class="hint">${esc(overview.cannot_post)}</p>` : "",
    classes.length > 1 ? `<label class="field hw-narrow">Class<select name="list-class">${classOptions(classes, classId)}</select></label>` : "",
    classes.length === 1 ? `<h2>${esc(classes[0].name)}</h2>` : "",
    classes.length
      ? `<div data-part="list">${listPart(list)}</div>`
      : overview.cannot_post ? "" : emptyState({ key: "classes", title: "No classes here", text: "There is no class in the part of the school you are looking at." }),
    "</section>",
  ].join("");
}

export function refused(refusal, { portal = "" } = {}) {
  const says = (title, text) =>
    `<section class="state state-refused" role="alert" data-state="${esc(refusal)}"><h1>${title}</h1><p>${text}</p></section>`;
  if (refusal === api.REFUSAL.NOT_HERE) {
    return says("There is nothing for you here", 'Open this page from your school&#39;s own address, signed in as a teacher or the school&#39;s office. <a href="#">See all assignments</a>.');
  }
  if (refusal === api.REFUSAL.EXPIRED || refusal === api.REFUSAL.SIGNED_OUT) {
    const link = portal ? `<a href="//${esc(portal)}/staff-sign-in/">Sign in</a>` : "Sign in";
    return says(refusal === api.REFUSAL.EXPIRED ? "Your session has ended" : "Please sign in", `${link} to see the assignments.`);
  }
  return says("Something went wrong", "This page could not be loaded. Please try again in a moment.");
}

const NOT_SAVED = "It was not saved: the connection dropped, or you have been signed out. Nothing you typed is lost. Try again.";

export async function mount(root, {
  fetchImpl = fetch, shrink = smaller, wait = (ms) => new Promise((r) => setTimeout(r, ms)), place = globalThis.location,
  on = (name, act) => globalThis.addEventListener && globalThis.addEventListener(name, act),
} = {}) {
  const portal = root.dataset.portal || "";
  let at = { step: "" };
  let classId = null;
  let note = "";
  let turn = 0;

  const part = (name, html) => {
    const spot = root.querySelector(`[data-part="${name}"]`);
    if (spot) spot.innerHTML = html;
  };
  const show = (html, { stay = false } = {}) => {
    root.innerHTML = html;
    if (!stay && globalThis.scrollTo) globalThis.scrollTo(0, 0);
  };
  const failed = (answer) => {
    at = { step: "refused" };
    show(refused(answer.refusal || api.REFUSAL.BROKEN, { portal }));
  };
  /** Said where the person is. A dropped connection leaves what they typed on the page. */
  const wrong = (answer) => answer.rejected || NOT_SAVED;
  const to = (hash) => {
    if (place.hash.replace(/^#/, "") === hash) return go();
    place.hash = `#${hash}`;
    return null;
  };

  const tray = makeTray({
    base: api.BASE, shrink, fetchImpl, wait,
    changed: () => {
      if (at.step !== "form") return;
      part("files", filesPart(tray.files, at.overview.max_files));
      part("end", endPart(at.form, tray.busy));
    },
  });

  const draw = {
    post: (options) => show(postPage(at.post, { ...at, back: classId ? `class/${classId}` : "" }), options),
    pupil: (options) => show(pupilPage(at.post, at.work, at), options),
    ca: (options) => show(caPage(at.post, at), options),
  };
  const redraw = (change) => {
    at = { ...at, ...change };
    draw[at.step]({ stay: true });
  };

  // -- what the address says -----------------------------------------------------------

  const open = {
    home: async (id) => {
      const overview = await api.fetchOverview({ fetchImpl });
      if (!overview.ok) return overview;
      const { classes } = overview.body;
      const chosen = classes.find((c) => c.id === (id || classId || overview.body.newest_class)) || classes[0];
      const list = chosen ? await api.fetchPosts({ classId: chosen.id, fetchImpl }) : { ok: true, body: { posts: [], more: false } };
      if (!list.ok) return list;
      return () => {
        classId = chosen ? chosen.id : null;
        at = { step: "home", overview: overview.body, list: list.body };
        show(homePage({ ...at, classId, note }));
      };
    },
    form: async () => {
      const overview = await api.fetchOverview({ fetchImpl });
      if (!overview.ok) return overview;
      return () => {
        at = { step: "form", overview: overview.body, form: blankForm(overview.body, classId) };
        show(formPage(at.form, at.overview, { files: tray.files, busy: tray.busy }));
      };
    },
    post: async (id) => {
      const post = await api.fetchPost({ id, fetchImpl });
      return post.ok ? () => {
        at = { step: "post", post: post.body, filter: at.post && at.post.id === id ? at.filter : "all", note };
        draw.post();
      } : post;
    },
    pupil: async (id, pupil) => {
      const [post, work] = await Promise.all([api.fetchPost({ id, fetchImpl }), api.fetchPupil({ id, pupil, fetchImpl })]);
      if (!post.ok || !work.ok) return post.ok ? work : post;
      return () => {
        at = { step: "pupil", post: post.body, work: work.body, filter: at.filter, note, form: formFor(work.body) };
        draw.pupil();
      };
    },
    ca: async (id) => {
      const [post, parts] = await Promise.all([api.fetchPost({ id, fetchImpl }), api.fetchParts({ id, fetchImpl })]);
      if (!post.ok) return post;
      if (parts.refusal) return parts;
      return () => {
        at = { step: "ca", post: post.body, parts: parts.ok ? parts.body.parts : [], problem: parts.rejected || "", existing: "keep" };
        draw.ca();
      };
    },
  };

  const formFor = (work) => ({ mark: work.pupil.mark === null ? "" : String(work.pupil.mark), comment: work.pupil.comment });

  async function go() {
    const mine = ++turn;
    const [what, id, inside] = place.hash.replace(/^#/, "").split("/");
    if (at.step === "form") tray.clear({ drop: true });
    const next = what === "new" ? open.form()
      : what === "post" && inside === "ca" ? open.ca(Number(id))
        : what === "post" && inside ? open.pupil(Number(id), Number(inside))
          : what === "post" ? open.post(Number(id))
            : open.home(what === "class" ? Number(id) : null);
    const ready = await next;
    // Another link was followed while this was being fetched.
    if (mine !== turn) return null;
    if (typeof ready === "function") ready();
    else failed(ready);
    note = "";
    return null;
  }

  // -- the form ------------------------------------------------------------------------

  const setForm = (change, ...parts) => {
    at.form = { ...at.form, ...change };
    if (parts.includes("what")) part("what", whatPart(at.form, at.overview));
    if (parts.includes("work")) part("work", workPart(at.form));
    part("end", endPart(at.form, tray.busy));
  };

  const send = {
    post: async () => {
      const problem = whatIsMissing(at.form, at.overview, tray.files);
      if (problem) return setForm({ problem });
      const here = at;
      setForm({ problem: "", sending: true });
      const answer = await api.sendPost({ payload: payloadOf(at.form, tray.payload()), fetchImpl });
      if (at !== here) return null;
      if (!answer.ok) return setForm({ sending: false, problem: wrong(answer) });
      // Used now: not to be taken back on the way out.
      tray.clear();
      note = answer.body.detail;
      return to(`post/${answer.body.id}`);
    },
    due: async (fields) => {
      const due = fields.due.value;
      redraw({ busy: true });
      const answer = await api.moveDue({ id: at.post.id, due, fetchImpl });
      return redraw(answer.ok
        ? { post: answer.body, asking: "", busy: false, problem: "", note: `Due ${answer.body.due.said} now.` }
        : { busy: false, note: "", problem: wrong(answer) });
    },
    mark: async (fields) => {
      const here = at;
      const form = { mark: fields.mark.value, comment: fields.comment.value };
      const { mark, problem } = markOf(form.mark, at.work.max_mark);
      if (problem) return redraw({ form, note: "", problem });
      redraw({ form, busy: true, problem: "", note: "" });
      const { pupil, versions } = here.work;
      const answer = await api.saveMark({
        id: here.post.id, pupil: pupil.id, fetchImpl,
        payload: { mark, comment: form.comment, submission_id: versions.length ? versions[0].id : null, seen_mark_id: pupil.mark_id },
      });
      if (at.step !== "pupil" || at.work.pupil.id !== pupil.id) return null;
      if (!answer.ok) {
        redraw({ busy: false, problem: wrong(answer) });
        // Replaced or marked meanwhile: the new work goes on the screen, and what was typed stays.
        const fresh = answer.rejected ? await api.fetchPupil({ id: here.post.id, pupil: pupil.id, fetchImpl }) : answer;
        return fresh.ok && at.step === "pupil" ? redraw({ work: fresh.body }) : null;
      }
      const next = nextToMark(here.post, pupil.id);
      note = `${pupil.name}: ${mark} out of ${here.work.max_mark} saved.${next ? "" : " That was the last one to mark. Return the marks when you are ready."}`;
      return to(next ? `post/${here.post.id}/${next.id}` : `post/${here.post.id}`);
    },
    "ca-preview": async (fields) => {
      const partId = Number(fields.part.value);
      const existing = [...fields.existing].find((r) => r.checked).value;
      const answer = await api.previewCa({ id: at.post.id, payload: { part_id: partId, existing }, fetchImpl });
      return redraw({ partId, existing, confirming: false, preview: answer.ok ? answer.body : null, problem: answer.ok ? "" : wrong(answer) });
    },
    "ca-send": async (fields) => {
      const { preview, post } = at;
      const payload = {
        part_id: preview.part.id, existing: preview.existing, shown: shownIn(preview),
        confirm_replace: Boolean(fields.confirm_replace && fields.confirm_replace.checked),
      };
      redraw({ busy: true, problem: "" });
      const answer = await api.sendCa({ id: post.id, payload, fetchImpl });
      if (answer.ok) return redraw({ sent: answer.body, busy: false });
      // What was shown is not what is there now: show it again, and ask again.
      const again = await api.previewCa({ id: post.id, payload: { part_id: payload.part_id, existing: payload.existing }, fetchImpl });
      return redraw({ busy: false, confirming: false, problem: wrong(answer), preview: again.ok ? again.body : null });
    },
  };

  root.addEventListener("submit", (event) => {
    if (event.preventDefault) event.preventDefault();
    const which = event.target.dataset.form;
    if (at.busy || (which === "post" && (at.form.sending || tray.busy))) return null;
    return send[which] ? send[which](event.target.elements) : null;
  });

  root.addEventListener("input", (event) => {
    const { name, value } = event.target;
    if (at.step === "form" && ["title", "text", "max", "due"].includes(name)) at.form[name] = value;
    if (at.step === "pupil" && ["mark", "comment"].includes(name)) at.form = { ...at.form, [name]: value };
  });

  root.addEventListener("change", (event) => {
    const input = event.target;
    if (input.name === "list-class") return to(`class/${input.value}`);
    if (at.step !== "form") return null;
    if (input.dataset && input.dataset.pick) {
      const left = tray.add(input.files || []);
      return setForm({ problem: left ? `There can be ${at.overview.max_files} files. The rest were left out.` : "" });
    }
    if (input.name === "class") {
      const arm = armOf({ classId: Number(input.value) }, at.overview);
      return setForm({ ...onArm(at.form, arm), problem: "" }, "what", "work");
    }
    if (input.name === "subject") return setForm({ subjectId: Number(input.value) || null, problem: "" });
    if (input.name === "kind") return setForm({ kind: input.value, problem: "" }, "work");
    if (input.name === "answer") return setForm({ answer: input.value, problem: "" }, "work");
    if (input.name === "late") at.form.late = input.checked;
    return null;
  });

  // -- the buttons ---------------------------------------------------------------------

  const act = {
    older: async () => {
      const answer = await api.fetchPosts({ classId, offset: at.list.posts.length, fetchImpl });
      if (!answer.ok) return failed(answer);
      const have = new Set(at.list.posts.map((p) => p.id));
      at.list = { posts: [...at.list.posts, ...answer.body.posts.filter((p) => !have.has(p.id))], more: answer.body.more };
      return part("list", listPart(at.list));
    },
    "remove-file": (hit) => tray.remove(Number(hit.dataset.file)),
    "retry-files": () => tray.retry(),
    filter: (hit) => redraw({ filter: hit.dataset.filter, note: "", problem: "" }),
    "ask-due": () => redraw({ asking: "due", note: "", problem: "" }),
    "ask-down": () => redraw({ asking: "down", note: "", problem: "" }),
    "ask-send": () => redraw({ confirming: true, problem: "" }),
    keep: () => redraw({ asking: "", confirming: false, problem: "" }),
    "take-down": async () => {
      redraw({ busy: true });
      const answer = await api.takeDown({ id: at.post.id, fetchImpl });
      redraw(answer.ok
        ? { post: answer.body, asking: "", busy: false, problem: "", note: "Taken down. Nobody at home can see it now." }
        : { busy: false, problem: wrong(answer) });
    },
    return: async () => {
      redraw({ busy: true, note: "", problem: "" });
      const { id } = at.post;
      const answer = await api.giveBack({ id, fetchImpl });
      const fresh = answer.ok ? await api.fetchPost({ id, fetchImpl }) : answer;
      redraw({ busy: false, post: fresh.ok ? fresh.body : at.post, note: answer.ok ? answer.body.detail : "", problem: answer.ok ? "" : wrong(answer) });
    },
  };
  root.addEventListener("click", (event) => {
    const hit = event.target.closest("[data-action]");
    return hit && act[hit.dataset.action] && !hit.disabled ? act[hit.dataset.action](hit) : null;
  });
  on("hashchange", go);
  on("online", () => tray.lost && tray.retry());

  await go();
}

if (typeof document !== "undefined") {
  const root = document.getElementById("assignments");
  if (root) {
    import("../web/dates.js").then((dates) => dates.enhanceDates(root), () => {});
    import("../web/picker.js").then((picker) => picker.enhanceSelects(root), () => {});
    mount(root);
  }
}
