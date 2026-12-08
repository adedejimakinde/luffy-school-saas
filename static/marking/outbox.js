/**
 * The marks outbox: every mark the teacher entered that has not landed yet.
 * `docs/offline.md` S3 (D1, D2, D3, D6, D7) has the argument; the rules are:
 *
 * - An entry is the request the page would have sent (cell, value, `expected_version`). A value
 *   of "" is an emptied box: the mark is to be taken back. Nothing here judges a mark.
 * - One entry per cell (D2): typing 15 then 17 before anything is sent is one write of 17
 *   claiming the version first shown. Once an attempt has left, its body is fixed (D3) and a
 *   later value waits in `next`. Every attempt carries a key; a changed body gets a new one.
 * - Some answers are final (D6): 423, 422 and 403 hold the entry, and so does a 409 (D5). The
 *   teacher's value stays on the phone and on screen until they dismiss it. A failed
 *   connection, a 5xx or a lapsed session waits. A held 409 is never sent again: the
 *   teacher keeps the school's value (`dismiss()`) or sends theirs as a fresh edit over
 *   it (`useMine()`), from the sheet or from the paper list (`conflictsOf()`).
 * - An outbox belongs to one person at one school host (`outboxName()`, D7, D8), and `drain()`
 *   sends it only while that person is signed in.
 */

/** Held entries, by the answer that stopped them. */
export const HELD = {
  /** 409: somebody else's mark is there now (D5). */
  CONFLICT: "conflict",
  /** 423: the sheet left draft. Sending again cannot reopen it. */
  LOCKED: "locked",
  /** 422: the number is the problem. The teacher can retype it. */
  INVALID: "invalid",
  /** 403: this account can no longer enter marks here. */
  FORBIDDEN: "forbidden",
  /**
   * Any other refusal from the server — a 404 for a pupil who left, say.
   * Not one D6 names, and final for D6's reason: it would say the same again.
   */
  REFUSED: "refused",
};

/** Why a `drain()` stopped. */
export const STOPPED = {
  /** Nothing left that may be sent. Held entries do not count. */
  EMPTY: "empty",
  /** The connection failed, or the server did not answer: send again later. */
  OFFLINE: "offline",
  /** The session lapsed. Sending waits until the teacher signs in again. */
  SESSION: "session",
  /** Somebody other than the outbox's owner is signed in here (D7). */
  NOT_THE_AUTHOR: "not-the-author",
  /**
   * Whoever is signed in here cannot enter marks at this school now. The
   * server does not say who they are, so the queue is left as it is: it may
   * be the owner with a changed role, or somebody else on a shared phone.
   */
  NOT_A_MARKER: "not-a-marker",
};

/**
 * How long a write may wait before it is flagged: OPEN-3, decided in review as
 * seven days, flagged and **not** deleted. Deleting a mark the teacher entered
 * is the silent loss offline mode exists to prevent.
 */
export const FLAG_AFTER_MS = 7 * 24 * 60 * 60 * 1000;

/**
 * Whose outbox, at which school. The host is in the name because the host is
 * what picks the school's schema: a user id alone is the same person at two
 * schools, and would send St Mary's marks to Grace.
 */
export function outboxName(host, userId) {
  return `${host} ${userId}`;
}

/** The one entry a cell can have (D2). */
export function cellOf(assessmentId, studentMembershipId) {
  return `${assessmentId}:${studentMembershipId}`;
}

/**
 * A fresh key for a write whose body is now settled: a version 4 UUID.
 *
 * `randomUUID()` exists only in a secure context — HTTPS, or localhost — and a
 * page served over plain HTTP would throw here, inside the blur, and the mark
 * would never be queued. `getRandomValues()` exists everywhere, so the same
 * UUID is built from it when it must be.
 */
