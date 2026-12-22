/**
 * A practice question's own page in the admin: each picture chosen is held in memory.
 *
 * A browser reads a chosen file again when the form is sent, and on Android Chrome a file
 * that moved or changed since it was chosen fails the whole save (`ERR_UPLOAD_FILE_CHANGED`,
 * as the import once did). So the moment a picture is chosen it is read, and the field is
 * given that copy (`hold`), which is what Save then sends. A browser that cannot do this
 * keeps the field as it was, and the form still works.
 *
 * **Maths is shown as it will look** (`docs/maths.md`): under each field that has some, a
 * preview drawn as a candidate sees it, with every formula that will show as typed named.
 */

import { hold } from "../practice-import/api.js";
import { esc } from "../web/html.js";
import { anyMaths, loadMaths, mathsHtml, mathsProblems, mathsReady } from "../web/maths.js";

/** The fields a candidate reads, whose maths is previewed under them. */
export const PREVIEWED = ["stem", "option_a", "option_b", "option_c", "option_d", "explanation"];

/** What goes under a field holding `text`; "" when it has no maths. */
export function previewHtml(text) {
  if (!anyMaths(text)) return "";
  const problems = mathsProblems(text)
    .map((p) => `<li><code>${esc(p.source)}</code> will show as typed: ${esc(p.why)}.</li>`)
    .join("");
  return `<p class="pqc-label">As it will show:</p><div class="pqc-shown">${mathsHtml(text, { lines: true })}</div>${problems ? `<ul class="pqc-problems">${problems}</ul>` : ""}`;
}

function preview(doc, field, load) {
  if (!anyMaths(field.value)) {
    field.preview?.remove();
    field.preview = null;
    return;
  }
  if (!field.preview) {
    field.preview = doc.createElement("div");
    field.preview.className = "pqc-preview";
    field.insertAdjacentElement("afterend", field.preview);
  }
  field.preview.innerHTML = previewHtml(field.value);
  // Which formulas cannot be drawn is known only once KaTeX is in.
  if (!mathsReady()) {
    load().then((ready) => {
      if (ready && field.preview) field.preview.innerHTML = previewHtml(field.value);
    });
  }
}

export function mount(doc, deps, load = () => loadMaths({ doc })) {
  for (const name of PREVIEWED) {
    const field = doc.getElementById?.(`id_${name}`);
    if (field) preview(doc, field, load);
  }
  doc.addEventListener("input", (event) => {
    const field = event.target;
    if (field && PREVIEWED.includes(field.name)) preview(doc, field, load);
  });
  doc.addEventListener("change", async (event) => {
    const input = event.target;
    if (!input || input.type !== "file") return;
    input.setCustomValidity("");
    if (!(await hold(input, deps))) {
      input.setCustomValidity("This picture could not be read from your device. Choose it again.");
      input.reportValidity();
    }
  });
}

if (globalThis.document) mount(globalThis.document);
