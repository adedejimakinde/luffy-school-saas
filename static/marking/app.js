/**
 * The marking screen: pick a paper and a class, then type marks.
 *
 * One mark per request, saved on blur: a teacher tabs through thirty cells over twenty minutes,
 * so a write is one cell and there is no bulk submit. Each box carries the version it was drawn
 * with and sends it back as `expected_version`; empty means "I was shown no mark", an insert.
 * Every answer carries the new version and total, so a cell is redrawn from the response.
 * Emptying a box that holds a mark takes the mark back (a DELETE, never a zero).
 *
 * What did not land is kept, and shown, until the teacher says so (`docs/offline.md` D5, S2,
 * S3). A blur queues the write in this teacher's outbox for this school (`outbox.js`), sent at
 * once when it can be and when the browser is back online. `applySave()` draws every answer:
 * in the box when typing again is the remedy, in the note when the box now belongs to somebody
 * else's answer. What is unsent or refused is on the phone too (`withOutbox()`).
 *
 * It opens with no connection (S5), from a copy of the papers and sheet kept for this person at
 * this school (`web/snapshots.js`); marks typed over a copy are queued as ever. A phone two
 * people share (S7) opens only its own person's outbox; another's unsent work is said ("Held
 * for Kemi") and never shown or sent (D7).
 */

import { csrfToken } from "../web/http.js";
import { forgetPages, guardSignOut, registerWorker } from "../web/offline.js";
import { indexedDbSnapshots, liveOrCopy } from "../web/snapshots.js";
import { REFUSAL, SAVE, fetchSheet, fetchWhere, fillFromRegister, sendQueued, whoIsSignedIn } from "./api.js";
import {
  HELD,
  STOPPED,
  cellOf,
  conflictsOf,
  dismiss as dismissQueued,
  drain,
  enqueue,
  isOverdue,
  newKey,
  openOutbox,
  outboxName,
  release,
  retryDelay,
  useMine,
} from "./outbox.js";
import * as states from "./states.js";
import { heldElsewhere, indexedDbStore, memoryStore, othersOf, rememberWho } from "../web/store.js";

/** The markup for one state. Pure, so every branch is testable. */
export function htmlFor(state, { portal = "", timeZone, now, held = [], conflicts = [] } = {}) {
  switch (state.step) {
    case "choose":
      return states.choose({ ...state, timeZone, now, held, conflicts });
    case "no-term":
      return states.noTerm();
    case "sheet":
      return states.sheet({ ...state, portal, timeZone, now });
    case REFUSAL.NOT_A_MARKER:
      return states.notAMarker(state);
    case REFUSAL.WRONG_HOST:
      return states.wrongHost();
    case REFUSAL.EXPIRED:
      return states.signedOut({ portal, expired: true });
    case REFUSAL.SIGNED_OUT:
      return states.signedOut({ portal });
    default:
      return states.broken();
  }
}

/**
 * Turn the `/where/` answer into a state.
 *
 * A 200 with no current term is **not** a refusal: the password was right and
 * this person may mark. What is missing is a school setting, so it gets its
 * own screen naming who can fix it.
 */
export function fromWhere(answer) {
  if (!answer.ok) return { step: answer.refusal, ...answer.body };
  if (!answer.body.term_id) return { step: "no-term" };
  return { step: "choose", ...answer.body, asOf: answer.asOf || null };
}

/** Turn a `SheetOut` into the marking screen. */
export function fromSheet(answer) {
  if (!answer.ok) return { step: answer.refusal, ...answer.body };
  return { step: "sheet", ...answer.body, notes: {}, kept: {}, session: null, asOf: answer.asOf || null };
}

