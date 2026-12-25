/** What the API accepts (consultancy-brand spec). */
export const MAX_LOGO = { bytes: 100_000, width: 800, height: 400 };

/** The size that fits the limits, never larger than the picture itself. */
export function fit(width: number, height: number, scale = 1) {
  const ratio = Math.min(1, MAX_LOGO.width / width, MAX_LOGO.height / height) * scale;
  return { width: Math.max(1, Math.round(width * ratio)), height: Math.max(1, Math.round(height * ratio)) };
}

/** Redraws a picture as a PNG within the limits, as base64. Null when the browser cannot read it.
 *  Redrawing also drops whatever else the file carried, such as where a photo was taken. */
export async function toLogo(file: Blob): Promise<string | null> {
  let picture: ImageBitmap;
  try { picture = await createImageBitmap(file); } catch { return null; }
  const canvas = document.createElement("canvas");
  for (let scale = 1; scale > 0.1; scale *= 0.75) {
    Object.assign(canvas, fit(picture.width, picture.height, scale));
    canvas.getContext("2d")!.drawImage(picture, 0, 0, canvas.width, canvas.height);
    const png = await new Promise<Blob | null>((done) => canvas.toBlob(done, "image/png"));
    if (png && png.size <= MAX_LOGO.bytes) {
      const bytes = new Uint8Array(await png.arrayBuffer());
      return btoa(Array.from(bytes, (b) => String.fromCharCode(b)).join(""));
    }
  }
  return null;
}
