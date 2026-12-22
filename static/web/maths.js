/**
 * Maths and chemistry in question text (`docs/maths.md`).
 *
 * `\( … \)` is maths in a line, `\[ … \]` on its own lines; `$` is never a delimiter. This
 * half is on every page that shows questions, so it is small: at a text's first formula it
 * fetches KaTeX and the drawing half (`maths-draw.mjs`) from the addresses the page names in
 * `<meta name="maths-assets">` (`templates/design/maths.html`), and until then, or if they
 * cannot be fetched, the text shows as typed. All of it is escaped either way.
 */

import { esc } from "./html.js";

const DELIMITER = /\\[()[\]]/;

let drawing = null;
let loading = null;

/** Draw with this from now on: `loadMaths()`, and the tests. `null` draws nothing. */
export function useDrawing(next) {
  drawing = next;
}

export const mathsReady = () => drawing !== null;

/** Whether any string in `value` (a string, a list, or an object of them) has a delimiter. */
export function anyMaths(value) {
  if (typeof value === "string") return DELIMITER.test(value);
  if (!value || typeof value !== "object") return false;
  return Object.values(value).some(anyMaths);
}

/**
 * `text` as markup: escaped, with its formulas drawn. With `lines`, a new line in the text
 * is a `<br>`. Text with no delimiter comes back exactly as `esc()` gives it.
 */
export function mathsHtml(text, { lines = false } = {}) {
  const source = String(text ?? "");
  const said = lines ? esc(source).replace(/\n/g, "<br>") : esc(source);
  if (!DELIMITER.test(source)) return said;
  if (drawing) return drawing.html(source, lines);
  if (!loading && globalThis.document) loadMaths();
  // Marked, for the drawing to take its place when it arrives.
  return `<span class="maths-wait" data-lines="${lines ? 1 : 0}" data-text="${esc(source)}">${said}</span>`;
}

/** What in `text` will show as typed, `[{ source, why }]`; known once `mathsReady()`. */
export const mathsProblems = (text) => (drawing && anyMaths(String(text ?? "")) ? drawing.problems(text) : []);

function stylesheet(doc, href) {
  return new Promise((done, fail) => {
    const link = doc.createElement("link");
    link.rel = "stylesheet";
    link.href = href;
    link.onload = () => done();
    link.onerror = () => {
      link.remove();
      fail(new Error(`${href} did not load`));
    };
    doc.head.appendChild(link);
  });
}

/**
 * Fetch what draws the maths, once, and draw what is already on the page. False on a page
 * that names no files, or when one did not arrive (it is asked for again at the next call).
 */
export function loadMaths({ doc = globalThis.document, importImpl = (url) => import(url) } = {}) {
  if (drawing) return Promise.resolve(true);
  const assets = doc?.querySelector?.('meta[name="maths-assets"]')?.dataset;
  if (!assets) return Promise.resolve(false);
  loading ||= (async () => {
    try {
      await Promise.all([stylesheet(doc, assets.css), stylesheet(doc, assets.ownCss)]);
      // In this order: the chemistry adds itself to the KaTeX the first one leaves.
      await importImpl(assets.js);
      await importImpl(assets.mhchem);
      const { drawer } = await importImpl(assets.draw);
      drawing = drawer(globalThis.katex, esc);
      drawing.upgrade(doc);
      return true;
    } catch (error) {
      console.warn(`Maths not drawn, shown as typed: ${error.message || error}`);
      loading = null;
      return false;
    }
  })();
  return loading;
}

/**
 * Before a test that must go on with no network: fetch what draws `value`'s formulas, and
 * the fonts they use. Waits at most `wait` milliseconds.
 */
export async function prepareMaths(value, { doc = globalThis.document, wait = 6000, importImpl } = {}) {
  if (!anyMaths(value)) return true;
  const work = loadMaths({ doc, importImpl }).then(async (loaded) => {
    if (loaded) await drawing.warm(value, doc);
    return loaded;
  });
  let timer;
  const late = new Promise((done) => {
    timer = setTimeout(done, wait, false);
  });
  try {
    return await Promise.race([work, late]);
  } finally {
    clearTimeout(timer);
  }
}
