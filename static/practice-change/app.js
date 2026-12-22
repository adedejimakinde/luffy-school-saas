/**
 * A practice question's own page in the admin: each picture chosen is held in memory.
 *
 * A browser reads a chosen file again when the form is sent, and on Android Chrome a file
 * that moved or changed since it was chosen fails the whole save (`ERR_UPLOAD_FILE_CHANGED`,
 * as the import once did). So the moment a picture is chosen it is read, and the field is
 * given that copy (`hold`), which is what Save then sends. A browser that cannot do this
 * keeps the field as it was, and the form still works.
 */

import { hold } from "../practice-import/api.js";

export function mount(doc, deps) {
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
