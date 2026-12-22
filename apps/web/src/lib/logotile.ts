// The colour under a company logo (owner, 22 Dec 2026: "pick the colour and fill the circle accordingly"): the logo's
// own background, when it has one, fills the whole tile, so the logo never stands as a box on another colour. Arithmetic
// only, no AI. scripts/logo_colors.py has the same rule in Python, step for step in whole numbers; both are held to
// scripts/logo_fixtures.json. Used by the browser (lib/logos.ts) and by /api/logo?..&tile=1 (the phones). No imports.
//
// 1. The logo's shape: from each side of every row and column, past the see-through pixels to the first opaque one.
// 2. The ring: the three pixels inside that outline. One colour (noise and a slight gradient allowed) must hold 80% of it.
// 3. A picture that is opaque to its edges has that colour as its background. A shape with see-through corners (rounded
//    square, badge) only when it is a filled shape (72% of its box; a circle is 78%), has no see-through letters in it
//    (they would vanish), is mostly that colour, and shows something else on it. A plain silhouette is ink, no background.
// 4. Anything unsure keeps the neutral tile, light or dark, whichever its ink reads better on: never a wrong loud colour.

/** `pad`: the space around the image, in percent of the tile, on each side; below 0 the image is drawn larger than the
 *  tile, so that a shape with a see-through margin meets the tile's edge. */
export type Tile = { bg: string; fg?: string; pad: number };
export const SOFT_WHITE = "#F4F5F7";
export const DARK_TILE = "#1B1E23";
export const PAD = 12;
/** The rule reads an image at most this many pixels a side. */
export const SIDE = 96;
type RGB = [number, number, number];
const NEAR = 28, FAR = 48, WHITE = 230;

const hexc = (c: number[]) => "#" + c.map((v) => v.toString(16).toUpperCase().padStart(2, "0")).join("");
const rgbOf = (h: string): RGB => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)) as RGB;
function lum(c: number[]) {
  const ch = (v: number) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
  return 0.2126 * ch(c[0]) + 0.7152 * ch(c[1]) + 0.0722 * ch(c[2]);
}
function contrast(a: number[], b: number[]) {
  const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
}

/** RGBA pixels (at most SIDE a side) -> the tile. null for an empty image. */
export function tileFromPixels(d: ArrayLike<number>, w: number, h: number): Tile | null {
  const alpha = (i: number) => d[i * 4 + 3];
  const off = (i: number, c: number[]) => Math.max(Math.abs(d[i * 4] - c[0]), Math.abs(d[i * 4 + 1] - c[1]), Math.abs(d[i * 4 + 2] - c[2]));
  const mean = (px: number[]): RGB => [0, 1, 2].map((k) => Math.floor((2 * px.reduce((s, i) => s + d[i * 4 + k], 0) + px.length) / (2 * px.length))) as RGB;

  // 1. the shape: the first and last opaque pixel of every row and column
  const x0 = Array<number>(h).fill(w), x1 = Array<number>(h).fill(-1), y0 = Array<number>(w).fill(h), y1 = Array<number>(w).fill(-1);
  const ink: number[] = [];
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const a = alpha(y * w + x);
    if (a > 200) ink.push(y * w + x);
    if (a <= 240) continue;
    x0[y] = Math.min(x0[y], x); x1[y] = x; y0[x] = Math.min(y0[x], y); y1[x] = y;
  }
  if (!ink.length) return null;
  const shape: number[] = [], ring: number[] = [];
  let holes = 0;
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    if (x < x0[y] || x > x1[y] || y < y0[x] || y > y1[x]) continue;
    const i = y * w + x;
    shape.push(i);
    if (alpha(i) < 128) holes++;
    if (alpha(i) > 240 && Math.min(x - x0[y], x1[y] - x, y - y0[x], y1[x] - y) < 3) ring.push(i);
  }
  const left = Math.min(...x0), top = Math.min(...y0), right = Math.max(...x1), bottom = Math.max(...y1);
  const full = shape.length * 100 >= 97 * w * h;

  // 2. the ring's most common colour, in steps of 32, then the mean of all that is near it
  if (ring.length) {
    const bins = new Map<number, number[]>();
    for (const i of ring) {
      const k = (d[i * 4] >> 5) * 64 + (d[i * 4 + 1] >> 5) * 8 + (d[i * 4 + 2] >> 5);
      const b = bins.get(k);
      if (b) b.push(i); else bins.set(k, [i]);
    }
    const best = [...bins].sort((a, b) => b[1].length - a[1].length || a[0] - b[0])[0][1];
    let c = mean(best), near = 0;
    for (let round = 0; round < 3; round++) {            // moves to the middle of a slight gradient
      const px = ring.filter((i) => off(i, c) <= NEAR);
      near = px.length;
      if (near) c = mean(px);
    }
    const even = near * 100 >= 80 * ring.length;
    const seen = shape.filter((i) => alpha(i) > 240);
    // 3. is it a background?
    const badge = () => shape.length * 100 >= 72 * (right - left + 1) * (bottom - top + 1)
      && Math.max(right - left + 1, bottom - top + 1) * 100 >= 60 * Math.max(w, h)
      && seen.filter((i) => off(i, c) <= NEAR).length * 2 >= shape.length
      && seen.filter((i) => off(i, c) > FAR).length * 200 >= 3 * shape.length;
    if (even && holes * 100 <= shape.length && (full || badge())) {
      const side = Math.max(w, h), gap = full ? 0 : Math.min(left, top, w - 1 - right, h - 1 - bottom);
      const zoom = Math.min(PAD, Math.floor((100 * gap) / (side - 2 * gap)));
      return { bg: hexc(c), pad: (Math.min(...c) >= WHITE ? PAD : 0) - zoom };   // a white one keeps its air, on its own white
    }
    // an opaque picture whose four corners are white: that same white, so its box does not show
    const corners = [0, w - 1, (h - 1) * w, h * w - 1];
    if (full && corners.every((i) => alpha(i) > 240 && Math.min(d[i * 4], d[i * 4 + 1], d[i * 4 + 2]) >= WHITE)) return { bg: hexc(mean(corners)), pad: PAD };
  }
  // 4. unsure, or only ink: a neutral tile
  const c = mean(ink);
  return { bg: contrast(c, rgbOf(SOFT_WHITE)) >= contrast(c, rgbOf(DARK_TILE)) ? SOFT_WHITE : DARK_TILE, fg: hexc(c), pad: PAD };
}
