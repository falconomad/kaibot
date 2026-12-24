// The trade page as data (split from pages/TradeDetail.tsx and components/Room.tsx for the phone app, decision 29): its
// parts and their words, the price ladder's points, the rule's inputs and the transcript's lines.
import { NAME } from "../brand/brand";
import type { PackItem, Room, RoomSession, Trade, TradeDetail } from "./api";
import { fmtR } from "./derive";
import { causeText } from "./explain";
import { bindingText, checkText } from "./explaintrade";
import { clock, dateEt, money, ownTime, px, signedMoney, timeEt } from "./fmt";
import { safeDate } from "./roomview";

export const TRADE_TABS = [["why", "What the rule saw"], ["gate", "Checks before the order"], ["room", "News check"], ["fills", "Fills and costs"]] as const;
export type TradeTab = (typeof TRADE_TABS)[number][0];
export const TRADE_NOT_FOUND = "Trade not found. It may belong to a run you can't see.";
/** The head's second line: the day it was bought and the run. */
export const tradeWhen = (d: TradeDetail) => `${dateEt(d.trade.entry_ts)} · ${d.run.label ?? `run ${d.run.id}`}`;
/** Three facts under the head, in the viewer's time; New York's stand under "Why it closed" (nyTimes). */
export const tradeFacts = (t: Trade): { label: string; value: string }[] => [{ label: "Bought", value: ownTime(t.entry_ts) },
  { label: "Sold", value: t.exit_ts ? `${dateEt(t.exit_ts) !== dateEt(t.entry_ts) ? `${dateEt(t.exit_ts)} ` : ""}${ownTime(t.exit_ts)}` : "Still open" }, { label: "Shares", value: String(Number(t.qty)) }];
/** "Closed at 15:55 ET (end of day)." */
export const sentence = (s: string) => `${s.charAt(0).toUpperCase()}${s.slice(1)}.`;
export const nyTimes = (t: Trade) => `New York time: bought ${timeEt(t.entry_ts)}${t.exit_ts ? `, sold ${timeEt(t.exit_ts)}` : ""}`;
/** The grey line of each part under "How it was decided": what a tap shows, or that nothing was recorded. */
export function partLine(id: TradeTab, d: TradeDetail): string {
  const replay = d.run.kind === "replay";
  if (id === "why") return whyRows(d.trade, replay).rows.length ? "The numbers behind the buy" : "Not stored for this trade";
  if (id === "gate") return d.gate ? `Size limited by ${bindingText(d.gate.binding)}` : replay ? "Not part of the replay" : "Not recorded";
  if (id === "room") return d.room ? "What the reviewer said" : replay ? "Not part of the replay" : "None for this trade";
  return d.fills.length ? "Every fill, with its cost" : replay ? "Not part of the replay" : "None recorded";
}

export type LadderKey = "target" | "entry" | "stop" | "exit";
/** `band`: how wide the zones and lines are; the labels stand in the rest. */
export const LADDER = { H: 168, pad: 16, W: 280, band: 150, label: 164 };
/** Entry, stop, target and exit on one vertical price scale. `ly`: where the label stands, staggered so none overlap. */
export function ladder(t: Trade) {
  const pts = ([["target", t.target_px], ["entry", t.entry_px], ["stop", t.stop_px], ["exit", t.exit_px]] as [LadderKey, number | null][])
    .filter((p): p is [LadderKey, number] => p[1] !== null).map(([k, v]) => ({ k, v }));
  const lo = Math.min(...pts.map((p) => p.v)), hi = Math.max(...pts.map((p) => p.v)), { H, pad } = LADDER;
  const y = (v: number) => pad + (1 - (v - lo) / (hi - lo || 1)) * (H - 2 * pad);
  const placed = [...pts].sort((a, b) => y(a.v) - y(b.v)).map((p) => ({ ...p, y: y(p.v), ly: y(p.v), name: `${p.k[0].toUpperCase()}${p.k.slice(1)}`, text: px(p.v) }));
  for (let i = 1; i < placed.length; i++) if (placed[i].ly - placed[i - 1].ly < 19) placed[i].ly = placed[i - 1].ly + 19;
  const zone = (v: number | null) => (v === null ? null : { y: Math.min(y(t.entry_px), y(v)), h: Math.abs(y(v) - y(t.entry_px)) });
  return { placed, risk: zone(t.stop_px), reward: zone(t.target_px),
    label: `Entry ${px(t.entry_px)}, stop ${px(t.stop_px)}, target ${px(t.target_px)}, exit ${px(t.exit_px)}` };
}

const LABELS: Record<string, string> = { z: "Drop since the open (σ)", resid_z: "Stock-specific part (σ)",
  turnover: "Volume vs normal for this time", news_24h: "News items in 24 h", vix: "VIX (previous close)",
  atr5: "5-minute ATR ($)", vwap: "VWAP ($)", quote_age_s: "Quote age (s)", room: "News check" };
