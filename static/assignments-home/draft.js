/**
 * What a pupil has typed or sent up for one assignment and not yet submitted.
 *
 * In `sessionStorage`: it lives through a reload, which a phone short of memory does when
 * its camera opens, and goes when the tab is closed, so nothing is left on a shared phone.
 * Named by child, so one child's words are never offered to another.
 */

const PREFIX = "homework:";
const name = (child, post) => `${PREFIX}${child}:${post}`;

export function makeDrafts(store) {
  const safely = (act, otherwise = null) => {
    try {
      return act();
    } catch {
      return otherwise;
    }
  };
  return {
    read: (child, post) => safely(() => JSON.parse(store.getItem(name(child, post)) || "null")) || { text: "", files: [] },
    write: (child, post, draft) =>
      safely(() => (draft.text || draft.files.length
        ? store.setItem(name(child, post), JSON.stringify(draft))
        : store.removeItem(name(child, post)))),
    drop: (child, post) => safely(() => store.removeItem(name(child, post))),
    forgetAll: () =>
      safely(() => Object.keys(store).filter((key) => key.startsWith(PREFIX)).forEach((key) => store.removeItem(key))),
  };
}
