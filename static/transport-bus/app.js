/**
 * The attendant's page: today's list for their bus, both ways, and Boarded and Dropped.
 *
 * Opens with no signal from the copy the phone kept, and every tap goes to this person's
 * outbox for this school and is sent from there: the register's way (`docs/offline.md`).
 * The list of names, the ticks and the registers are the school's; what is worked out here
 * is only who is marked present and not on the bus.
 */

import { csrfToken } from "../web/http.js";
import { openOutbox, retryDelay } from "../marking/outbox.js";
import { takeList } from "../transport/file.js";
import { forgetPages, guardSignOut, registerWorker } from "../web/offline.js";
import { indexedDbSnapshots, liveOrCopy } from "../web/snapshots.js";
import { heldElsewhere, indexedDbStore, memoryStore, othersOf, outboxesOf, rememberWho } from "../web/store.js";
import { REFUSAL, busUrl, busesUrl, printUrl, read, send, whoIsSignedIn } from "./api.js";
import { STOPPED, applied, dismiss, drain, enqueue, release } from "./outbox.js";
import * as states from "./states.js";

const WAYS = ["morning", "afternoon"];

/** Today in the school's zone, as `YYYY-MM-DD`. */
export const dayIn = (timeZone, now) =>
  new Intl.DateTimeFormat("en-GB", { timeZone, year: "numeric", month: "2-digit", day: "2-digit" })
    .format(now).split("/").reverse().join("-");

/** Before noon the morning run is the one in hand. */
export const wayAt = (timeZone, now) =>
  Number(new Intl.DateTimeFormat("en-GB", { timeZone, hour: "2-digit", hourCycle: "h23" }).format(now)) < 12 ? "morning" : "afternoon";

/**
 * A copy from an earlier day, as today's list would open: the same names, with nobody
 * ticked and no register known. The school answers for anybody who has moved since.
 */
export function onlyTheNames(today, day) {
  if (today.day === day) return today;
  const fresh = (run) => ({ list: { ...run.list, day }, ticked: [] });
  return { ...today, day, morning: fresh(today.morning), afternoon: fresh(today.afternoon), present: [], absent: [] };
}

/** `today` with a run that landed folded in, so the next draw and the kept copy both show it. */
export function withLanded(today, entry) {
  if (today.bus_id !== entry.busId || today.day !== entry.day) return today;
  const ticked = [...applied(today[entry.direction].ticked, entry.ticks)].map(([sid, row]) => ({ student_membership_id: sid, ...row }));
  return { ...today, [entry.direction]: { ...today[entry.direction], ticked } };
}

