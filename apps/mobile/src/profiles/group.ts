import type { GroupId } from "@kaibot/shared/safetynets";
import type { Theme } from "../theme";

/** A settings group's colours (the web's .pf-g-*): stocks blue, buys cyan, sells violet, limits lime, nets green, a net
 *  that is off amber. */
export interface GroupColours { hue: string; tint: string; line: string; fill: string }
export function groupColours(t: Theme, g: GroupId | "off"): GroupColours {
  const c = t.c, of = (k: "blue" | "cyan" | "violet" | "green" | "amber") => { const x = t.tone(k); return { hue: x.c, tint: x.t, line: x.l, fill: x.f }; };
  if (g === "limits") return { hue: c.gLimits, tint: c.gLimitsTint, line: c.gLimitsLine, fill: c.fillLime };
  return of(({ stocks: "blue", buys: "cyan", sells: "violet", nets: "green", off: "amber" } as const)[g]);
}
