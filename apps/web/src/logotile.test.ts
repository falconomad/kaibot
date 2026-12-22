// The colour under a logo (owner, 22 Dec 2026): lib/logotile.ts answers as scripts/logo_colors.py on every drawn case of
// scripts/logo_fixtures.json (tests/unit/test_logo_colors.py checks the Python side), and /api/logo's PNG reader sees the
// same picture as the browser would.
import { describe, expect, it } from "vitest";
import CASES from "../scripts/logo_fixtures.json";
import { MAX_PIXELS, pngPixels } from "../api/_png";
import { DARK_TILE, SIDE, SOFT_WHITE, tileFromPixels } from "./lib/logotile";

const bytes = (b64: string) => Uint8Array.from(atob(b64), (x) => x.charCodeAt(0));
const through = async (b: Uint8Array, how: CompressionStream | DecompressionStream) => new Uint8Array(await new Response(new Blob([b as BlobPart]).stream().pipeThrough(how)).arrayBuffer());
const rgba = (c: (typeof CASES)[number]) => through(bytes(c.rgba_zlib), new DecompressionStream("deflate"));
const tileOf = (name: string) => CASES.find((c) => c.name === name)!.tile;

describe("the rule", () => {
  it.each(CASES.map((c) => [c.name, c] as const))("%s: the same answer as in Python", async (_, c) => {
    expect(tileFromPixels(await rgba(c), c.w, c.h)).toEqual(c.tile);
  });
  it("a logo's own background fills the tile", () => {
    for (const [name, bg] of [["solid square", "#0052CC"], ["bright yellow square", "#FFF200"], ["rounded square, see-through corners", "#0052CD"], ["round badge", "#CA102E"], ["black badge", "#14171A"]])
      expect(tileOf(name), name).toEqual({ bg, pad: 0 });
    expect(tileOf("rounded square with a see-through margin").pad).toBeLessThan(0);          // drawn larger, to the tile's edge
    expect(tileOf("white background")).toEqual({ bg: "#FFFFFF", pad: 12 });                  // its own white, not the soft one
    expect(tileOf("near-white background")).toEqual({ bg: "#FAFAF8", pad: 12 });
  });
  it("anything unsure stays neutral, never a loud colour", () => {
    for (const name of ["badge with see-through letters", "plain filled circle", "dark ink, see-through", "light ink, see-through", "two colours, see-through", "strong gradient", "photo"])
      expect([SOFT_WHITE, DARK_TILE], name).toContain(tileOf(name).bg);
    expect(tileOf("dark ink, see-through").bg).toBe(SOFT_WHITE);
    expect(tileOf("light ink, see-through").bg).toBe(DARK_TILE);
  });
  it("an empty image has no tile", () => {
    expect(tileFromPixels(new Uint8Array(32 * 32 * 4), 32, 32)).toBeNull();
  });
});

describe("the PNG reader of /api/logo?..&tile=1", () => {
  const near = (a: string, b: string) => [1, 3, 5].every((i) => Math.abs(parseInt(a.slice(i, i + 2), 16) - parseInt(b.slice(i, i + 2), 16)) <= 2);
  it("gives the rule the same picture: the same tile for every PNG", async () => {
    for (const c of CASES.filter((x) => x.type === "png")) {
      const px = (await pngPixels(bytes(c.file), SIDE))!;
      expect(Math.max(px.w, px.h), c.name).toBeLessThanOrEqual(SIDE);
      const t = tileFromPixels(px.data, px.w, px.h)!;
      expect(near(t.bg, c.tile.bg), `${c.name}: ${t.bg}, ${c.tile.bg}`).toBe(true);
      expect(Math.abs(t.pad - c.tile.pad), c.name).toBeLessThanOrEqual(1);
    }
  });
  /** A PNG by hand: the pixel kinds Pillow's fixtures do not have. */
  const png = async (w: number, h: number, depth: number, type: number, rows: number[][], more: [string, number[]][] = [], lace = 0) => {
    const u32 = (n: number) => [n >>> 24, (n >> 16) & 255, (n >> 8) & 255, n & 255];
    const chunk = (name: string, d: Iterable<number>) => { const b = [...d]; return [...u32(b.length), ...[...name].map((c) => c.charCodeAt(0)), ...b, 0, 0, 0, 0]; };
    return Uint8Array.from([137, 80, 78, 71, 13, 10, 26, 10, ...chunk("IHDR", [...u32(w), ...u32(h), depth, type, 0, 0, lace]), ...more.flatMap(([n, d]) => chunk(n, d)),
      ...chunk("IDAT", await through(Uint8Array.from(rows.flat()), new CompressionStream("deflate"))), ...chunk("IEND", [])]);
  };
  it("palettes of a few bits, grey, 16 bits, every filter, a see-through colour", async () => {
    const four = async (b: Promise<Uint8Array>) => [...(await pngPixels(await b, SIDE))!.data];
    expect(await four(png(2, 1, 1, 3, [[0, 0b01000000]], [["PLTE", [1, 2, 3, 250, 251, 252]], ["tRNS", [0]]]))).toEqual([0, 0, 0, 0, 250, 251, 252, 255]);
    expect(await four(png(2, 1, 4, 0, [[0, 0x0f]]))).toEqual([0, 0, 0, 255, 255, 255, 255, 255]);
    expect(await four(png(2, 1, 8, 0, [[0, 9, 200]], [["tRNS", [0, 9]]]))).toEqual([0, 0, 0, 0, 200, 200, 200, 255]);
    expect(await four(png(1, 1, 16, 2, [[0, 10, 99, 20, 99, 30, 99]]))).toEqual([10, 20, 30, 255]);
    expect(await four(png(1, 1, 8, 4, [[0, 77, 128]]))).toEqual([77, 77, 77, 128]);
    expect((await four(png(2, 5, 8, 0, [[0, 10, 20], [1, 10, 10], [2, 0, 0], [3, 5, 5], [4, 0, 0]]))).filter((_, i) => i % 4 === 0)).toEqual([10, 20, 10, 20, 10, 20, 10, 20, 10, 20]);
  });
  it("reads nothing it should not: interlaced, oversized, short, more data than the header says, not a PNG", async () => {
    const row = [[0, 1]], read = async (b: Uint8Array | Promise<Uint8Array>) => pngPixels(await b, SIDE);
    expect(await read(png(1, 1, 8, 0, row))).not.toBeNull();
    expect(await read(png(1, 1, 8, 0, row, [], 1))).toBeNull();
    expect(await read(png(MAX_PIXELS, 2, 8, 0, row))).toBeNull();
    expect(await read(png(4, 4, 8, 0, row))).toBeNull();
    expect(await read(png(1, 1, 8, 0, [Array(100_000).fill(0)]))).toBeNull();
    expect(await read(new Uint8Array(50))).toBeNull();
    expect(await read(new Uint8Array())).toBeNull();
  });
});
