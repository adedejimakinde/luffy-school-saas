/**
 * Maths and chemistry in question text (`static/web/maths.js`, `docs/maths.md`), drawn by
 * the KaTeX the site serves: fractions, powers, roots and `\ce{}`; a formula that cannot be
 * drawn shown as typed; a `$` left alone; and the text around a formula, and inside it,
 * never markup.
 */

import { test } from "node:test";
import assert from "node:assert/strict";

import { esc } from "../../static/web/html.js";
import { anyMaths, loadMaths, mathsHtml, mathsProblems, mathsReady, useDrawing } from "../../static/web/maths.js";
import { splitMaths } from "../../static/web/maths-draw.mjs";
import { drawing } from "./katex.js";

/** Draw with KaTeX, keeping the console's warnings. */
function watching(run) {
  useDrawing(drawing());
  const warned = [];
  const { warn } = console;
  console.warn = (words) => warned.push(words);
  try {
    return { html: run(), warned };
  } finally {
    console.warn = warn;
  }
}

const draw = (text, more) => watching(() => mathsHtml(text, more));

/** What is read aloud of a drawn formula: its MathML. */
const mathml = (html) => html.match(/<math[\s\S]*?<\/math>/)?.[0] || "";

test("fractions, powers and roots are drawn, with MathML for a screen reader", () => {
  const fraction = draw("\\(\\frac{3}{4}\\)").html;
  assert.match(fraction, /^<span class="maths"><span class="katex">/);
  assert.match(mathml(fraction), /<mfrac><mn>3<\/mn><mn>4<\/mn><\/mfrac>/);
  assert.match(mathml(draw("\\(10^{3}\\)").html), /<msup><mn>10<\/mn><mn>3<\/mn><\/msup>/);
  assert.match(mathml(draw("\\(v_0 = \\sqrt{2gh}\\)").html), /<msqrt>/);
  assert.match(mathml(draw("\\(\\sqrt[3]{27}\\)").html), /<mroot>/);
});

test("chemistry is \\ce{} inside \\( \\)", () => {
  const { html, warned } = draw("Balance \\(\\ce{2H2 + O2 -> 2H2O}\\).");
  assert.deepEqual(warned, []);
  assert.match(html, /^Balance <span class="maths">/);
  assert.match(mathml(html), /<msub>/);
  assert.ok(mathml(html).includes("→"), "the arrow");
});

test("display maths is on its own, with no blank line beside it", () => {
  const { html } = draw("Use\n\\[s = ut + \\frac{1}{2}at^2\\]\nto find s.", { lines: true });
  assert.match(html, /^Use<span class="maths maths-display"><span class="katex-display">/);
  assert.match(html, /<\/span>to find s\.$/);
});

test("a formula that cannot be drawn is shown as typed, and said in the console", () => {
  for (const bad of ["\\(\\frac{1}{\\)", "\\(\\nosuchcommand x\\)", "\\(\\href{https://example.com}{x}\\)", "\\(\\includegraphics{x.png}\\)"]) {
    const { html, warned } = draw(`A ${bad} B`);
    assert.equal(html, `A ${esc(bad)} B`, bad);
    assert.equal(warned.length, 1, bad);
    assert.match(warned[0], /^Maths not drawn, shown as typed: /);
    assert.deepEqual(mathsProblems(`A ${bad} B`).map((p) => p.source), [bad]);
  }
});

test("a $ is only a $, and naira amounts stay as typed", () => {
  for (const text of ["It costs $5 and $10.", "Pay ₦1,500 or $2.50$", "$x^2$ is not maths here"]) {
    assert.equal(draw(text).html, esc(text), text);
    assert.equal(anyMaths(text), false);
  }
  const { html } = draw("$3 and \\(x\\) and ₦40");
  assert.match(html, /^\$3 and <span class="maths">/);
  assert.match(html, /<\/span> and ₦40$/);
});

test("text is escaped around a formula and inside it", () => {
  const { html } = draw('<img src=x onerror=alert(1)> \\(a<b\\) <script>y</script> \\(\\text{<img src=x>}\\)');
  assert.doesNotMatch(html, /<img|<script/);
  assert.match(html, /^&lt;img src=x onerror=alert\(1\)&gt; <span class="maths">/);
  assert.match(html, /&lt;script&gt;y&lt;\/script&gt;/);
});

test("a delimiter with no partner stays in the text and is named", () => {
  assert.equal(draw("half \\(x").html, "half \\(x");
  assert.match(mathsProblems("half \\(x")[0].why, /\\\( with no \\\) after it/);
  assert.match(mathsProblems("x\\) here")[0].why, /\\\) with no \\\( before it/);
  assert.deepEqual(mathsProblems("a new line in maths \\(a \\\\ b\\)"), []);
});

test("splitting keeps every character", () => {
  const text = "a \\(b\\) c \\[d\\] e \\\\( f";
  assert.equal(splitMaths(text).map((p) => (p.tex === undefined ? p.text : p.raw)).join(""), text);
});

test("before KaTeX is in, the text is shown as typed and marked to be drawn", () => {
  useDrawing(null);
  const html = mathsHtml("\\(x^2\\) <b>\nsecond", { lines: true });
  assert.equal(html, '<span class="maths-wait" data-lines="1" data-text="\\(x^2\\) &lt;b&gt;\nsecond">\\(x^2\\) &lt;b&gt;<br>second</span>');
  // As the browser reads the attributes back.
  const shown = { dataset: { text: "\\(x^2\\) <b>\nsecond", lines: "1" }, outerHTML: "" };
  drawing().upgrade({ querySelectorAll: () => [shown] });
  assert.match(shown.outerHTML, /class="katex"[\s\S]* &lt;b&gt;<br>second$/);
});

test("a page with no maths files draws nothing and says so", async () => {
  useDrawing(null);
  assert.equal(await loadMaths({ doc: { querySelector: () => null } }), false);
  assert.equal(mathsReady(), false);
});

test("the files are fetched once, the chemistry after KaTeX, and the drawing last", async () => {
  useDrawing(null);
  const asked = [];
  const link = () => ({ remove() {} });
  const doc = {
    querySelector: () => ({ dataset: { js: "k.mjs", mhchem: "m.mjs", draw: "d.mjs", css: "k.css", ownCss: "o.css" } }),
    createElement: link,
    head: { appendChild: (element) => { asked.push(element.href); element.onload(); } },
    querySelectorAll: () => [],
  };
  const importImpl = async (url) => {
    asked.push(url);
    return url === "d.mjs" ? { drawer: () => ({ html: () => "drawn", upgrade: () => asked.push("upgraded") }) } : {};
  };
  const [first, second] = await Promise.all([loadMaths({ doc, importImpl }), loadMaths({ doc, importImpl })]);
  assert.deepEqual([first, second], [true, true]);
  assert.deepEqual(asked, ["k.css", "o.css", "k.mjs", "m.mjs", "d.mjs", "upgraded"]);
  assert.equal(mathsHtml("\\(x\\)"), "drawn");
  useDrawing(null);
});
