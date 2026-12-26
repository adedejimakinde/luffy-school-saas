/** A bus list as a PDF, made by a POST because printing it is recorded, handed to the browser. */

import { csrfToken } from "../web/http.js";

/** Resolves to `{ok, name}` or `{ok: false, sentence}`. */
export async function takeList(url, { fetchImpl = fetch, save = saveBlob } = {}) {
  try {
    const post = async (refresh) =>
      fetchImpl(url, {
        method: "POST", credentials: "same-origin", headers: { "X-CSRFToken": await csrfToken({ fetchImpl, refresh }) },
      });
    let response = await post(false);
    if (response.status === 403) response = await post(true);
    if (response.status !== 200) return { ok: false, sentence: "The list could not be made. Reload the page and try again." };
    const named = /filename="([^"]+)"/.exec(response.headers.get("Content-Disposition") || "");
    const name = named ? named[1] : "bus-list.pdf";
    save(await response.blob(), name);
    return { ok: true, name };
  } catch {
    return { ok: false, sentence: "The list could not be made. Check your connection and try again." };
  }
}

function saveBlob(blob, name) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 60000);
}
