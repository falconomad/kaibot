// Guided and Flexible (profiles_v1.md 3.3-3.4): the level's consequences, the gauge's geometry, the page's words and
// what it sends. Shared by the web's LevelPage and the phone app's.
import { NAME } from "../brand/brand";
import type { Level } from "../lib/api";
import { BOOK_LEVELS, LEVELS } from "../lib/model";
import { SHIELDS } from "../lib/safetynets";
import type { Capabilities, Settings } from "./types";

export const LEVEL_ORDER: Level[] = ["conservative", "balanced", "aggressive"];
const usd = (n: number) => `−$${Math.round(n).toLocaleString("en-US")}`;

/** Whether the engine reads the market filter per run now (kb_profile_capabilities, field `market_filter`). */
export const filterLive = (caps: Capabilities | null | undefined) => caps?.fields.some((f) => f.key === "market_filter" && f.live === true) === true;

/** The three consequence lines of a level, on this pot. */
export function consequences(level: Level, pot: number) {
  const b = BOOK_LEVELS[level];
  return { invested: `${b.capPct}%`, one: `${b.namePct}%`, end: `${b.endPct}%`, loss: usd((pot * b.endPct) / 100) };
}

/** The gauge's box and arc (318 x 158): `p` runs from 0 (Steady) to 2 (Hunter). */
export const GAUGE = { w: 318, h: 158, cx: 159, cy: 142, r: 112 } as const;
const { cx: CX, cy: CY, r: R } = GAUGE;
export const angleOf = (p: number) => Math.PI * (1 - (0.1 + p * 0.4));
export const pt = (a: number) => [CX + R * Math.cos(a), CY - R * Math.sin(a)] as const;
/** Where on the arc a touch at (x, y) in the gauge's own box is. */
export function gaugeAt(x: number, y: number): number {
  const ang = Math.atan2(CY - y, x - CX);
  return Math.max(0, Math.min(2, (1 - (ang < -Math.PI / 2 ? Math.PI : Math.max(0, ang)) / Math.PI - 0.1) / 0.4));
}
/** The arc's two paths: the whole track and the part up to `p`. */
export const gaugeTrack = () => `M${pt(angleOf(0)).join(",")}A${R},${R} 0 0 1 ${pt(angleOf(2)).join(",")}`;
export const gaugeArc = (p: number) => `M${pt(angleOf(0)).join(",")}A${R},${R} 0 0 1 ${pt(angleOf(p)).join(",")}`;

export type LevelKind = "guided" | "flexible";
export const levelTitle = (kind: LevelKind) => (kind === "guided" ? "Guided" : "Flexible");
/** Only the keys this kind exposes; the filter is sent only when it is off (absent = kaibo default, on). */
export const levelSettings = (kind: LevelKind, level: Level, filterOn: boolean): Settings =>
  (kind === "flexible" && !filterOn ? { level, market_filter: false } : { level });
export const levelLabel = (kind: LevelKind, level: Level, filterOn: boolean) =>
  `Start with ${levelTitle(kind)} · ${LEVELS[level].name}${kind === "flexible" && !filterOn ? " · filter off" : ""}`;
export const filterText = (live: boolean, on: boolean) => (!live ? `Buys only while SPY is above its 200-day average. Switching it off arrives with the next ${NAME} release.`
  : on ? "Buys only while SPY is above its 200-day average." : `Off: ${NAME} keeps buying while SPY is below its 200-day average.`);
export const netsLocked = (kind: LevelKind) => `${SHIELDS.length - (kind === "flexible" ? 1 : 0)} safety nets locked on`;
export const REST = `Everything else is ${NAME} default`;
/** What the level allows, as three facts, and the loss it means on this pot in one sentence. */
export function levelFacts(level: Level) {
  const c = consequences(level, 0);
  return [{ label: "In stocks", value: `Up to ${c.invested}` }, { label: "One stock", value: `${c.one} at most` }, { label: "Sells all at", value: `−${c.end}` }];
}
export function endLine(level: Level, pot: number | null) {
  const c = consequences(level, pot ?? 0);
  return `It sells everything at ${c.end} below its peak${pot !== null ? `: about ${c.loss} on $${pot.toLocaleString("en-US")}` : ""}.`;
}
export const FILTER_ASK = { title: "Switch off the market filter?", keep: "Keep the filter on", off: "Switch it off",
  text: (level: Level) => `Without it, ${NAME} keeps buying while SPY is below its 200-day average, as in the falls of 2008 and 2022. The run end at ${BOOK_LEVELS[level].endPct}% below peak still applies.` } as const;
