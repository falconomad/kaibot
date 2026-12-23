// "On paper so far" on the current rule's page, for both apps: sessions, the pot, and SPY beside it. Audit 8, W8-4: "the
// same amount in SPY" is SPY at the share the pot had invested, as on Home and Results, never SPY fully invested.
import type { mtmCurve } from "./book";
import { pct } from "./fmt";
import { spyGapText } from "./marks";

export function paperRecord(pts: ReturnType<typeof mtmCurve>, start: number): string | null {
  const last = pts.at(-1);
  if (!last) return null;
  const change = (v: number) => pct((v / start - 1) * 100, 1), gap = spyGapText(last.spyGap ?? 0);
  return [`${pts.length} session${pts.length === 1 ? "" : "s"}`, `pot ${change(last.pot)}`,
    last.spyMatched !== undefined ? `same amount in SPY ${change(last.spyMatched)}` : `SPY fully invested ${change(last.spy)}`, gap].filter(Boolean).join(" · ");
}
