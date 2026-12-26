/**
 * The boarding outbox: every tick that has not landed yet (`docs/transport.md`, "The
 * boarding check"; `docs/offline.md` S6 has the argument for the queue itself).
 *
 * One entry per bus, day and direction, holding only what was changed, in the order it was
 * tapped and each with the time it was tapped. Once an attempt has left the phone its body
 * is fixed and later taps wait in `next`, so a send that is repeated is the same request
 * with the same key, which the school writes once (`sync.receipts`).
 *
 * A tick has two values, so there is no conflict to answer. A pupil who is not on the list
 * any more had nothing written, and stays on the phone as a report until it is dismissed.
 */

import { HELD, STOPPED, newKey } from "../marking/outbox.js";

export { HELD, STOPPED };

/** A run that landed and still has something to say. */
export const REPORT = "report";

export const runId = (busId, day, direction) => `${busId}:${day}:${direction}`;

/** `ticks` with one more: the last word on each half of each pupil, in the order they were tapped. */
const withTick = (ticks, tick) => [...ticks.filter((t) => t.sid !== tick.sid || t.half !== tick.half), tick];

/** Queue one tap: `{busId, bus, day, direction, sid, name, half, value}`. */
export function enqueue(entries, tap, { now = Date.now(), mint = newKey } = {}) {
  const id = runId(tap.busId, tap.day, tap.direction);
  const tick = { sid: tap.sid, half: tap.half, value: tap.value, at: new Date(now).toISOString() };
  const at = entries.findIndex((entry) => entry.id === id);
  if (at === -1) {
    return [...entries, {
      id, busId: tap.busId, bus: tap.bus, day: tap.day, direction: tap.direction, names: { [tap.sid]: tap.name },
      ticks: [tick], next: null, missing: [], key: mint(), sent: false, queuedAt: now, held: null,
    }];
  }
  const entry = entries[at];
  const names = { ...entry.names, [tap.sid]: tap.name };
  if (entry.sent && !entry.held) {
    return replaceAt(entries, at, { ...entry, names, next: withTick(entry.next || [], tick) });
  }
  // A changed body is a new request, so it has a new key. Ticking again is also the answer
  // to a refusal: the whole run is sent again. A report has nothing left to send but this.
  const landed = entry.held && entry.held.kind === REPORT;
  return replaceAt(entries, at, {
    ...entry, names, ticks: landed ? [tick] : withTick(entry.ticks, tick), key: mint(), sent: false, held: null,
  });
}

export const nextToSend = (entries) => entries.find((entry) => !entry.held) || null;

export function markSent(entries, id) {
  const at = entries.findIndex((entry) => entry.id === id);
  return at === -1 || entries[at].sent ? entries : replaceAt(entries, at, { ...entries[at], sent: true });
}

/** What one answer does to the entry it answers. */
export function settle(entries, id, answer, { now = Date.now(), mint = newKey } = {}) {
  const at = entries.findIndex((entry) => entry.id === id);
  if (at === -1) return entries;
  const entry = entries[at];
  if (answer.landed) {
    const missing = [...new Set([...(entry.missing || []), ...(answer.missing || [])])];
    if (entry.next) {
      return replaceAt(entries, at, { ...entry, ticks: entry.next, next: null, missing, key: mint(), sent: false, queuedAt: now });
    }
    if (!missing.length) return without(entries, at);
    return replaceAt(entries, at, { ...entry, ticks: [], missing, held: { kind: REPORT } });
  }
  if (answer.held) {
    const ticks = (entry.next || []).reduce(withTick, entry.ticks);
    return replaceAt(entries, at, { ...entry, ticks, next: null, held: { kind: answer.held, detail: answer.detail || "" } });
  }
  return answer.toTheBack ? [...without(entries, at), entry] : entries;
}

/** Send a refused run again, deliberately: a new key. */
export function release(entries, id, { mint = newKey } = {}) {
  const at = entries.findIndex((entry) => entry.id === id && entry.held && entry.held.kind !== REPORT);
  return at === -1 ? entries : replaceAt(entries, at, { ...entries[at], held: null, sent: false, key: mint() });
}

/** The attendant is done with a refusal or a report. */
export function dismiss(entries, id) {
  const at = entries.findIndex((entry) => entry.id === id && entry.held);
  return at === -1 ? entries : without(entries, at);
}

/**
 * Who is on the bus and who is off it: the school's ticks with this phone's own over them,
 * by the school's rules (`transport.boarding`): off means they were on, and taking back
 * Boarded takes back Dropped.
 */
export function applied(ticked = [], ...waiting) {
  const now = new Map(ticked.map((t) => [t.student_membership_id, { boarded: t.boarded, dropped: t.dropped }]));
  for (const { sid, half, value } of waiting.flat().filter(Boolean)) {
    const row = { boarded: false, dropped: false, ...now.get(sid), [half]: value };
    if (half === "boarded" && !value) row.dropped = false;
    if (half === "dropped" && value) row.boarded = true;
    now.set(sid, row);
  }
  return now;
}

/** The body the route takes. */
export const bodyOf = (entry) => ({
  key: entry.key,
  day: entry.day,
  direction: entry.direction,
  ticks: entry.ticks.map((t) => ({ student_membership_id: t.sid, [t.half]: t.value, at: t.at })),
});

/**
 * Send what is queued, oldest first, under the session of the person who ticked it and
 * nobody else (D7): the same loop as the marks and the registers.
 */
export async function drain({ outbox, owner, whoIsSignedIn, send, onChange = () => {}, now = Date.now, mint = newKey }) {
  if (!nextToSend(await outbox.read())) return STOPPED.EMPTY;
  const signedIn = await whoIsSignedIn();
  if (signedIn.stop) return signedIn.stop;
  if (signedIn.userId !== owner) return STOPPED.NOT_THE_AUTHOR;
  for (;;) {
    let entry = null;
    await outbox.update((entries) => {
      entry = nextToSend(entries);
      return entry ? markSent(entries, entry.id) : entries;
    });
    if (!entry) return STOPPED.EMPTY;
    const answer = await send(entry);
    const entries = await outbox.update((current) => settle(current, entry.id, answer, { now: now(), mint }));
    onChange(entries, entry, answer);
    if (answer.stop) return answer.stop;
  }
}

const replaceAt = (entries, at, entry) => entries.map((existing, i) => (i === at ? entry : existing));
const without = (entries, at) => entries.filter((_, i) => i !== at);
