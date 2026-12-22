/**
 * The drawing half of `maths.js` (`docs/maths.md`): fetched with KaTeX, and only by a page
 * with a formula on it, so a page with none weighs no more. It imports nothing: `maths.js`
 * loads it by its address and hands it KaTeX and the site's one escape.
 *
 * **Text is never markup.** It is split at the delimiters first; every part outside them is
 * escaped, and only what is inside them goes to KaTeX, which escapes what it draws and is
 * given no trust (`trust: false`: no links, pictures, classes or ids).
 *
 * **A formula that cannot be drawn is shown as it was typed**, never blank and never a red
 * error, and said in the browser's console.
 */

/** `\\`, which is only ever a backslash or a new line of maths, and the four delimiters. */
const TOKEN = /\\\\|\\[()[\]]/g;
const CLOSES = { "\\(": "\\)", "\\[": "\\]" };
/** KaTeX draws a command it will not trust in this colour; finding it is finding a failure. */
const REFUSED = "#c00bad";
const OPTIONS = {
  throwOnError: true,
  strict: "ignore",
  trust: false,
  errorColor: REFUSED,
  maxSize: 25,
  maxExpand: 500,
  output: "htmlAndMathml",
};

/**
 * The parts of `text` in order: `{ text }` as it is, or `{ tex, display, raw }` inside a
 * pair of delimiters. A delimiter with no partner stays in the text, and the part that
 * holds it says so in `stray`.
 */
export function splitMaths(text) {
  const source = String(text ?? "");
  const parts = [];
  let plain = 0;
  let from = 0;
  let stray = "";
  const takeText = (to) => {
    if (to > plain || stray) parts.push({ text: source.slice(plain, to), ...(stray ? { stray } : {}) });
    stray = "";
  };
  while (from < source.length) {
    TOKEN.lastIndex = from;
    const open = TOKEN.exec(source);
    if (!open) break;
    from = TOKEN.lastIndex;
    if (open[0] === "\\\\") continue;
    const close = CLOSES[open[0]];
    if (!close) {
      stray = `${open[0]} with no ${open[0] === "\\)" ? "\\(" : "\\["} before it`;
      continue;
    }
    let found = TOKEN.exec(source);
    while (found && found[0] !== close) found = TOKEN.exec(source);
    if (!found) {
      stray = `${open[0]} with no ${close} after it`;
      continue;
    }
    takeText(open.index);
    from = found.index + found[0].length;
    parts.push({
      tex: source.slice(open.index + 2, found.index),
      display: open[0] === "\\[",
      raw: source.slice(open.index, from),
    });
    plain = from;
  }
  takeText(source.length);
  return parts;
}

/** What `maths.js` draws with: `{ html, problems, upgrade, warm }`. */
export function drawer(katex, esc) {
  const drawn = new Map();

  /** `{ html }`, or `{ why }` when it cannot be drawn. Each formula is drawn once and kept. */
  function draw(tex, display) {
    const key = `${display ? "D" : "I"}${tex}`;
    if (drawn.has(key)) return drawn.get(key);
    let result;
    try {
      if (!tex.trim()) throw new Error("there is nothing between the delimiters");
      const html = katex.renderToString(tex, { ...OPTIONS, displayMode: display });
      if (html.includes(REFUSED)) throw new Error("it uses a command that is not allowed here");
      result = { html: `<span class="maths${display ? " maths-display" : ""}">${html}</span>` };
    } catch (error) {
      result = { why: String(error.message || error).replace(/^KaTeX parse error: /, "") };
      console.warn(`Maths not drawn, shown as typed: ${tex} (${result.why})`);
    }
    drawn.set(key, result);
    return result;
  }

  /** `text` escaped, with its formulas drawn; with `lines`, a new line is a `<br>`. */
  function html(text, lines) {
    const said = (s) => (lines ? esc(s).replace(/\n/g, "<br>") : esc(s));
    const parts = splitMaths(text);
    return parts
      .map((part, i) => {
        if (part.tex !== undefined) return draw(part.tex, part.display).html || said(part.raw);
        // Display maths is on its own line already: the new line typed beside it adds no gap.
        let words = part.text;
        if (parts[i - 1]?.display) words = words.replace(/^\r?\n/, "");
        if (parts[i + 1]?.display) words = words.replace(/\r?\n$/, "");
        return said(words);
      })
      .join("");
  }

  /** `[{ source, why }]`: each delimiter with no partner, and each formula that cannot be drawn. */
  function problems(text) {
    const found = [];
    for (const part of splitMaths(text)) {
      if (part.stray) found.push({ source: part.text.trim(), why: part.stray });
      else if (part.tex !== undefined) {
        const { why } = draw(part.tex, part.display);
        if (why) found.push({ source: part.raw, why });
      }
    }
    return found;
  }

  /** Draw every formula under `root` that was put on the page before this arrived. */
  function upgrade(root) {
    for (const shown of root?.querySelectorAll?.(".maths-wait") || []) {
      shown.outerHTML = html(shown.dataset.text, shown.dataset.lines === "1");
    }
  }

  /**
   * Draw every formula in `value` once, out of sight, so the browser fetches just the
   * fonts they use.
   */
  async function warm(value, doc) {
    if (!doc?.body?.appendChild) return;
    const all = [];
    const collect = (inner) => {
      if (typeof inner === "string") all.push(...splitMaths(inner).filter((part) => part.tex !== undefined));
      else if (inner && typeof inner === "object") Object.values(inner).forEach(collect);
    };
    collect(value);
    const unseen = doc.createElement("div");
    unseen.className = "maths-unseen";
    unseen.setAttribute("aria-hidden", "true");
    unseen.innerHTML = all.map((part) => draw(part.tex, part.display).html || "").join(" ");
    doc.body.appendChild(unseen);
    void unseen.offsetHeight; // lays it out, which is what asks for the fonts
    await doc.fonts?.ready;
    unseen.remove();
  }

  return { html, problems, upgrade, warm };
}