/**
 * What one save did to one cell, as the next render of the sheet.
 *
 * The three refusals are kept apart because their remedies are:
 *
 * - **conflict** — somebody else moved it. The cell is redrawn to *their*
 *   value and *their* version, because "somebody changed this" is not useful
 *   and "Kemi entered 17 while you were typing" is. Redrawing to their version
 *   is also what makes the teacher's next save a deliberate overwrite rather
 *   than a second conflict. A null `current` means it was **cleared**, which
 *   is a different sentence from a new number.
 * - **locked** — the term left draft. Nothing the page can reload reopens it,
 *   so the whole sheet is marked locked rather than the one cell retried.
 * - **invalid** — the number is the problem. What was typed is left in the
 *   box to be corrected, because clearing it would throw away the only copy.
 *
 * `typed` is what the teacher entered. Every branch that is not a save keeps
 * it — see the module docstring for where, and why there.
 */
export function applySave(state, id, result, typed = null) {
  const notes = { ...state.notes };
  const kept = { ...state.kept };
  if (result.ok) {
    delete notes[id];
    delete kept[id];
    return { ...state, notes, kept, session: null, rows: replace(state.rows, id, result.cell) };
  }
  if (result.outcome === SAVE.CONFLICT) {
    const current = result.body.current;
    notes[id] = {
      kind: "conflict",
      detail: current
        ? `Saved as ${current.value} by somebody else. ${entered(typed)} ` +
          "Type over it to change it."
        : `Somebody cleared this mark while you were typing it. ${entered(typed)}`,
    };
    kept[id] = { value: typed, inBox: false, retry: false };
    return {
      ...state,
      notes,
      kept,
      rows: replace(state.rows, id, current || { student_membership_id: id, value: null, version: null }),
    };
  }
  if (result.outcome === SAVE.LOCKED) {
    notes[id] = { kind: "unsaved", detail: `Not saved. ${entered(typed)}` };
    kept[id] = { value: typed, inBox: false, retry: false };
    return { ...state, notes, kept, locked: true, locked_reason: result.body.detail };
  }
  if (result.outcome === SAVE.INVALID) {
    notes[id] = { kind: "invalid", detail: result.body.detail };
    kept[id] = { value: typed, inBox: true, retry: false };
    return { ...state, notes, kept };
  }
  if (result.refusal === REFUSAL.NOT_A_MARKER) {
    // Authority changed under an open sheet. Nothing here can be typed any
    // more, so the value goes in the note and the sheet closes.
    notes[id] = { kind: "unsaved", detail: `Not saved. ${entered(typed)}` };
    kept[id] = { value: typed, inBox: false, retry: false };
    return {
      ...state,
      notes,
      kept,
      locked: true,
      locked_reason:
        (result.body && result.body.detail) ||
        "Your account can no longer enter marks on this sheet. The school office can say why.",
    };
  }
  if (
    result.refusal === REFUSAL.EXPIRED ||
    result.refusal === REFUSAL.SIGNED_OUT ||
    result.refusal === REFUSAL.BROKEN
  ) {
    const lapsed = result.refusal !== REFUSAL.BROKEN;
    notes[id] = {
      kind: "unsaved",
      detail: lapsed
        ? "Not saved: your session has ended. Sign in again, then press Try again."
        : "Not sent yet: the connection failed. It is kept on this phone and sent " +
          "when the connection is back, or press Try again.",
    };
    kept[id] = { value: typed, inBox: true, retry: true };
    return {
      ...state,
      notes,
      kept,
      session: lapsed ? (result.refusal === REFUSAL.EXPIRED ? "expired" : "signed-out") : state.session,
    };
  }
  return { step: result.refusal, ...result.body };
}

/** What the teacher did to a cell, for a note: typed a number, or emptied the box. */
const entered = (typed) => (typed === "" ? "You cleared it." : `You entered ${typed}.`);

/** The teacher is done with a kept value: forget it and the note about it. */
export function dismiss(state, id) {
  const notes = { ...state.notes };
  const kept = { ...state.kept };
  delete notes[id];
  delete kept[id];
  return { ...state, notes, kept };
}

/** The name a sheet's copy is kept under. */
export const sheetName = ({ assessmentId, classGroupId }) => `sheet:${assessmentId}:${classGroupId}`;

/** What the page says when the browser will not keep the outbox. */
const VOLATILE =
  "This browser is not keeping marks that have not been sent. " +
  "Keep this page open until every mark on it is saved.";

