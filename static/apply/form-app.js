/**
 * The application form's one script (docs/admissions.md): on a slow connection, a photo
 * straight from a phone's camera is several minutes of sending. Each is redrawn at most
 * 1600 pixels a side before it goes, and a second press while it is going is ignored.
 * Without this script, or if a photo cannot be read here, the form sends what was chosen.
 */

export const LONGEST = 1600;
/** Anything already this small is left as it is. */
export const SMALL_ENOUGH = 600 * 1024;

/** The size to draw a picture of `width` by `height`, never larger than it is. */
export function fitted(width, height, longest = LONGEST) {
  const scale = Math.min(1, longest / Math.max(width, height));
  return { width: Math.max(1, Math.round(width * scale)), height: Math.max(1, Math.round(height * scale)) };
}

export const worthShrinking = (file) => Boolean(file) && file.type.startsWith("image/") && file.size > SMALL_ENOUGH;

async function smaller(file) {
  // The orientation a phone writes beside its photo is applied here, as the server would.
  const picture = await createImageBitmap(file, { imageOrientation: "from-image" });
  const { width, height } = fitted(picture.width, picture.height);
  const canvas = Object.assign(document.createElement("canvas"), { width, height });
  canvas.getContext("2d").drawImage(picture, 0, 0, width, height);
  const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.85));
  if (!blob || blob.size >= file.size) return file;
  return new File([blob], file.name.replace(/\.\w+$/, "") + ".jpg", { type: "image/jpeg" });
}

export async function shrink(input) {
  const [file] = input.files || [];
  if (!worthShrinking(file)) return;
  try {
    const small = await smaller(file);
    // A second file may have been chosen while the first was being drawn.
    if (input.files[0] !== file || small === file) return;
    const holder = new DataTransfer();
    holder.items.add(small);
    input.files = holder.files;
  } catch {
    // It is sent as it is.
  }
}

export function start(form) {
  const drawing = new Set();
  form.addEventListener("change", (event) => {
    if (event.target.type !== "file") return;
    const work = shrink(event.target).finally(() => drawing.delete(work));
    drawing.add(work);
  });
  let sending = false;
  form.addEventListener("submit", async (event) => {
    if (sending) {
      event.preventDefault();
      return;
    }
    sending = true;
    form.querySelector(".sending").hidden = false;
    if (drawing.size) {
      event.preventDefault();
      await Promise.all(drawing);
      form.submit();
    }
  });
  // Back from the next page, a kept page can be sent again.
  window.addEventListener("pageshow", (event) => {
    if (!event.persisted) return;
    sending = false;
    form.querySelector(".sending").hidden = true;
  });
}

if (typeof document !== "undefined") {
  const form = document.querySelector("[data-apply]");
  if (form) start(form);
}
