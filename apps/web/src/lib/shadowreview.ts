// The shadow pre-open reviewer on Safety (#310). Apart from lib/engineevents.ts, which is in the first load and says where its
// facts come from: only Safety shows this.
import { DATE, type Ev, num, obj, str } from "./engineevents";
import type { MultiDay } from "./experiment";

const syms = (v: unknown) => (Array.isArray(v) ? v.slice(0, 60).flatMap((s) => { const x = str(s, 12); return x ? [x] : []; }) : []);

export interface ShadowReview {
  rule: string; session: string | null; status: string; veto: string[]; downgrade: string[]; allowed: string[];
  reasons: { symbol: string; verdict: "veto" | "downgrade"; why: string }[]; costUsd: number | null; error: string | null;
}

const reasonsOf = (v: unknown) => Object.entries(obj(v) ?? {}).slice(0, 40).flatMap(([symbol, r]) => {
  const t = str(r, 200);
  const m = t ? /^(veto|downgrade):\s*(.*)$/i.exec(t) : null;
  return m ? [{ symbol: symbol.slice(0, 12), verdict: m[1].toLowerCase() as "veto" | "downgrade", why: m[2].trim() }] : [];
});

const shadowOf = (rule: string, v: unknown): ShadowReview | null => {
  const o = obj(v), status = str(o?.status, 30);
  if (!o || !status) return null;
  const session = str(o.session, 10);
  return { rule, session: session && DATE.test(session) ? session : null, status, veto: syms(o.would_veto), downgrade: syms(o.would_downgrade),
    allowed: syms(o.allowed), reasons: reasonsOf(o.reasons), costUsd: num(o.cost_usd), error: str(o.error, 120) };
};

/** One review per rule, the newest session first: the heartbeat's block (today) or the latest event. */
export function shadowReviews(md: MultiDay | null | undefined, events: Ev[] | undefined): ShadowReview[] {
  const by = new Map<string, ShadowReview>();
  const put = (r: ShadowReview | null) => {
    if (!r) return;
    const had = by.get(r.rule);
    if (!had || (r.session ?? "") > (had.session ?? "")) by.set(r.rule, r);
  };
  for (const [rule, v] of Object.entries(obj(md?.raw?.rules) ?? {}).slice(0, 40)) put(shadowOf(rule, obj(v)?.review_shadow));
  for (const e of (events ?? []).filter((x) => x.type === "multi_day_review_shadow")) {
    const rule = str(e.payload?.strategy);
    if (rule) put(shadowOf(rule, e.payload));
  }
  return [...by.values()].sort((a, b) => (b.session ?? "").localeCompare(a.session ?? "") || a.rule.localeCompare(b.rule));
}

/** What the observer would have done, in a few words. */
export function shadowLine(r: ShadowReview): string {
  if (r.status === "not_yet") return "Not run yet today";
  if (r.status === "skipped_budget") return "Skipped: the AI budget said no";
  if (r.status === "skipped_no_key") return "Skipped: no AI key on the engine";
  if (r.status !== "done") return `Did not finish${r.error ? ` (${r.error})` : ""}`;
  const parts = [...(r.veto.length ? [`Would veto ${r.veto.join(", ")}`] : []), ...(r.downgrade.length ? [`would halve ${r.downgrade.join(", ")}`] : [])];
  const line = parts.join(" · ");
  return line ? line[0].toUpperCase() + line.slice(1) : "Would allow every buy";
}
