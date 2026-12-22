// A PNG's pixels, for the colour under a logo (api/logo.ts `tile=1`), with the platform's own unpacker and nothing else. The file comes
// from an outside host: its size is checked before anything is unpacked, and unpacking stops at the size its header names.
// null for what it does not read (not a PNG, interlaced, too large, damaged); the caller then has no colour.

/** At most this many pixels (the hosts' logos are at most 512 a side). */
export const MAX_PIXELS = 1024 * 1024;
const CHANNELS: Record<number, number> = { 0: 1, 2: 3, 3: 1, 4: 2, 6: 4 };   // grey, RGB, palette, grey + alpha, RGBA
const SIGNATURE = [137, 80, 78, 71, 13, 10, 26, 10];

/** `parts` unpacked: exactly `size` bytes, or null. It stops at the first byte too many, so a small file cannot fill memory. */
async function inflate(parts: Uint8Array[], size: number): Promise<Uint8Array | null> {
  const from = new Blob(parts as BlobPart[]).stream().pipeThrough(new DecompressionStream("deflate")).getReader();
  const out = new Uint8Array(size);
  for (let n = 0; ;) {
    const { done, value } = await from.read();
    if (done) return n === size ? out : null;
    if (n + value.length > size) { void from.cancel().catch(() => {}); return null; }
    out.set(value, n); n += value.length;
  }
}

/** The picture as RGBA, made smaller by whole steps until no side is over `side`. */
export async function pngPixels(file: Uint8Array, side: number): Promise<{ data: Uint8Array; w: number; h: number } | null> {
  try {
    if (SIGNATURE.some((b, i) => file[i] !== b)) return null;
    const v = new DataView(file.buffer, file.byteOffset, file.byteLength);
    let w = 0, h = 0, depth = 0, type = 0, palette: Uint8Array = new Uint8Array(), clear: Uint8Array = palette;
    const parts: Uint8Array[] = [];
    for (let at = 8; at + 12 <= file.length;) {
      const len = v.getUint32(at), name = String.fromCharCode(...file.subarray(at + 4, at + 8)), body = file.subarray(at + 8, at + 8 + len);
      if (name === "IHDR") {
        w = v.getUint32(at + 8); h = v.getUint32(at + 12); depth = body[8]; type = body[9];
        if (!w || !h || w * h > MAX_PIXELS || !(type in CHANNELS) || ![1, 2, 4, 8, 16].includes(depth) || body[12]) return null;
      } else if (name === "PLTE") palette = body;
      else if (name === "tRNS") clear = body;
      else if (name === "IDAT") parts.push(body);
      else if (name === "IEND") break;
      at += 12 + len;
    }
    if (!w || !parts.length) return null;
    const n = CHANNELS[type], row = Math.ceil((w * n * depth) / 8), step = Math.max(1, (n * depth) >> 3);
    const raw = await inflate(parts, (row + 1) * h);
    if (!raw) return null;

    // each row's filter undone, in place
    for (let y = 0; y < h; y++) {
      const o = y * (row + 1) + 1, f = raw[o - 1];
      if (f > 4) return null;
      for (let x = 0; f && x < row; x++) {
        const a = x >= step ? raw[o + x - step] : 0, b = y ? raw[o + x - row - 1] : 0, c = x >= step && y ? raw[o + x - row - 1 - step] : 0;
        const p = a + b - c, pa = Math.abs(p - a), pb = Math.abs(p - b), pc = Math.abs(p - c);
        raw[o + x] += f === 1 ? a : f === 2 ? b : f === 3 ? (a + b) >> 1 : pa <= pb && pa <= pc ? a : pb <= pc ? b : c;
      }
    }
    /** One value of a row, 0 to 255 (a palette's: its index); `exact`: as stored, for the see-through colour. */
    const at = (y: number, i: number, exact = false) => {
      const o = y * (row + 1) + 1;
      if (depth === 16) return exact ? raw[o + i * 2] * 256 + raw[o + i * 2 + 1] : raw[o + i * 2];
      if (depth === 8) return raw[o + i];
      const bits = (raw[o + ((i * depth) >> 3)] >> (8 - depth - ((i * depth) & 7))) & ((1 << depth) - 1);
      return exact || type === 3 ? bits : (bits * 255) / ((1 << depth) - 1);
    };
    const key = (type === 0 || type === 2) && clear.length >= n * 2 ? Array.from({ length: n }, (_, k) => clear[k * 2] * 256 + clear[k * 2 + 1]) : null;

    // each new pixel is the mean of its square of old ones, a see-through one counting for its alpha only
    const by = Math.max(1, Math.ceil(Math.max(w, h) / side)), W = Math.ceil(w / by), H = Math.ceil(h / by);
    const sum = new Float64Array(W * H * 5), data = new Uint8Array(W * H * 4);
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
      const i = x * n, first = at(y, i);
      let rgb = [first, first, first], alpha = 255;
      if (type === 3) { rgb = [palette[first * 3], palette[first * 3 + 1], palette[first * 3 + 2]]; alpha = clear[first] ?? 255; }
      else if (n >= 3) rgb = [first, at(y, i + 1), at(y, i + 2)];
      if (type === 4 || type === 6) alpha = at(y, i + n - 1);
      if (key?.every((k, c) => at(y, i + c, true) === k)) alpha = 0;
      const o = (Math.floor(y / by) * W + Math.floor(x / by)) * 5;
      for (let c = 0; c < 3; c++) sum[o + c] += rgb[c] * alpha;
      sum[o + 3] += alpha; sum[o + 4]++;
    }
    for (let i = 0; i < W * H; i++) {
      const alpha = sum[i * 5 + 3];
      for (let c = 0; c < 3; c++) data[i * 4 + c] = alpha ? Math.round(sum[i * 5 + c] / alpha) : 0;
      data[i * 4 + 3] = Math.round(alpha / sum[i * 5 + 4]);
    }
    return { data, w: W, h: H };
  } catch { return null; }
}