/** Is this outbox entry a cell of the sheet on screen? */
export function onThisSheet(state, entry) {
  return (
    state.step === "sheet" &&
    entry.assessmentId === state.assessment_id &&
    (state.rows || []).some((row) => row.student_membership_id === entry.studentMembershipId)
  );
}

/**
 * One outbox answer, drawn. `entries` is the outbox after the answer was
 * settled, which says what is now kept for the cell: the teacher's latest
 * value, which may be one typed while the attempt was out.
 */
export function afterSend(state, entries, entry, answer) {
  if (!onThisSheet(state, entry)) return state;
  const id = entry.studentMembershipId;
  const left = entries.find((e) => e.cell === entry.cell);
  // The teacher's latest: a value typed while this one was out waits in
  // `next` until the answer comes, and a stop is no answer.
  const typed = left ? (left.next === null || left.next === undefined ? left.value : left.next) : entry.value;

  if (answer.landed) {
    const landed = applySave(state, id, { ok: true, cell: answer.cell }, typed);
    // A value typed while this one was out is a write of its own, still queued.
    return left ? queued(landed, id, left.value) : landed;
  }
  if (answer.held) return held(state, id, answer, typed);
  const stopped =
    answer.stop === STOPPED.SESSION
      ? applySave(state, id, { ok: false, refusal: answer.refusal || REFUSAL.EXPIRED, body: {} }, typed)
      : applySave(state, id, { ok: false, refusal: REFUSAL.BROKEN, body: {} }, typed);
  // Still in the outbox, and going when it can: nothing on screen may offer to
  // forget it, because dismissing forgets only what will not be sent.
  return { ...stopped, kept: { ...stopped.kept, [id]: { ...stopped.kept[id], queued: true } } };
}

/**
 * The sheet as the server drew it, with this teacher's outbox drawn over it:
 * every value not yet sent, and every value refused and not yet dismissed
 * (requirement 8). What a page load forgot, the phone kept.
 */
export function withOutbox(state, entries, { now = Date.now() } = {}) {
  let drawn = state;
  for (const entry of entries) {
    if (!onThisSheet(drawn, entry)) continue;
    const id = entry.studentMembershipId;
    const typed = entry.next === null || entry.next === undefined ? entry.value : entry.next;
    if (entry.held) {
      // The row is fresh from the server, so for a conflict it already shows
      // whatever is there now — which is what the teacher must see beside theirs.
      const row = drawn.rows.find((r) => r.student_membership_id === id);
      const current =
        row.value === null || row.value === undefined
          ? null
          : { student_membership_id: id, value: row.value, version: row.version };
      const closedTheSheet = [HELD.LOCKED, HELD.FORBIDDEN, HELD.REFUSED].includes(entry.held.kind);
      drawn = closedTheSheet
        ? heldBefore(drawn, id, entry.held, typed)
        : held(drawn, id, { ...entry.held, held: entry.held.kind, current }, typed);
    } else {
      drawn = queued(drawn, id, typed);
    }
    if (isOverdue(entry, now)) drawn = overdue(drawn, id);
  }
  return drawn;
}

/**
 * A value in the outbox and not yet answered. In the box, with Try again, and
 * with no Dismiss: it may already be on the wire, and a write that has left
 * cannot be called back.
 */
function queued(state, id, value) {
  return {
    ...state,
    notes: { ...state.notes, [id]: { kind: "queued", detail: "Not sent yet." } },
    kept: { ...state.kept, [id]: { value, inBox: true, retry: true, queued: true } },
  };
}

