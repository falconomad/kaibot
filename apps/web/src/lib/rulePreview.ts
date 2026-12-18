// B7-2 (#1619), the web half: "What it would pick today" (owner, 17 Dec 2026: stocks only, from the last close, no
// returns or past performance of any kind; it uses no test and logs no trial). The server function is
// public.kb_rule_preview(p_rule jsonb) returns jsonb (backend-quant, migration 0086, #1694), answering
//   {as_of, picks: [{symbol, name, rank}], universe_size, note, market_filter: {chosen, today}}
// or refusing with an error (22023 field checks in kb_rule_save's words; KB429 after 60 a day, hint = when it resets).
// Read defensively: only symbols, names and ranks are shown; any other key the answer carries is ignored, so no figure
// about returns can reach the screen through it. Pure; unit-tested in rulePreview.test.ts.
import { toWire, type RuleFields } from "./rules";

export interface Pick { symbol: string; name: string | null; rank: number }
export type Preview =
  | { kind: "off" }
  | { kind: "error"; text: string }
  | { kind: "ok"; asOf: string | null; picks: Pick[]; universeSize: number | null; note: string | null;
      /** the market filter at that close, when the rule has one: buying, or staying out of new buys */
      filterToday: "buying" | "staying_out" | null };

export const PREVIEW_OFF = "Not switched on yet. Once it is, this shows the stocks the rule would pick from the last close. It never uses a test.";
export const filterLine = (t: "buying" | "staying_out") =>
  t === "buying" ? "Market filter at that close: buying." : "Market filter at that close: staying out, so the rule would buy nothing new.";
export const PREVIEW_ABOUT = "Only names from the last close: no returns, no test used, nothing bought.";

const obj = (v: unknown) => (v && typeof v === "object" && !Array.isArray(v) ? v as Record<string, unknown> : null);
const str = (v: unknown) => (typeof v === "string" && v.trim() ? v.trim() : null);
const SYMBOL = /^[A-Z][A-Z0-9.\-]{0,9}$/;

/** The server's answer as a Preview. Null (the function is not in the database) is "off". */
export function previewFrom(raw: unknown): Preview {
  if (raw === null || raw === undefined) return { kind: "off" };
  const o = obj(raw);
  if (!o) return { kind: "error", text: "the answer had nothing to show" };
  if (!Array.isArray(o.picks) && (str(o.code) || str(o.message))) return { kind: "error", text: str(o.message) ?? str(o.code) ?? "the server refused" };
  const seen = new Set<string>();
  const picks = (Array.isArray(o.picks) ? o.picks : []).flatMap((p, i): Pick[] => {
    const q = obj(p);
    const symbol = str(q?.symbol)?.toUpperCase() ?? null;
    if (!symbol || !SYMBOL.test(symbol) || seen.has(symbol)) return [];
    seen.add(symbol);
    const r = Number(q?.rank);
    return [{ symbol, name: str(q?.name), rank: Number.isFinite(r) && r >= 1 ? Math.round(r) : i + 1 }];
  }).sort((a, b) => a.rank - b.rank);
  const u = Number(o.universe_size);
  const asOf = str(o.as_of);
  const mf = obj(o.market_filter);
  const today = mf?.chosen === true && (mf.today === "buying" || mf.today === "staying_out") ? mf.today : null;
  return { kind: "ok", asOf: asOf && /^\d{4}-\d{2}-\d{2}/.test(asOf) ? asOf.slice(0, 10) : null, picks,
    universeSize: Number.isFinite(u) && u > 0 ? Math.round(u) : null, note: str(o.note), filterToday: today };
}

/** An error thrown by the call (other than a missing function), in words. */
export function previewError(e: unknown): Preview {
  const x = e as { message?: unknown; code?: unknown; hint?: unknown };
  const text = str(x?.message) ?? str(x?.code) ?? "the preview could not be reached";
  return { kind: "error", text: x?.code === "KB429" && str(x.hint) ? `${text}; ${str(x.hint)}` : text };
}

/** What the preview needs to know: the five fields only (no name, no reason), as kb_rule_save takes them. Null while
 *  the rule cannot pick anything yet (no signal, or a list whose id is not known). */
export function previewRule(f: RuleFields): Record<string, unknown> | null {
  if (!f.signals.length) return null;
  if (f.universe === "list" && f.listId === null) return null;
  const { name: _n, why: _w, ...rest } = toWire("x", f, "");
  return rest;
}