export async function mount(
  root,
  {
    fetchImpl = fetch,
    clock = () => new Date(),
    host = root.dataset.host || (typeof location !== "undefined" ? location.host : ""),
    search = "",
    openSnapshots = indexedDbSnapshots,
    openStore = indexedDbStore,
    whenOnline = (run) => window.addEventListener("online", run),
    schedule = (run, ms) => setTimeout(run, ms),
    signOutTarget = typeof document !== "undefined" ? document : null,
    confirmFn = (text) => window.confirm(text),
    clearPages = forgetPages,
    take = takeList,
    mint,
  } = {},
) {
  const portal = root.dataset.portal || "";
  const timeZone = root.dataset.timeZone || "Africa/Lagos";
  let state = { step: REFUSAL.WRONG_HOST };
  let owner = null;
  let several = false;
  let outbox = null;
  let outboxName = null;
  let entries = [];
  let held = [];
  let notTheAuthor = false;
  let leaving = false;
  let draining = null;
  let again = false;
  let failures = 0;
  let retrying = false;
  let freshToken = false;

  const draw = () => {
    const about = { portal, timeZone, now: clock(), entries, held, notTheAuthor };
    root.innerHTML = state.step === "choose" ? states.choose(state, about)
      : state.step === "run" ? states.run(state, about) : states.refusal(state.step, about);
  };
  if (root.dataset.onSchool !== "yes") {
    draw();
    return state;
  }
  const shelf = await openSnapshots();
  const copyName = (busId) => `transport-bus:${busId}`;
  const seen = (name, answer) =>
    liveOrCopy({ shelf, host, userId: owner, name, answer, at: clock().toISOString(), keeping: !leaving });

  /** Send what is waiting, one drain at a time; try again with backoff after a lost connection. */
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
          try {
            await csrfToken({ fetchImpl, refresh: true });
            freshToken = false;
          } catch {
            // Still no connection; the drain says so.
          }
        }
        stopped = await drain({
          outbox, owner, mint, now: () => clock().getTime(),
          whoIsSignedIn: () => whoIsSignedIn({ fetchImpl }),
          send: (entry) => send(entry, { fetchImpl }),
          onChange: (_, entry, answer) => {
            if (answer.landed && state.step === "run") {
              state = { ...state, today: withLanded(state.today, entry) };
              if (shelf && !leaving && !state.asOf) {
                shelf.keep(host, owner, copyName(state.today.bus_id), state.today, clock().toISOString()).catch(() => {});
              }
            }
          },
        });
      } while (again && stopped === STOPPED.EMPTY);
      return stopped;
    })().catch((error) => {
      console.error("The boarding outbox could not be kept.", error);
      return null;
    });
    return draining.then(async (stopped) => {
      draining = null;
      entries = await outbox.read();
      notTheAuthor = stopped === STOPPED.NOT_THE_AUTHOR;
      if (stopped === STOPPED.OFFLINE || stopped === STOPPED.SESSION) freshToken = true;
      if (stopped === STOPPED.SESSION) state = { ...state, problem: "Your session has ended. Sign in again to send your ticks. They are kept on this phone." };
      if (stopped !== STOPPED.OFFLINE) failures = 0;
      else if (!retrying) {
        failures += 1;
        retrying = true;
        schedule(() => {
          retrying = false;
          return kick();
        }, retryDelay(failures));
      }
      draw();
      return stopped;
    });
  };

  const openBus = async (busId, { direction = wayAt(timeZone, clock()), note = "" } = {}) => {
    const answer = await seen(copyName(busId), await read(busUrl(busId), { fetchImpl }));
    state = answer.ok
      ? { step: "run", several, direction, note, asOf: answer.asOf || null, seenAt: clock().toISOString(),
          today: answer.asOf ? onlyTheNames(answer.body, dayIn(timeZone, clock())) : answer.body }
      : { step: answer.refusal };
    draw();
  };

  const load = async () => {
    const live = await read(busesUrl(), { fetchImpl });
    const answer = await liveOrCopy({
      shelf, host, userId: null, name: "transport-buses", answer: live, at: clock().toISOString(), keeping: !leaving,
    });
    if (!answer.ok) {
      state = { step: answer.refusal };
      return draw();
    }
    owner = answer.body.user_id;
    if (!outbox) {
      outboxName = outboxesOf(host, owner)[2];
      outbox = openOutbox((await openStore(outboxName)) || memoryStore(outboxName));
      entries = await outbox.read();
      await rememberWho(openStore, host, owner, answer.body.full_name);
      held = await heldElsewhere(openStore, host, owner);
    }
    const { buses } = answer.body;
    several = buses.length > 1;
    const asked = Number(new URLSearchParams(search).get("bus"));
    const one = buses.length === 1 ? buses[0] : buses.find((b) => b.id === asked);
    if (one) return openBus(one.id);
    state = { step: "choose", buses, asOf: answer.asOf || null };
    return draw();
  };

  await load();

  whenOnline(async () => {
    await kick();
    if (state.step === "run" && state.asOf) await openBus(state.today.bus_id, { direction: state.direction });
    else if (state.step === "choose" && state.asOf) await load();
  });

  // Signing out deletes what waits on the phone, this page's and the others', so it asks first.
  guardSignOut(signOutTarget, {
    waiting: async () => {
      let count = outbox ? (await outbox.read()).length : 0;
      for (const other of await othersOf(openStore, host, owner, outboxName)) count += (await other.read()).length;
      return count;
    },
    clear: async () => {
      leaving = true;
      if (shelf) await shelf.clearAll();
      if (outbox) await outbox.update(() => []);
      for (const other of await othersOf(openStore, host, owner, outboxName)) await other.write([]);
      await clearPages();
    },
    confirmFn,
  });

  const change = async (update) => {
    entries = await outbox.update(update);
    draw();
  };

  root.addEventListener("click", async (event) => {
    const hit = event.target.closest("[data-action]");
    if (!hit) return null;
    const { action, entry: id } = hit.dataset;
    if (action === "open") return openBus(Number(hit.dataset.bus));
    if (action === "back") return load();
    if (id && action === "retry") {
      await change((list) => release(list, id, { mint }));
      return kick();
    }
    if (id && (action === "dismiss" || action === "discard")) return change((list) => dismiss(list, id));
    if (state.step !== "run") return null;
    const { today, direction } = state;
    if (action === "way" && WAYS.includes(hit.dataset.way)) {
      state = { ...state, direction: hit.dataset.way, note: "", problem: "" };
      return draw();
    }
    if (action === "refresh") {
      await kick();
      return openBus(today.bus_id, { direction });
    }
    if (action === "print") {
      hit.disabled = true;
      const made = await take(printUrl(today.bus_id, direction, today.day), { fetchImpl });
      state = { ...state, note: made.ok ? `Saved ${made.name}. Who printed it and when is recorded.` : "", problem: made.ok ? "" : made.sentence };
      return draw();
    }
    if (action !== "tick" || !today.may_tick) return null;
    // Left open overnight: a tick is for the day on the screen, so the screen is brought up to date first.
    if (today.day !== dayIn(timeZone, clock())) {
      return openBus(today.bus_id, { note: "This is today's list now. The page was open from an earlier day, so tick again." });
    }
    const [sid, half] = [Number(hit.dataset.child), hit.dataset.half];
    state = { ...state, note: "", problem: "" };
    await change((list) => enqueue(list, {
      busId: today.bus_id, bus: today.bus, day: today.day, direction, sid, half,
      name: hit.dataset.name, value: hit.dataset.value === "yes",
    }, { now: clock().getTime(), mint }));
    return kick();
  });

  await kick();
  return state;
}

if (typeof document !== "undefined") {
  const root = document.getElementById("transport-bus");
  if (root) {
    registerWorker();
    mount(root, { search: window.location.search });
  }
}