/** A final answer from the outbox, told to `applySave()` as a direct save's. */
function held(state, id, answer, typed) {
  switch (answer.held) {
    case HELD.CONFLICT:
      return applySave(state, id, { ok: false, outcome: SAVE.CONFLICT, body: { current: answer.current || null } }, typed);
    case HELD.LOCKED:
      return applySave(state, id, { ok: false, outcome: SAVE.LOCKED, body: { detail: answer.detail } }, typed);
    case HELD.INVALID:
      return applySave(state, id, { ok: false, outcome: SAVE.INVALID, body: { detail: answer.detail } }, typed);
    case HELD.FORBIDDEN:
      return applySave(state, id, { ok: false, refusal: REFUSAL.NOT_A_MARKER, body: { detail: answer.detail } }, typed);
    default:
      // Any other refusal: final, and nothing typed into the box would change it.
      return {
        ...state,
        notes: {
          ...state.notes,
          [id]: {
            kind: "unsaved",
            detail: `Not saved: ${answer.detail || "the school's server refused it."} ${entered(typed)}`,
          },
        },
        kept: { ...state.kept, [id]: { value: typed, inBox: false, retry: false } },
      };
  }
}

/**
 * A value a lock, or a refusal of authority, stopped on an earlier page load.
 *
 * Not drawn as the refusal was live, because it closed the sheet then and the
 * sheet as the server draws it now is what says whether it is closed. Still
 * locked: the note, and the boxes stay shut. Sent back since, or the teacher's
 * authority restored: the number is in the box with Try again, which sends it
 * as it was first queued (`release()`).
 */
function heldBefore(state, id, hold, typed) {
  const said = hold.detail ? ` ${hold.detail}` : "";
  if (state.locked) {
    return {
      ...state,
      notes: { ...state.notes, [id]: { kind: "unsaved", detail: `Not saved. ${entered(typed)}` } },
      kept: { ...state.kept, [id]: { value: typed, inBox: false, retry: false } },
    };
  }
  return {
    ...state,
    notes: {
      ...state.notes,
      [id]: { kind: "unsaved", detail: `Not saved when it was sent:${said} ${entered(typed)} Press Try again to send it now.` },
    },
    kept: { ...state.kept, [id]: { value: typed, inBox: true, retry: true } },
  };
}

/** OPEN-3: seven days, then flagged. Never deleted by the page. */
function overdue(state, id) {
  const note = state.notes[id];
  return {
    ...state,
    notes: { ...state.notes, [id]: { ...note, detail: `${note.detail} Entered more than seven days ago.` } },
  };
}

/**
 * Browsers that may delete what this page keeps. Safari, and every browser on
 * an iPhone or iPad, which all run Safari's engine, clear a site's stored data
 * after seven days of use without a visit to it (OPEN-6) — the same seven days
 * a queued mark is allowed to wait.
 */
export function storageMayBeCleared(userAgent = "") {
  if (/iPhone|iPad|iPod/.test(userAgent)) return true;
  return /Safari\//.test(userAgent) && !/(Chrome|Chromium|CriOS|Edg|OPR|Android)/.test(userAgent);
}

/** What a cell's box was drawn with: the kept number when it is in the box. */
function drawnValue(state, id) {
  const kept = (state.kept || {})[id];
  if (kept && kept.inBox) return kept.value;
  const row = (state.rows || []).find((r) => r.student_membership_id === id);
  return row ? row.value : null;
}

function replace(rows, id, cell) {
  return (rows || []).map((row) =>
    row.student_membership_id === id ? { ...row, ...cell } : row,
  );
}

/**
 * Draw the page into `root` and wire it.
 *
 * Everything the outbox needs from the browser is a parameter, so the tests
 * can hand it a store, a host and a clock: `openStore` is IndexedDB, `host` is
 * the school's (`outboxName()`), `schedule` is the backoff timer, `whenOnline`
 * is the browser's `online` event.
 */
