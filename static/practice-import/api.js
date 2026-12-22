/**
 * The practice import's half that talks to the server (`practice/staging.py`).
 *
 * **A file is read once, the moment it is chosen** (`file.arrayBuffer()`), and only that
 * copy in memory is ever sent. A phone that moves or changes the file afterwards cannot
 * break the import, which is what failed with ERR_UPLOAD_FILE_CHANGED when a form read
 * the file again on submit.
 *
 * **Sent in pieces** of the size the page is told (`setup.chunk`), each its own request,
 * so the bar moves as pieces arrive and a lost piece is sent again alone. A piece that
 * fails for the network or the server is retried by itself up to three times, waiting a
 * little longer each time; then the upload stops where it was, and Retry carries on from
 * that piece. A refusal (a file too big, the wrong kind) is not retried: it would only be
 * refused again.
 */

/** How long to wait before each automatic retry of a piece: three retries. */
export const RETRY_WAITS = [1000, 2500, 5000];

const PICTURE = /\.(png|jpe?g|webp|svg)$/i;

/** The CSRF token the page carries (`{% csrf_token %}`). */
export function csrfToken(doc = globalThis.document) {
  const field = doc && doc.querySelector('input[name="csrfmiddlewaretoken"]');
  return field ? field.value : "";
}

