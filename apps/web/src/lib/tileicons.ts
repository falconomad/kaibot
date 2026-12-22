// The filled tiles' icons (24 x 24, stroked) and pictures (96 x 96), for both apps.
/** kit.py ICON paths (24 x 24, stroked). */
export const TILE_ICON = {
  sliders: "M4 7 H12 M18 7 H20 M4 17 H6 M12 17 H20 M15 4 A3 3 0 1 0 15 10 A3 3 0 1 0 15 4 M9 14 A3 3 0 1 0 9 20 A3 3 0 1 0 9 14",
  cal: "M4 6 H20 V20 H4 Z M4 10.5 H20 M8.5 3 V7 M15.5 3 V7",
  cube: "M12 3 L20 7.5 V16.5 L12 21 L4 16.5 V7.5 Z M4 7.5 L12 12 L20 7.5 M12 12 V21",
  safety: "M12 3 L20 6 V12 C20 16.5 16.5 20 12 21 C7.5 20 4 16.5 4 12 V6 Z",
  warn: "M12 4 L21 20 H3 Z M12 10 V14.5 M12 17.2 H12.01",
  pause: "M9 6 V18 M15 6 V18",
  play: "M8 5 L19 12 L8 19 Z",
  palette: "M12 3 A9 9 0 1 0 12 21 C14.5 21 13 18 14.5 16.5 C16 15 21 17 21 12 A9 9 0 0 0 12 3 M8 11 H8.01 M11 7.5 H11.01 M15.5 8.5 H15.51",
  motion: "M4 8 H14 M3 12 H11 M4 16 H14 M17 7.5 L21.5 12 L17 16.5",
  phone: "M7 3 H17 V21 H7 Z M11 18 H13",
  bell: "M6 16 V11 A6 6 0 0 1 18 11 V16 L19.5 18 H4.5 Z M10 21 H14",
  clock: "M12 3 A9 9 0 1 0 12 21 A9 9 0 1 0 12 3 M12 7 V12 L15.5 14",
  people: "M9 4.5 A3.5 3.5 0 1 0 9 11.5 A3.5 3.5 0 1 0 9 4.5 M2.5 20 A6.5 6.5 0 0 1 15.5 20 M16 5 A3.5 3.5 0 0 1 16 11.3 M18 14.5 A6.5 6.5 0 0 1 21.5 20",
  key: "M8 11 A4 4 0 1 0 8 19 A4 4 0 1 0 8 11 M11 12 L19.5 3.5 M16 7 L19 10",
  user: "M12 4 A4 4 0 1 0 12 12 A4 4 0 1 0 12 4 M4.5 21 A7.5 7.5 0 0 1 19.5 21",
  gauge: "M4.5 18 A9 9 0 1 1 19.5 18 M12 14 L16 9.5 M12 13 A1.5 1.5 0 1 0 12 16 A1.5 1.5 0 1 0 12 13",
  book: "M5 4 H17 A2 2 0 0 1 19 6 V20 H7 A2 2 0 0 1 5 18 Z M5 18 A2 2 0 0 1 7 16 H19 M9 8 H15",
  refresh: "M19.5 9 A8 8 0 1 0 20 13 M20 4 V9 H15",
  trend: "M3 17 L9 11 L13 15 L21 7 M15 7 H21 V13",
  eye: "M2.5 12 C6 5.5 18 5.5 21.5 12 C18 18.5 6 18.5 2.5 12 Z M12 9.5 A2.5 2.5 0 1 0 12 14.5 A2.5 2.5 0 1 0 12 9.5",
  list: "M9 6 H20 M9 12 H20 M9 18 H20 M4.5 6 H4.51 M4.5 12 H4.51 M4.5 18 H4.51",
  out: "M14 4 H5 V20 H14 M10 12 H21 M17.5 8.5 L21 12 L17.5 15.5",
} as const;
export type TileIcon = keyof typeof TILE_ICON;

/** One shape of a picture. `c`: its colour's role: c the hue, k the page's dark, w the ink; `s`: drawn as a line of that width. */
export type Shape = { c: "c" | "k" | "w"; s?: number } & ({ d: string } | { cx: number; cy: number; r: number } | { x: number; y: number; w: number; h: number; rx: number });
/** The open book (Help) and the laptop with a phone (devices), kit ill(). */
export const PIC: Record<"book" | "devices", Shape[]> = {
  book: [{ c: "c", d: "M48 22C36 12 20 12 8 16v58c12-4 28-4 40 6z" }, { c: "w", d: "M48 22c12-10 28-10 40-6v58c-12-4-28-4-40 6z" },
    { c: "k", s: 4, d: "M18 32c7-1 13 0 20 3M18 46c7-1 13 0 20 3M78 32c-7-1-13 0-20 3M78 46c-7-1-13 0-20 3" }],
  devices: [{ c: "c", x: 4, y: 18, w: 66, h: 46, rx: 8 }, { c: "k", x: 11, y: 25, w: 52, h: 32, rx: 3 }, { c: "c", s: 7, d: "M0 72h72" }, { c: "w", x: 56, y: 34, w: 34, h: 54, rx: 9 }, { c: "k", x: 61, y: 41, w: 24, h: 37, rx: 3 }],
};
/** The small chart's line and area (116 x 54) from the pot's closes, or null with fewer than two. */
export function miniChart(values: number[]): { line: string; area: string; end: { x: number; y: number } } | null {
  const v = values.filter((n) => Number.isFinite(n));
  if (v.length < 2) return null;
  const lo = Math.min(...v), hi = Math.max(...v), x = (i: number) => (i / (v.length - 1)) * 110 + 1, y = (n: number) => 48 - ((n - lo) / (hi - lo || 1)) * 42;
  const line = v.map((n, i) => `${x(i).toFixed(1)},${y(n).toFixed(1)}`).join(" ");
  return { line, area: `1,54 ${line} 111,54`, end: { x: 111, y: Number(y(v[v.length - 1]).toFixed(1)) } };
}