export async function mount(
  root,
  {
    fetchImpl = fetch,
    host = root.dataset.host || (typeof location !== "undefined" ? location.host : ""),
    openStore = indexedDbStore,
    openSnapshots = indexedDbSnapshots,
    signOutTarget = typeof document !== "undefined" ? document : null,
    confirmFn = (text) => (typeof window !== "undefined" ? window.confirm(text) : true),
    clearPages = forgetPages,
    userAgent = typeof navigator !== "undefined" ? navigator.userAgent : "",
    schedule = (run, ms) => setTimeout(run, ms),
    whenOnline = (run) => {
      if (typeof window !== "undefined") window.addEventListener("online", run);
    },
    now = Date.now,
    mint = newKey,
  } = {},
) {
  const portal = root.dataset.portal || "";
  const timeZone = root.dataset.timeZone || undefined;
  let state = { step: "loading" };
  let where = null;
  let picked = { assessmentId: null, classGroupId: null };
  let outbox = null;
  let owner = null;
  let warnings = [];
  let failures = 0;
  let draining = null;
  let again = false;
  let freshToken = false;
  let retrying = false;
  let stale = false;
  let lastRefusal = null;
  let outboxName_ = null;
  let shelf = null;
  let showingCopy = false;
  let held = [];
  // This teacher's outbox as last read or written, for the conflicts on the paper list.
  let entriesNow = [];
  // Set at sign-out: nothing is kept after that, however late an answer comes.
  let leaving = false;

  let drawing = false;
  const draw = () => {
    // The box the teacher is in is theirs: a redraw lands while they move from one box to the
    // next (the blur's own), and replacing it would drop the keyboard and what they have typed.
    const doc = root.ownerDocument;
    const at = doc && doc.activeElement;
    const kept = at && at.id && root.contains(at) ? { id: at.id, value: at.value } : null;
    // Replacing a focused box makes the browser blur it, which is not the teacher leaving it:
    // the blur handler must not save the half-typed number it carries.
    drawing = true;
    root.innerHTML = htmlFor(state, { portal, timeZone, now: new Date(now()), held, conflicts: conflictsOf(entriesNow, papers()) });
    drawing = false;
    const back = kept && doc.getElementById(kept.id);
    if (back) {
      back.value = kept.value;
      back.focus();
    }
  };

  /** An answer from the server, or the phone's copy when it was not reached. */
  const seen = async (name, answer) => {
    const kept = await liveOrCopy({
      shelf,
      host,
      userId: name === "where" ? null : owner,
      name,
      answer,
      at: new Date(now()).toISOString(),
      keeping: !leaving,
    });
    if (kept.asOf) showingCopy = true;
    return kept;
  };

  /**
   * The browser stopped keeping the outbox (database closed, disk full). Said:
   * the page carries on with it in memory, and the warning says so. What the
   * database held is sent by the next page load that can open it.
   */
  const keptInMemoryFromNowOn = (error) => {
    console.error("The marks outbox could not be kept.", error);
    outbox = openOutbox(memoryStore(outboxName_));
    warnings = [VOLATILE];
    if (state.step === "sheet") state = { ...state, warnings };
  };

  /** A change to the outbox that a failing store cannot lose. */
  const change = async (update) => {
    try {
      entriesNow = await outbox.update(update);
    } catch (error) {
      keptInMemoryFromNowOn(error);
      entriesNow = await outbox.update(update);
    }
    return entriesNow;
  };

  const readOutbox = async () => {
    try {
      entriesNow = await outbox.read();
    } catch (error) {
      keptInMemoryFromNowOn(error);
      entriesNow = [];
    }
    return entriesNow;
  };

  /** Each paper's name, from `/where/`, for a conflict queued before entries kept one. */
  const papers = () =>
    Object.fromEntries(
      ((where && where.assessments) || []).map((a) => [
        a.id,
        `${a.subject} · ${a.name}${a.class_group ? `, ${a.class_group}` : ""}`,
      ]),
    );

  /** The child and the paper a cell on the open sheet is, for its outbox entry. */
  const labelOf = (id) => {
    const row = (state.rows || []).find((r) => r.student_membership_id === id);
    return {
      child: (row && row.student) || "",
      paper: `${state.subject || ""} · ${state.assessment || ""}${state.class_group ? `, ${state.class_group}` : ""}`,
    };
  };

  const drawSheet = async (answer) => {
    state = { ...fromSheet(answer), warnings };
    if (outbox) state = withOutbox(state, await readOutbox(), { now: now() });
    draw();
  };

  const openSheet = async () => {
    if (!picked.assessmentId || !picked.classGroupId) return;
    showingCopy = false;
    const answer = await seen(sheetName(picked), await fetchSheet({ ...picked, fetchImpl }));
    if (!answer.ok) {
      state = fromSheet(answer);
      draw();
      return;
    }
    await drawSheet(answer);
  };

  /**
   * Ask for the open sheet again, and draw it only if it came. Called after a
   * resent write lands; a failed fetch then must not replace a sheet full of
   * kept numbers with a broken page, so it keeps what is on screen and tries
   * again after the next drain.
   */
  const refreshSheet = async () => {
    const before = showingCopy;
    const answer = await seen(sheetName(picked), await fetchSheet({ ...picked, fetchImpl }));
    // A copy would take the teacher's typing off the sheet on screen.
    if (answer.asOf) showingCopy = before;
    if (!answer.ok || answer.asOf || state.step !== "sheet") return false;
    showingCopy = false;
    await drawSheet(answer);
    return true;
  };

  /** The connection is back while a copy is shown: draw the server's answer. */
  const comeBack = async () => {
    if (!showingCopy) return;
    const answer = await seen("where", await fetchWhere({ fetchImpl }));
    if (!answer.ok || answer.asOf) return;
    where = answer.body;
    showingCopy = false;
    if (picked.assessmentId && picked.classGroupId) {
      await openSheet();
    } else {
      state = fromWhere(answer);
      draw();
    }
  };

  /**
   * Drain the outbox, one drain at a time. A kick that arrives while a drain
   * runs is not dropped: that drain may already have found the queue empty, so
   * it goes round again.
   */
  const kick = () => {
    if (!outbox) return Promise.resolve(null);
    if (draining) {
      again = true;
      return draining;
    }
    draining = (async () => {
      let stopped;
      do {
        again = false;
        if (freshToken) {
          // D7: after an outage or a sign-in, the CSRF token is fetched afresh
          // before the first write rather than found stale by it.
          try {
            await csrfToken({ fetchImpl, refresh: true });
            freshToken = false;
          } catch {
            // No connection yet. The drain finds that out and says so.
          }
        }
        stopped = await drain({
          outbox,
          owner,
          whoIsSignedIn: async () => {
            const who = await whoIsSignedIn({ fetchImpl });
            lastRefusal = who.refusal || null;
            return who;
          },
          send: (entry) => sendQueued(entry, { fetchImpl }),
          onChange: (entries, entry, answer) => {
            entriesNow = entries;
            state = afterSend(state, entries, entry, answer);
            // A resent write that landed may be answered from its receipt,
            // which says what the *first* arrival did (`sync/receipts.py`),
            // not what the cell holds now. The sheet is asked again once the
            // drain is done, rather than trusting that answer as current.
            if (answer.landed && entry.sent) stale = true;
            draw();
          },
          now,
          mint,
        });
      } while (again && stopped === STOPPED.EMPTY);
      return stopped;
    })().catch((error) => {
      // The browser refused to keep the outbox — a full disk, storage cleared
      // under the page. Said in the console and not swallowed; and the next
      // kick starts afresh rather than finding this one still running.
      console.error("The marks outbox could not be kept.", error);
      return null;
    });

    return draining.then(async (stopped) => {
      draining = null;
      if (stale && state.step === "sheet" && (await refreshSheet())) stale = false;
      if (stopped === STOPPED.OFFLINE) {
        failures += 1;
        freshToken = true;
        // One retry waiting at a time. Every blur while offline ends in this
        // branch, and a timer each would be a polling loop per mark typed.
        if (!retrying) {
          retrying = true;
          schedule(() => {
            retrying = false;
            return kick();
          }, retryDelay(failures));
        }
      } else {
        failures = 0;
      }
      if (stopped === STOPPED.SESSION) {
        freshToken = true;
        // Stopped at "who is signed in", before anything was sent, so no cell
        // was told: the sheet says it, as a lapsed save always has.
        if (state.step === "sheet" && !state.session) {
          state = { ...state, session: lastRefusal === REFUSAL.SIGNED_OUT ? "signed-out" : "expired" };
          draw();
        }
      }
      if (stopped === STOPPED.NOT_A_MARKER && state.step === "sheet" && !state.locked) {
        // As a 403 on a write closes the boxes (`applySave()`), and the marks
        // not yet sent stay queued: whoever this is, nothing is final for them.
        state = {
          ...state,
          locked: true,
          locked_reason:
            "The account signed in here cannot enter marks at this school now. The school " +
            "office can say why. Marks not yet sent are kept on this phone.",
        };
        draw();
      }
      if (state.step === "sheet") {
        const notTheAuthor = stopped === STOPPED.NOT_THE_AUTHOR;
        if (Boolean(state.notTheAuthor) !== notTheAuthor) {
          state = { ...state, notTheAuthor };
          draw();
        }
      }
      // A kick that came after the loop's last look and before `draining`
      // cleared found a drain finishing, and nobody went round again for it.
      if (again && stopped === STOPPED.EMPTY) {
        again = false;
        return kick();
      }
      return stopped;
    });
  };

  shelf = await openSnapshots();
  const whereAnswer = await seen("where", await fetchWhere({ fetchImpl }));
  if (whereAnswer.ok) {
    where = whereAnswer.body;
    owner = where.user_id;
    outboxName_ = outboxName(host, owner);
    const kept = await openStore(outboxName_);
    outbox = openOutbox(kept || memoryStore(outboxName_));
    // Another person's unsent work on this phone: said, never shown (D7).
    await rememberWho(openStore, host, owner, where.full_name);
    held = await heldElsewhere(openStore, host, owner);
    await readOutbox();
    if (!kept) {
      warnings = [VOLATILE];
    } else if (storageMayBeCleared(userAgent)) {
      warnings = [
        "On this browser, marks that have not been sent can be deleted if this " +
          "site is not opened for seven days. Chrome on Android keeps them.",
      ];
    }
  }
  state = fromWhere(whereAnswer);
  draw();

  // Delegated from the root: every state is redrawn wholesale, so a listener
  // bound to an input would be bound to a node about to be replaced.
  root.addEventListener("click", async (event) => {
    const hit = event.target.closest("[data-action]");
    if (!hit) return;
    const action = hit.dataset.action;

    if (action === "back") {
      picked = { assessmentId: null, classGroupId: null };
      state = fromWhere({ ok: true, body: where });
      draw();
      return;
    }
    if (action === "pick-assessment") {
      picked = { ...picked, assessmentId: Number(hit.dataset.assessment) };
      if (hit.dataset.class) picked.classGroupId = Number(hit.dataset.class);
      const paper = ((where && where.assessments) || []).find((a) => a.id === picked.assessmentId);
      if (paper && paper.takes) {
        picked.classGroupId = null;
        state = { ...fromWhere({ ok: true, body: where }), paper };
        return draw();
      }
      await openSheet();
      return;
    }
    if (action === "pick-class") {
      picked = { ...picked, classGroupId: Number(hit.dataset.class) };
      await openSheet();
      return;
    }
    if (action === "fill-from-register" && state.step === "sheet" && !state.locked) {
      const answer = await fillFromRegister({
        assessmentId: picked.assessmentId,
        classGroupId: picked.classGroupId,
        fetchImpl,
      });
      await openSheet();
      if (state.step === "sheet") {
        state = { ...state, fillNote: answer.body.detail || "" };
        draw();
      }
      return;
    }
    if (action === "dismiss" && state.step === "sheet") {
      const id = Number(hit.dataset.child);
      const cell = cellOf(picked.assessmentId, id);
      const left = await change((entries) => dismissQueued(entries, cell));
      state = withOutbox(dismiss(state, id), left.filter((entry) => entry.cell === cell), { now: now() });
      draw();
      return;
    }
    // A conflict (409): the school's mark stays, or the teacher's goes over it as a
    // fresh edit. From the sheet by child, from the paper list by cell.
    if (action === "keep-theirs" || action === "use-mine") {
      const onSheet = state.step === "sheet";
      if (!onSheet && state.step !== "choose") return;
      if (onSheet && action === "use-mine" && state.locked) return;
      const id = onSheet ? Number(hit.dataset.child) : null;
      const cell = onSheet ? cellOf(picked.assessmentId, id) : hit.dataset.cell;
      if (action === "keep-theirs") {
        const left = await change((entries) => dismissQueued(entries, cell));
        if (onSheet) state = withOutbox(dismiss(state, id), left.filter((entry) => entry.cell === cell), { now: now() });
        draw();
        return;
      }
      // On the sheet the school's version is the row's, fresh from the server.
      const row = onSheet ? (state.rows || []).find((r) => r.student_membership_id === id) : null;
      const version = row ? (row.version === undefined ? null : row.version) : undefined;
      const left = await change((entries) => useMine(entries, cell, { version, now: now(), mint }));
      if (onSheet) {
        const mine = left.find((entry) => entry.cell === cell);
        if (mine) state = queued(dismiss(state, id), id, mine.value);
      }
      draw();
      await kick();
      return;
    }
    if (action === "retry" && state.step === "sheet" && !state.locked) {
      const cell = cellOf(picked.assessmentId, Number(hit.dataset.child));
      await change((entries) => release(entries, cell, { mint }));
      await kick();
    }
  });

  // **The blur is the save.** `input` would fire per keystroke — thirty
  // requests for one two-digit mark. What it does now is queue the write and
  // kick the outbox, which sends it straight away when it can. A cell left as
  // it was drawn is not a write (below); sending a kept number again is what
  // Try again is for.
  root.addEventListener("blur", async (event) => {
    const field = event.target;
    if (!field || !field.dataset || field.dataset.child === undefined) return;
    if (drawing || state.step !== "sheet" || state.locked || !outbox) return;

    const id = Number(field.dataset.child);
    const raw = String(field.value).trim();
    const version = field.dataset.version;
    // An emptied box is "" and takes the stored mark back, which is not a mark of nought.
    const value = raw === "" ? "" : Number(raw);
    // Tabbing through a cell is not a decision about it. A box left as it was
    // drawn sends nothing: queued, an unchanged mark is a write that can come
    // back hours later as a conflict the teacher never made (D2's "cry
    // wolf"), and over a kept value it would replace that value with nobody
    // having chosen to (requirement 8). A box with no mark that is left empty is such a box.
    if (value === (drawnValue(state, id) ?? "")) return;
    await change((entries) =>
      enqueue(
        entries,
        {
          assessmentId: picked.assessmentId,
          studentMembershipId: id,
          value,
          expectedVersion: version === "" ? null : Number(version),
          label: labelOf(id),
        },
        { now: now(), mint },
      ),
    );
    // Drawn as queued before it goes, so a redraw while it is on the wire —
    // the next cell's blur — shows the teacher's number and not the old one.
    state = queued(state, id, value);
    draw();
    await kick();
  }, true);

  // Whatever an earlier page load left queued goes now, if it can — after the
  // listeners, not before: a drain waits on the network, and a tap made while
  // it waited would land on a page with nothing listening for it.
  // The queue goes first, then the page asks what the server says now.
  whenOnline(async () => {
    await kick();
    await comeBack();
  });

  // Signing out discards marks on purpose, so it asks first (D8).
  guardSignOut(signOutTarget, {
    // The registers waiting here count, and go, too.
    waiting: async () => {
      let n = outbox ? (await readOutbox()).length : 0;
      for (const o of await othersOf(openStore, host, owner, outboxName_)) n += (await o.read()).length;
      return n;
    },
    clear: async () => {
      leaving = true;
      if (shelf) await shelf.clearAll();
      if (outbox) await change(() => []);
      for (const o of await othersOf(openStore, host, owner, outboxName_)) await o.write([]);
      await clearPages();
    },
    confirmFn,
  });

  await kick();

  return state;
}

if (typeof document !== "undefined") {
  const root = document.getElementById("marking");
  if (root) {
    registerWorker();
    mount(root);
  }
}
