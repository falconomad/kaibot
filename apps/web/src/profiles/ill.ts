// Each profile's picture (COLOURS.md 3, kit ill()): robot, compass, sliders, mixing desk. Shapes for both apps.
import type { Shape } from "../lib/tileicons";
import type { ProfileKind } from "./types";

export const ILL: Record<ProfileKind, Shape[]> = {
  default: [{ c: "c", s: 5, d: "M48 8v12" }, { c: "w", cx: 48, cy: 8, r: 6 }, { c: "c", x: 14, y: 20, w: 68, h: 50, rx: 18 }, { c: "k", x: 23, y: 32, w: 50, h: 24, rx: 12 },
    { c: "w", cx: 37, cy: 44, r: 5 }, { c: "w", cx: 59, cy: 44, r: 5 }, { c: "c", x: 4, y: 36, w: 7, h: 18, rx: 3.5 }, { c: "c", x: 85, y: 36, w: 7, h: 18, rx: 3.5 }, { c: "c", d: "M26 90a22 16 0 0 1 44 0z" }],
  guided: [{ c: "c", cx: 48, cy: 48, r: 42 }, { c: "k", cx: 48, cy: 48, r: 32 }, { c: "c", s: 4, d: "M48 20v6M48 70v6M20 48h6M70 48h6" }, { c: "w", d: "M64 30L54 54L42 42Z" }, { c: "c", d: "M32 66L42 42L54 54Z" }],
  flexible: ([[12, 50], [41, 22], [70, 38]] as const).flatMap(([x, y]): Shape[] => [{ c: "k", x, y: 8, w: 14, h: 80, rx: 7 }, { c: "c", x, y, w: 14, h: 88 - y, rx: 7 },
    { c: "w", cx: x + 7, cy: y + 4, r: 13 }, { c: "c", cx: x + 7, cy: y + 4, r: 5 }]),
  custom: [{ c: "c", x: 6, y: 6, w: 84, h: 84, rx: 20 }, ...([[29, 29, -7, -7], [67, 29, 9, -3], [29, 67, 0, -10], [67, 67, 7, 7]] as const).flatMap(([x, y, a, b]): Shape[] =>
    [{ c: "k", cx: x, cy: y, r: 15 }, { c: "w", s: 5, d: `M${x} ${y}L${x + a} ${y + b}` }])],
};
