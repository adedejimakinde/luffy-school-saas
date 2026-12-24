/**
 * A phone's photo of a page, made smaller before it is sent.
 *
 * A camera writes 4 to 12 MB, which is minutes on a poor connection; the same page at
 * 2000 pixels is a few hundred kilobytes and still reads when it is zoomed. The server
 * draws it again whatever arrives, so this is for speed alone: anything that cannot be
 * drawn here is sent as it is, and the server says what it thinks of it.
 */

const LONG_SIDE = 2000;
/** A picture already this small is not worth drawing again. */
const SMALL_ENOUGH = 700 * 1024;

export const isPicture = (file) => /^image\//.test(file.type || "");

export function fitted(width, height, side = LONG_SIDE) {
  const scale = Math.min(1, side / Math.max(width, height));
  return { width: Math.max(1, Math.round(width * scale)), height: Math.max(1, Math.round(height * scale)) };
}

export async function smaller(file, {
  decode = globalThis.createImageBitmap, canvas = () => document.createElement("canvas"), side = LONG_SIDE, enough = SMALL_ENOUGH,
} = {}) {
  const sendable = file.type === "image/jpeg" || file.type === "image/png";
  if (!isPicture(file) || !decode || (sendable && file.size <= enough)) return file;
  try {
    const picture = await decode(file, { imageOrientation: "from-image" });
    const { width, height } = fitted(picture.width, picture.height, side);
    const drawn = Object.assign(canvas(), { width, height });
    const pen = drawn.getContext("2d");
    pen.fillStyle = "white";
    pen.fillRect(0, 0, width, height);
    pen.drawImage(picture, 0, 0, width, height);
    if (picture.close) picture.close();
    const blob = await new Promise((resolve) => drawn.toBlob(resolve, "image/jpeg", 0.82));
    return blob && (!sendable || blob.size < file.size) ? blob : file;
  } catch {
    return file;
  }
}
