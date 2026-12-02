/**
 * What the practice keeps in the browser: the test in progress (or just finished), and
 * the counts still to send. **Nothing here is ever sent but the counts**, and they carry
 * no person: an event, a mode and the subjects (`practice/paper.py`, `count()`).
 *
 * `localStorage`, because the whole attempt is one small object written after every
 * choice, and it survives a reload or a closed tab. A browser that refuses storage
 * (private mode, storage full, cookies blocked) gets memory instead: the test still
 * runs to the end, it just does not survive a reload.
 */

/** A store over `localStorage`, or over memory where there is none or it refuses. */
export function browserStorage(win = globalThis) {
  try {
    const ls = win.localStorage;
    const probe = "cbt-practice:probe";
    ls.setItem(probe, "1");
    ls.removeItem(probe);
    return ls;
  } catch {
    return memoryStorage();
  }
}

/** `localStorage`'s three methods, in memory, for tests and for a browser that refuses. */
export function memoryStorage() {
  const kept = new Map();
  return {
    getItem: (k) => (kept.has(k) ? kept.get(k) : null),
    setItem: (k, v) => kept.set(k, String(v)),
    removeItem: (k) => kept.delete(k),
  };
}

function read(storage, key) {
  try {
    const raw = storage.getItem(key);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function write(storage, key, value) {
  try {
    storage.setItem(key, JSON.stringify(value));
    return true;
  } catch {
    return false;
  }
}

/** The kept attempt for one page (`key`), and the counts waiting to be sent. */
export function makeStore(storage, key) {
  const COUNTS = "cbt-practice:counts";
  return {
    key,
    load: () => read(storage, key),
    save: (attempt) => write(storage, key, attempt),
    clear: () => {
      try {
        storage.removeItem(key);
      } catch {
        // Nothing kept, or nothing to clear.
      }
    },
    counts: () => read(storage, COUNTS) || [],
    keepCounts: (list) => (list.length ? write(storage, COUNTS, list) : (() => {
      try {
        storage.removeItem(COUNTS);
      } catch {
        // Nothing kept.
      }
      return true;
    })()),
  };
}
