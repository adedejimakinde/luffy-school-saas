/** `/shared/family/`: the files a school has shared with a parent, newest first. */

import { fetchReceived } from "../shared/api.js";
import { joined, markOpened, receivedList, refused } from "../shared/received.js";

export function htmlFor(state, { portal = "" } = {}) {
  if (state.step !== "received") return refused(state.step, { portal, family: true });
  return [
    '<section data-state="received"><h1>Files from the school</h1>',
    '<p><a href="/cards/">Back to report cards</a></p>',
    receivedList(state.received, { family: true }),
    "</section>",
  ].join("");
}

export async function mount(root, { fetchImpl = fetch } = {}) {
  const portal = root.dataset.portal || "";
  const first = await fetchReceived({ fetchImpl });
  let state = first.ok ? { step: "received", received: first.body } : { step: first.refusal || "broken" };
  const draw = () => {
    root.innerHTML = htmlFor(state, { portal });
  };
  draw();
  root.addEventListener("click", async (event) => {
    const link = event.target.closest("[data-open]");
    if (link) {
      state = { ...state, received: markOpened(state.received, link.dataset.open) };
      setTimeout(draw, 0);
    } else if (event.target.closest('[data-action="older-received"]')) {
      const next = await fetchReceived({ offset: state.received.shares.length, fetchImpl });
      state = next.ok ? { ...state, received: joined(state.received, next.body) } : { step: next.refusal || "broken" };
      draw();
    }
  });
  return state;
}

if (typeof document !== "undefined") {
  const root = document.getElementById("family-files");
  if (root) mount(root);
}
