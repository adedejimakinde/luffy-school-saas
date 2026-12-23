/** Which photos the application form makes smaller before sending, and to what size. */

export const LONGEST = 1600;
/** Anything already this small is left as it is. */
export const SMALL_ENOUGH = 600 * 1024;

/** The size to draw a picture of `width` by `height`, never larger than it is. */
export function fitted(width, height, longest = LONGEST) {
  const scale = Math.min(1, longest / Math.max(width, height));
  return { width: Math.max(1, Math.round(width * scale)), height: Math.max(1, Math.round(height * scale)) };
}

export const worthShrinking = (file) => Boolean(file) && file.type.startsWith("image/") && file.size > SMALL_ENOUGH;