/** A random id for one upload, made here so a piece sent twice is kept once. */
export function uploadId(cryptoImpl = globalThis.crypto) {
  if (cryptoImpl && typeof cryptoImpl.randomUUID === "function") return cryptoImpl.randomUUID();
  const bytes = new Uint8Array(16);
  cryptoImpl.getRandomValues(bytes);
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

/** The file's SHA-256 in hex, or "" where the browser does not offer it (a page not on https). */
export async function sha256Hex(buffer, cryptoImpl = globalThis.crypto) {
  if (!cryptoImpl || !cryptoImpl.subtle) return "";
  try {
    const digest = await cryptoImpl.subtle.digest("SHA-256", buffer);
    return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
  } catch {
    return "";
  }
}

export function sizeWords(bytes) {
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${Math.max(1, Math.ceil(bytes / 1024)).toLocaleString("en-GB")} KB`;
}

function mb(bytes) {
  return `${Math.round(bytes / (1024 * 1024))} MB`;
}

function kb(bytes) {
  return `${Math.round(bytes / 1024)} KB`;
}

/** "csv", "zip" or "" from the file's name. */
export function kindOf(name) {
  const lower = String(name || "").toLowerCase();
  if (lower.endsWith(".csv")) return "csv";
  if (lower.endsWith(".zip")) return "zip";
  return "";
}

/**
 * What a zip holds, from its central directory: `[{name, size, dir}]`, sizes unpacked.
 * `null` when it cannot be read this way (not a zip, or a zip64): the server checks it then.
 */
export function zipEntries(buffer) {
  const view = new DataView(buffer);
  const length = buffer.byteLength;
  let end = -1;
  for (let i = length - 22; i >= Math.max(0, length - 22 - 65535); i -= 1) {
    if (view.getUint32(i, true) === 0x06054b50) {
      end = i;
      break;
    }
  }
  if (end < 0) return null;
  const count = view.getUint16(end + 10, true);
  let at = view.getUint32(end + 16, true);
  if (count === 0xffff || at === 0xffffffff) return null;
  const decoder = new TextDecoder();
  const entries = [];
  for (let n = 0; n < count; n += 1) {
    if (at + 46 > length || view.getUint32(at, true) !== 0x02014b50) return null;
    const size = view.getUint32(at + 24, true);
    const nameLength = view.getUint16(at + 28, true);
    const extra = view.getUint16(at + 30, true);
    const comment = view.getUint16(at + 32, true);
    const name = decoder.decode(new Uint8Array(buffer, at + 46, nameLength));
    entries.push({ name, size, dir: name.endsWith("/") });
    at += 46 + nameLength + extra + comment;
  }
  return entries;
}

/** Why a file cannot be sent, by its name and size alone, or "". Checked before it is read. */
export function sizeProblem(name, size, limits) {
  const kind = kindOf(name);
  if (!kind) return `${name} is not a CSV file or a zip. Choose a .csv file of questions or a .zip of pictures.`;
  if (size <= 0) return `${name} is empty.`;
  const limit = kind === "csv" ? limits.csv : limits.zip;
  if (size > limit) {
    const what = kind === "csv" ? "A CSV file" : "A zip";
    return `${name} is ${sizeWords(size)}. ${what} may be at most ${mb(limit)}. Split it into smaller files.`;
  }
  return "";
}

/** Why a zip, read, cannot be sent: a picture in it over the limit. "" when none is. */
export function zipProblem(name, buffer, limits) {
  const entries = zipEntries(buffer);
  if (!entries) return "";
  const big = entries.filter((e) => !e.dir && PICTURE.test(e.name) && e.size > limits.picture);
  if (!big.length) return "";
  const listed = big.slice(0, 5).map((e) => `${e.name} (${sizeWords(e.size)})`).join(", ");
  const more = big.length > 5 ? `, and ${big.length - 5} more` : "";
  return `In ${name}, each picture may be at most ${kb(limits.picture)}: ${listed}${more}. Save them smaller, zip them again and add the zip.`;
}

/** Give a form's file field an in-memory copy of its file (`practice-change/app.js`). Resolves to false when the file cannot be read. */
export async function hold(input, { Transfer = globalThis.DataTransfer, Copy = globalThis.File } = {}) {
  const file = input.files && input.files[0];
  if (!file) return true;
  let buffer;
  try {
    buffer = await file.arrayBuffer();
  } catch {
    input.value = "";
    return false;
  }
  try {
    const transfer = new Transfer();
    transfer.items.add(new Copy([buffer], file.name, { type: file.type }));
    input.files = transfer.files;
  } catch {
    // No DataTransfer here: the field keeps the file as it was chosen.
  }
  return true;
}

/** Whether a failed request is worth sending again: the network, a busy or broken server. */
export function retryable(status) {
  return status === 0 || status === 408 || status === 429 || status >= 500;
}

async function answer(response) {
  let body = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }
  return { status: response.status, body };
}

/** A JSON call: `{status, body}`, with status 0 when the network failed. */
export async function call(url, { method = "GET", body, token = "", fetchImpl = fetch } = {}) {
  const headers = { Accept: "application/json" };
  if (method !== "GET") {
    headers["X-CSRFToken"] = token;
    headers["Content-Type"] = "application/json";
  }
  try {
    const response = await fetchImpl(url, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      credentials: "same-origin",
    });
    return await answer(response);
  } catch {
    return { status: 0, body: null };
  }
}

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/**
 * Send one file, read, piece by piece from `from`. Resolves, never rejects:
 * `{ok: true, body}` with the last piece's answer, or
 * `{ok: false, next, status, detail, retry}` where `next` is the piece to carry on from.
 */
export async function upload({
  buffer, name, id, url, token, chunk, from = 0, digest = "",
  onProgress = () => {}, fetchImpl = fetch, sleep = wait, waits = RETRY_WAITS,
}) {
  const size = buffer.byteLength;
  const count = Math.max(1, Math.ceil(size / chunk));
  for (let index = from; index < count; index += 1) {
    const start = index * chunk;
    const piece = buffer.slice(start, Math.min(size, start + chunk));
    const headers = {
      "Content-Type": "application/octet-stream",
      Accept: "application/json",
      "X-CSRFToken": token,
      "X-Upload-Id": id,
      "X-File-Name": encodeURIComponent(name),
      "X-File-Size": String(size),
      "X-Chunk-Index": String(index),
      "X-Chunk-Count": String(count),
    };
    if (digest && index === count - 1) headers["X-File-Sha256"] = digest;
    let result = null;
    for (let attempt = 0; attempt <= waits.length; attempt += 1) {
      if (attempt) await sleep(waits[attempt - 1]);
      try {
        result = await answer(await fetchImpl(url, { method: "POST", headers, body: piece, credentials: "same-origin" }));
      } catch {
        result = { status: 0, body: null };
      }
      if (result.status === 200 || !retryable(result.status)) break;
    }
    if (result.status !== 200) {
      const detail = (result.body && result.body.detail) || (result.status === 0
        ? "The connection dropped while sending the file."
        : "The server could not take the file just now.");
      return { ok: false, next: index, status: result.status, detail, retry: retryable(result.status) };
    }
    onProgress(Math.min(size, start + chunk) / size);
    if (index === count - 1) return { ok: true, body: result.body };
  }
  return { ok: false, next: from, status: 0, detail: "Nothing was sent.", retry: true };
}