export function newKey(source = globalThis.crypto) {
  if (typeof source.randomUUID === "function") return source.randomUUID();
  const bytes = source.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

/**
 * Queue what the teacher typed into a cell. Returns the new entry list.
 *
 * - **Nothing queued for the cell:** a new entry, claiming the version the
 *   cell was drawn with.
 * - **Queued, not yet sent:** the value is replaced and the *original* version
 *   kept (D2). New key, because the body changed and the old key never left.
 * - **Sent, answer not yet known:** the attempt is left exactly as it went, and
 *   the value waits in `next`. Typing back the value already in flight is not
 *   a second decision, and clears `next`.
 * - **Held:** the teacher typing again *is* their answer to the hold — over a
 *   conflict, a deliberate overwrite of the mark now shown; over a refused
 *   number, the corrected one. A new write, with the version the cell now has.
 */
export function enqueue(
  entries,
  { assessmentId, studentMembershipId, value, expectedVersion, label = null },
  { now = Date.now(), mint = newKey } = {},
) {
  const cell = cellOf(assessmentId, studentMembershipId);
  const fresh = () => ({
    cell,
    assessmentId,
    studentMembershipId,
    value,
    expectedVersion,
    // The child and the paper, as the sheet named them, so a conflict can be shown
    // away from the sheet (`conflictsOf()`). Kept on this phone only; never sent.
    label,
    key: mint(),
    sent: false,
    next: null,
    queuedAt: now,
    held: null,
  });

  const at = entries.findIndex((entry) => entry.cell === cell);
  if (at === -1) return [...entries, fresh()];

  const entry = entries[at];
  if (entry.held) return [...without(entries, at), fresh()];
  if (!entry.sent) {
    if (entry.value === value) return entries;
    return replaceAt(entries, at, { ...entry, value, key: mint() });
  }
  return replaceAt(entries, at, { ...entry, next: value === entry.value ? null : value });
}

/** The next entry to send, oldest first. Held entries are never sent again. */
export function nextToSend(entries) {
  return entries.find((entry) => !entry.held) || null;
}

/** Mark an entry's attempt as having left the device: its body is now fixed. */
export function markSent(entries, cell) {
  const at = entries.findIndex((entry) => entry.cell === cell);
  if (at === -1 || entries[at].sent) return entries;
  return replaceAt(entries, at, { ...entries[at], sent: true });
}

/**
 * What one answer does to the entry it answers. Returns the new entry list.
 *
 * `answer` is `sendQueued()`'s: `{landed, cell}`, `{held, detail, current}`, or
 * `{stop}`.
 *
 * - **Landed:** the entry goes — unless the teacher typed again while it was
 *   in flight, in which case that value becomes a new write claiming the
 *   version this one produced.
 * - **Held:** kept, not sent again. The value kept is the teacher's latest:
 *   what they typed after the attempt left would meet the same conflict, lock
 *   or refusal of authority. A 422 is the exception — it judged only the number
 *   that was sent, so a later number is a new write and is sent.
 * - **Stop:** unchanged, key and all, to be sent again as it is — at the back
 *   of the queue when the answer was a server error, so that one write the
 *   server fails every time cannot keep every other write from going.
 */
export function settle(entries, cell, answer, { now = Date.now(), mint = newKey } = {}) {
  const at = entries.findIndex((entry) => entry.cell === cell);
  if (at === -1) return entries;
  const entry = entries[at];
  const typedSince = entry.next !== null && entry.next !== undefined;

  if (answer.landed) {
    if (!typedSince) return without(entries, at);
    return replaceAt(entries, at, {
      ...entry,
      value: entry.next,
      next: null,
      expectedVersion: answer.cell.version,
      key: mint(),
      sent: false,
      queuedAt: now,
    });
  }
  if (answer.held) {
    if (answer.held === HELD.INVALID && typedSince) {
      return replaceAt(entries, at, {
        ...entry,
        value: entry.next,
        next: null,
        key: mint(),
        sent: false,
      });
    }
    return replaceAt(entries, at, {
      ...entry,
      value: typedSince ? entry.next : entry.value,
      next: null,
      held: {
        kind: answer.held,
        detail: answer.detail || "",
        current: answer.current === undefined ? null : answer.current,
      },
    });
  }
  if (answer.toTheBack) return [...without(entries, at), entry];
  return entries;
}

/**
 * The teacher sends a held value again, deliberately: after a send-back reopened
 * a locked sheet, say (D6). It goes as it was queued — the same value, and the
 * version the teacher was first shown — so a mark somebody changed meanwhile is
 * still a conflict rather than overwritten. New key: the last attempt had an
 * answer, so this one is a new write.
 */
export function release(entries, cell, { mint = newKey } = {}) {
  const at = entries.findIndex((entry) => entry.cell === cell && entry.held);
  if (at === -1) return entries;
  return replaceAt(entries, at, { ...entries[at], held: null, sent: false, key: mint() });
}

/**
 * A conflict (409) the teacher answers with **their** value: a fresh edit of the value
 * they kept, claiming the version the school's mark has now, so it lands unless
 * somebody changes the mark again first. New key, never the refused write resent
 * (`docs/offline.md` D5). `version` is the school's version as the sheet shows it now;
 * without it, the one the 409 named. Anything but a held conflict is left alone.
 */
export function useMine(entries, cell, { version, now = Date.now(), mint = newKey } = {}) {
  const at = entries.findIndex((entry) => entry.cell === cell && entry.held && entry.held.kind === HELD.CONFLICT);
  if (at === -1) return entries;
  const entry = entries[at];
  const current = entry.held.current;
  const claimed = version !== undefined ? version : current ? current.version : null;
  return [
    ...without(entries, at),
    { ...entry, expectedVersion: claimed, held: null, sent: false, next: null, key: mint(), queuedAt: now },
  ];
}

/**
 * Every conflict held on this phone: the child, the paper, the teacher's value and the
 * school's, for the paper list to show (follow-up to #380). `papers` names a paper by
 * id where an entry kept no label.
 */
export function conflictsOf(entries, papers = {}) {
  return entries
    .filter((entry) => entry.held && entry.held.kind === HELD.CONFLICT)
    .map((entry) => {
      const label = entry.label || {};
      const current = entry.held.current;
      return {
        cell: entry.cell,
        child: label.child || "",
        paper: label.paper || papers[entry.assessmentId] || "",
        yours: entry.value,
        theirs: current ? current.value : null,
      };
    });
}

/** The teacher is done with a held value: forget it. Only they can decide that. */
export function dismiss(entries, cell) {
  const at = entries.findIndex((entry) => entry.cell === cell && entry.held);
  return at === -1 ? entries : without(entries, at);
}

/** Has this entry been on the device for longer than OPEN-3's seven days? */
export function isOverdue(entry, now = Date.now()) {
  return now - entry.queuedAt > FLAG_AFTER_MS;
}

/**
 * How long to wait before sending again after the connection failed: doubling
 * from two seconds, never more than a minute. A phone that retried at once
 * would spend its battery on a dead network; one that gave up would need the
 * teacher to remember.
 */
export function retryDelay(failures) {
  return Math.min(60_000, 2_000 * 2 ** Math.max(0, failures - 1));
}

/**
 * One queue, serialised: every change is a read, a pure function, and a write,
 * and no two overlap. The page queues a blur while a drain is waiting on the
 * network; without this, the drain's write of its answer could land on top of
 * the blur's, and the mark typed in between would be gone.
 */
export function openOutbox(store) {
  let last = Promise.resolve();
  const update = (change) => {
    const run = last.then(async () => {
      const before = await store.read();
      const after = change(before);
      if (after !== before) await store.write(after);
      return after;
    });
    last = run.catch(() => {});
    return run;
  };
  return { read: () => update((entries) => entries), update };
}

/**
 * Send what is queued, oldest first, until nothing is left or an answer says
 * stop. Resolves to one of `STOPPED`.
 *
 * **Who is signed in is asked first, every time** (D7, requirement 5). The
 * outbox is sent only under the session of the person who queued it. A shared
 * phone, or a second tab signed in as somebody else, sends nothing, and the
 * queue is left as it is for its owner.
 *
 * An entry is marked sent **before** it goes, and stored: if the page dies
 * with the request on the wire, the next drain knows the body is fixed and
 * sends it again with the same key.
 */
export async function drain({
  outbox,
  owner,
  whoIsSignedIn,
  send,
  onChange = () => {},
  now = Date.now,
  mint = newKey,
}) {
  // Nothing to send is nothing to ask: a page load with an empty outbox costs
  // no request.
  if (!nextToSend(await outbox.read())) return STOPPED.EMPTY;

  let signedIn;
  try {
    signedIn = await whoIsSignedIn();
  } catch {
    return STOPPED.OFFLINE;
  }
  if (signedIn.stop) return signedIn.stop;
  if (signedIn.userId !== owner) return STOPPED.NOT_THE_AUTHOR;

  for (;;) {
    // Picked and marked in one update: a blur between the two could change the
    // body and the key, and the body sent would not be the body marked.
    let entry = null;
    await outbox.update((entries) => {
      entry = nextToSend(entries);
      return entry ? markSent(entries, entry.cell) : entries;
    });
    if (!entry) return STOPPED.EMPTY;

    const answer = await send(entry);
    const entries = await outbox.update((current) =>
      settle(current, entry.cell, answer, { now: now(), mint }),
    );
    onChange(entries, entry, answer);
    if (answer.stop) return answer.stop;
  }
}

function replaceAt(entries, at, entry) {
  return entries.map((existing, i) => (i === at ? entry : existing));
}

function without(entries, at) {
  return entries.filter((_, i) => i !== at);
}
