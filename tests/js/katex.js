/**
 * The KaTeX the site serves (`static/katex/`), for the tests: its build sets `katex` on the
 * global object, as it does in the browser.
 */

import { esc } from "../../static/web/html.js";
import { drawer } from "../../static/web/maths-draw.mjs";

globalThis.self = globalThis;
await import("../../static/katex/katex.min.mjs");
await import("../../static/katex/mhchem.min.mjs");

/** A fresh drawing half, as `maths.js` makes it once it has fetched these. */
export const drawing = () => drawer(globalThis.katex, esc);