/** What the rule saw: its stored inputs by name, and the line that says why there are none or few. */
export function whyRows(t: Trade, replay: boolean): { rows: [string, string][]; none: string | null; replay: string | null } {
  const rows = Object.entries(t.features ?? {}).filter(([k]) => k in LABELS)
    .map(([k, v]): [string, string] => [LABELS[k], String(typeof v === "number" ? Number(v.toFixed(3)) : v)]);
  return { rows, none: !rows.length && !replay ? "No rule inputs were stored for this trade." : null,
    replay: replay ? "Replay trades store prices and the exit only. Live trades also store every feature the rules used (z-score, residual, turnover, news check, quality score)." : null };
}

export const notRecorded = (what: string, replay: boolean) => (replay
  ? `Not part of the replay. ${what} only exists for live paper trades: the news check isn't replayed on past data, because a model trained on later news would see the future.`
  : `No ${what.toLowerCase()} was recorded for this trade.`);

export type CheckState = "pass" | "warn" | "fail";
/** The checks before the order. Null: not recorded. */
export function gateRows(d: TradeDetail) {
  if (!d.gate) return null;
  const rows = Object.entries(d.gate.checks as Record<string, { state: string; actual: unknown; limit: unknown }>);
  return { lead: `${d.gate.qty} shares; the size was limited by ${bindingText(d.gate.binding)}.`,
    rows: rows.map(([k, v]) => { const state: CheckState = v.state === "pass" ? "pass" : v.state === "warn" ? "warn" : "fail";
      return { k, name: checkText(k), state, text: state === "pass" ? "✓ pass" : state === "warn" ? "▲ warn" : "✕ fail", actual: String(v.actual), limit: String(v.limit) }; }) };
}

export const NO_ROOM = "No news check for this trade. Only dip-rule trades that passed every rule were checked (the SPY late-day rule never was); earlier trades, or trades with the news check switched off, went ahead without it. The news check can only ever stop or halve a trade, never size or price it.";
export const noFills = (replay: boolean) => (replay ? `Replay fills use ${NAME}'s stricter estimate only: next-bar open at the modelled bid/ask plus impact, and SEC/FINRA fees on sells. No broker fills exist for a replay.` : "No fills recorded.");
export const fillRows = (d: TradeDetail) => d.fills.map((f) => ({ time: clock(f.ts), side: f.side, qty: String(f.qty), venue: px(Number(f.venue_px)), shadow: px(Number(f.shadow_px)), fees: money(Number(f.fees)) }));

// ---------------------------------------------------------------- the news check's transcript (components/Room.tsx)

const when = (iso: string | undefined) => {
  const d = iso ? safeDate(iso) : null;
  return d ? `${dateEt(d.toISOString())} ${clock(d.toISOString())}` : iso || "time unknown";
};
export const packHead = (i: PackItem) => i.headline || "(no headline)";
export const packMeta = (i: PackItem, id: string) => `${id} · ${i.source || "unknown source"} · ${when(i.published_at)}${i.n_outlets ? ` · ${i.n_outlets} outlet${i.n_outlets === 1 ? "" : "s"}` : ""}${i.triage?.cause ? ` · triage: ${causeText(i.triage.cause)}${i.triage.materiality ? `, ${i.triage.materiality}` : ""}` : ""}`;
export const refMeta = (r: { id: string; source?: string; published_at?: string }) => `${r.id} · ${r.source || "unknown source"} · ${when(r.published_at)}`;
export const roomCost = (s: RoomSession) => `${s.latency_ms !== null && s.latency_ms !== undefined ? `${(s.latency_ms / 1000).toFixed(1)} s` : "—"} · ${s.cost_usd !== null && s.cost_usd !== undefined ? `$${Number(s.cost_usd).toFixed(3)}` : "—"}`;
export const unverifiedText = (n: number) => `${n} citation${n === 1 ? " is" : "s are"} not in the evidence pack. The engine rejects such answers; treat this transcript as unverified.`;
/** What the trade made beside what the rules alone would have made. */
export function roomResults(s: RoomSession, trade?: Room["trade"]): { k: string; v: number | null; text: string }[] {
  const cf = s.counterfactual;
  return [
    ...(trade ? [{ k: `Actual trade${s.verdict === "downgrade" ? " (half size)" : ""}`, v: trade.pnl_usd,
      text: `${trade.exit_ts ? signedMoney(trade.pnl_usd) : "open"}${trade.exit_ts && trade.risk_usd ? ` · ${fmtR((trade.pnl_usd ?? 0) / trade.risk_usd)}` : ""}` }] : []),
    ...(cf?.pnl_usd !== undefined ? [{ k: "Rules-only, full size (counterfactual)", v: cf.pnl_usd as number | null,
      text: `${signedMoney(cf.pnl_usd)} · ${fmtR(cf.r_multiple)}${cf.exit_reason ? ` · ${cf.exit_reason}` : ""}` }] : [])];
}
export const packTitle = (n: number, cited: number) => `Evidence pack: ${n} item${n === 1 ? "" : "s"} (${cited} cited)`;
export const ROOM_NOTE = "Model text is shown as written and is not advice. The room can only veto or halve a trade; it never sets price, size, stop or exit.";
