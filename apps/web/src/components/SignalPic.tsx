// B7-6 (#1623, W6-34): one small sketch per "Looks for" signal, keyed by the menu's own ids (0073 kaibot.rule_signals,
// lib/rules.ts SIGNALS). Each is a price line and the thing measured: a dashed guide (the average, the high, the
// month left out). Decoration only (aria-hidden): the tile's words carry the meaning. Ink only, no colour.
import type { ReactNode } from "react";

export const SIGNAL_PICS: Record<string, ReactNode> = {
  // a steady straight rise
  trend_90: <><path d="M3 17 L21 5" strokeDasharray="2 3" /><path d="M3 17 L7 14 L10 13 L14 10 L17 8 L21 5" /></>,
  // a year's rise, the last month left out (dashed cut)
  mom_12_1: <><path d="M3 17 L7 14 L11 12 L15 8 L17 6" /><path d="M17 6 L21 8" strokeDasharray="1.5 2" /><path d="M17 3 V19" strokeDasharray="1 2" /></>,
  // half a year's rise, the last month left out
  mom_6_1: <><path d="M3 12 L9 13" strokeDasharray="1.5 2" /><path d="M9 13 L13 9 L17 6" /><path d="M17 6 L21 8" strokeDasharray="1.5 2" /><path d="M9 3 V19 M17 3 V19" strokeDasharray="1 2" /></>,
  // close to the year's high (dashed line on top)
  near_high: <><path d="M3 4 H21" strokeDasharray="2 3" /><path d="M3 16 L7 10 L10 13 L14 8 L18 7 L21 6" /></>,
  // far above its 100-day average (dashed)
  above_avg_100: <><path d="M3 16 C9 15 15 14 21 13" strokeDasharray="2 3" /><path d="M3 14 L8 10 L12 11 L17 5 L21 4" /><path d="M21 5 V12" strokeDasharray="1 2" /></>,
  // small daily swings
  calm: <path d="M3 12 C6 10 8 14 11 12 C14 10 16 14 19 12 L21 12" />,
};

export function SignalPic({ id }: { id: string }) {
  const p = SIGNAL_PICS[id];
  if (!p) return null;
  return <svg width="40" height="28" viewBox="0 0 24 20" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">{p}</svg>;
}

/** B7-9 (#1626): "Holds" as a picture: a ranked list with the buy line (top N) and the sell line (top M). Decoration;
 *  the sentence beside it says the same in words. */
export function RankPic({ n, m, max = 100 }: { n: number; m: number; max?: number }) {
  const rows = 10;
  const y = (rank: number) => 6 + Math.min(1, rank / max) * (rows * 10);
  return (
    <svg className="rules-rankpic" width="150" height="124" viewBox="0 0 150 124" aria-hidden="true" fill="none" stroke="currentColor" strokeLinecap="round">
      {Array.from({ length: rows }, (_, i) => <path key={i} d={`M8 ${11 + i * 10} H${40 - i * 2}`} strokeWidth="5" opacity={0.25} />)}
      <path d={`M4 ${y(n)} H48`} strokeWidth="2" />
      <text x="54" y={y(n) + 4} className="rules-rankpic-t" fill="currentColor" stroke="none">buys above</text>
      <path d={`M4 ${y(m)} H48`} strokeWidth="2" strokeDasharray="3 3" />
      <text x="54" y={Math.max(y(m) + 4, y(n) + 16)} className="rules-rankpic-t" fill="currentColor" stroke="none">sells below</text>
    </svg>
  );
}
