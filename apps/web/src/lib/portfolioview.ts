// Portfolio as data (split from pages/Positions.tsx and components/Book.tsx for the phone
// app, decision 29): which rows, in which order, with which words. The web's page and the phone's both draw it.
import sectors from "../data/symbols.json";
import type { Trade, Level, Run } from "./api";
import { type Book, type BookPosition, bookChecks } from "./book";
import { type BuyState, buyStateText } from "./carry";
import { shortName } from "./companies";
import { type Unfilled, unfilledLine } from "./engineevents";
import { exitOf } from "./exits";
import { type Experiment, experimentTag, findExperiment } from "./experiment";
import { exitText, ruleName } from "./explain";
import { type ExtView, extRow, rowLineText } from "./extended";
import { dateEt, day, money, px, shares } from "./fmt";
import { BOOK_LEVELS } from "./model";
import { type OwnLimits, ownLimits } from "./rule";
import type { RunProfile } from "../profiles/types";
import { type Plan, type PlanOrder, type Sold, buyText, partText, reasonText, rowTag, sectorText, soldQtyText } from "./multiday";
import { stateText } from "./planwords";
import { type CarriedBuy, carriedTag, carriedText } from "./plantoday";
import { RULE_WHAT } from "./rulewhat";
import { DAY_STOPS } from "./stopfacts";
import { sectorName } from "./holdings";
import { nearCap, sectorWeights } from "./sectors";
import { NAME } from "../brand/brand";

export type IntradayPos = { qty: number; fill: number | null; stop: number; target: number; status: string; last: number | null; trade_id: number };
/** `rank`: the value at the booked close, so rows keep their order while prices move. */
export type Open =
  | { kind: "day"; symbol: string; p: IntradayPos; value: number; gain: number | null; rank: number }
  | { kind: "book"; symbol: string; p: BookPosition; value: number; gain: number; rank: number; day: number | null; note?: string | null };
export const openKey = (o: Open) => `${o.kind}-${o.symbol}-${o.kind === "book" ? o.p.rule : ""}`;
export const secOf = (o: Open): string | null => (o.kind === "book" && typeof o.p.sector === "string" ? o.p.sector : null);
export const sectorOf = (symbol: string) => (sectors as Record<string, { industry?: string | null }>)[symbol]?.industry ?? null;
export const pctOf = (a: number, b: number) => (b ? `${a >= 0 ? "+" : "−"}${Math.abs((a / b) * 100).toFixed(1)}%` : "");

/** Trades on one page of Closed. */
export const TRADES_PAGE = 50;
/** W6-24 (#1586): how many sold holdings the Closed list asks for at a time. */
export const SOLD_PAGE = 50;

/** Portfolio (owner, 17 Dec 2026): open and closed positions, and Activity, as three segments of one tab. */
export const PORTFOLIO = [
  { key: "open", to: "/positions", label: "Open" },
  { key: "closed", to: "/positions?show=closed", label: "Closed" },
  { key: "activity", to: "/activity", label: "Activity" },
] as const;

/** W4-07 (#1221): Closed shows the multi-day rule's closed positions; with no day-trade row in the run, the empty
 *  day-trade list and its "0 total · page 1 of 1" pager are left out under them. */
export const dayListHidden = (rows: number, total: number, page: number, sold: number) => rows === 0 && total === 0 && page === 0 && sold > 0;
/** An empty Closed list. A replay's list holds its open trades too (`closedDay`). */
export const noTrades = (r: Pick<Run, "kind" | "status">) => (r.kind === "replay" ? "No trades in this replay."
  : ["stopped", "ended"].includes(r.status) ? "Nothing was sold in this run." : `Nothing sold yet. A stock shows here once it is sold; what ${NAME} holds is under Open.`);
export const pagerText = (all: boolean, total: number, page: number) => `${all ? `${total} total · ` : ""}page ${page + 1} of ${Math.max(1, Math.ceil(total / TRADES_PAGE))}`;

/** S7-19: the phone rows' sorts, largest first. A row without the figure (no price for today yet) goes last. */
export type PhoneSort = "value" | "day" | "gain";
export const PHONE_SORTS: [PhoneSort, string][] = [["value", "Value"], ["day", "Today"], ["gain", "Since bought"]];
export function phoneOrder<T extends { value: number; gain: number | null; day?: number | null }>(rows: readonly T[], by: PhoneSort): T[] {
  // by value: the rows come sorted by their value at the booked close, so they keep their order while prices move
  if (by === "value") return [...rows];
  const f = (o: T) => (by === "gain" ? o.gain : o.day ?? null);
  return [...rows].sort((a, b) => {
    const x = f(a), y = f(b);
    if (x === null || x === undefined) return y === null || y === undefined ? 0 : 1;
    if (y === null || y === undefined) return -1;
    return y - x;
  });
}

/** The company's short name, or its ticker when the list has none: a row's title. */
export const stockName = (symbol: string) => shortName(symbol) ?? symbol;

/** One phone row's words: the grey line (one line: how long it is held stands in its sheet), the extended-hours line, the experiment's tag and the plan's. */
export function openRowWords(o: Open, x: { b: Book | null | undefined; multiRule: boolean; exps: Experiment[]; current: Plan[]; ext: ExtView; today: string }) {
  if (o.kind === "day") return { sub: `${o.symbol} · ${shares(o.p.qty)} · in at ${px(o.p.fill)}${o.p.status === "pending" ? " · filling" : ""}`, ext: null, exp: null, tag: null };
  const fx = findExperiment(o.p.rule, x.exps), xr = extRow(x.ext, o.symbol, o.p.mark);
  return {
    sub: `${o.symbol} · ${x.multiRule ? `${ruleName(o.p.rule)} · ` : ""}${shares(o.p.qty)}`,
    ext: xr ? rowLineText(xr) : null,
    // #1324: no "Experiment" tag on every row while one rule holds the book: the row above the list says it once
    exp: x.multiRule && fx ? experimentTag(fx) : null,
    // one line of tags: the plan's tag joins the experiment's, so it adds no height when it arrives
    tag: rowTag(x.current, o.p.rule, o.symbol, x.today) };
}

// ---------------------------------------------------------------- the book's checks (components/Book.tsx)

/** How a rule without stop orders sells; [1]: one with a stop loss, a trailing stop or a take profit of its own. */
const BY_LIST = ["the rule sells by its list at a close", "the rule checks its list and its own prices after each close"];
/** `exits`: the heartbeat's rule -> exit kind (lib/engineevents.exitKinds), when the engine sends it. `prices`: the rule
 *  also sells at a price of its own (lib/stopfacts.ts). */
export function bookCheckWords(b: Book, exits?: Record<string, string>, prices = false, /** lib/accountread booksCleared: the last close's difference no longer stands */ agree = false) {
  const c = bookChecks(b, exits);
  // Stakeholder, 18 Nov 2026: a rule that sells by its target list has no per-stock stop by design (lib/exits.exitOf).
  const design = c.byDesign.length ? ` · ${c.byDesign.length} sold by the rule's list instead` : "";
  const stops = c.n === 0 ? { ok: true, text: "None needed yet" }
    : c.needed === 0 ? { ok: true, text: `None by design: ${BY_LIST[prices ? 1 : 0]}; the book has its stop line` }
    : c.missing.length ? { ok: false, text: `${c.resting} of ${c.needed} in place · ${c.missing.join(", ")} missing${design}` }
    : c.rearming.length ? { ok: true, text: `${c.resting} of ${c.needed} in place · ${c.rearming.join(", ")} being placed again${design}` }
    : { ok: true, text: `${c.resting} of ${c.needed} in place${design}` };
  const rec = c.reconciled;
  const books = !rec ? { ok: true, text: "Checked at the first close" }
    : rec.ok || agree ? { ok: true, text: "Match the broker" }
    : { ok: false, text: rec.diffs.length ? rec.diffs.slice(0, 2).map((x) => `${x.symbol}: ${fmtQty(x.ledger)} here, ${fmtQty(x.broker)} at the broker`).join(" · ")
      : `Cash differs by ${money(Math.abs(rec.cashDiff ?? 0))}` };
  return { stops, books, checkedAt: rec?.ts ?? null };
}
const fmtQty = (v: number | null) => (v === null ? "none" : shares(v));

// ---------------------------------------------------------------- the level's limits, under the ring

/** The run's own two limits, in percent (100: off): the level's (lib/model BOOK_LEVELS), a Custom run's own in their place. */
export type BookCaps = Pick<OwnLimits, "namePct" | "sectorPct">;
export const bookCaps = (level: Level | null, profile?: RunProfile["profile"]): BookCaps =>
  ({ ...(level ? BOOK_LEVELS[level] : {}), ...(profile?.kind === "custom" ? ownLimits(profile.current.settings) : {}) });
/** The two limits of a book in one line: the largest sector and the largest stock, each against its limit. `caps` null: not
 *  known (yet), so nothing is said of a limit. `near`: one stands at 90% of its limit or above it, said in words too. Null
 *  without holdings to weigh. */
export function limitsLine(book: Book, caps: BookCaps | null): { text: string; near: boolean } | null {
  const w = sectorWeights(book), top = w?.sectors[0], big = w?.largest;
  if (!top || !big) return null;
  const near = (pct: number, cap?: number) => cap !== undefined && cap < 100 && nearCap(pct, cap);
  const part = (name: string, pct: number, cap?: number) => cap === undefined ? `${name} ${pct.toFixed(1)}%` : cap >= 100 ? `${name} ${pct.toFixed(1)}%, its limit is off` : `${name} ${pct.toFixed(1)}% of ${cap}% allowed${pct > cap ? ", above the limit" : nearCap(pct, cap) ? ", near the limit" : ""}`;
  return { text: `Largest sector: ${part(top.name, top.pct, caps?.sectorPct)} · Largest stock: ${part(big.symbol, big.pct, caps?.namePct)}`,
    near: near(top.pct, caps?.sectorPct) || near(big.pct, caps?.namePct) };
}

// ---------------------------------------------------------------- a holding's sheet

/** The holding's safety stop in words. #359: a rule that sells by its target list has no stop by design (lib/exits.exitOf,
 *  as the book strip says), so a missing stop there is not a problem and nothing is placed again. `folded`: in place (or
 *  none by design), so it may stand under "More about the holding"; a stop that is not in place is never folded away. */
export function stopWords(p: BookPosition, stopBelowPct: number | null, exits?: Record<string, string>, prices = false) {
  const byList = !p.stop && exitOf(p, exits) === "target_list";
  return { bad: !p.stop && !byList, folded: p.stop?.state === "resting" || byList,
    text: p.stop ? `${px(p.stop.price)} · ${p.stop.state === "resting" ? "in place" : p.stop.state === "re-arming" ? "being placed again" : "missing"}${stopBelowPct !== null ? ` · ${stopBelowPct.toFixed(1)}% below` : ""}`
      : byList ? `none by design: ${BY_LIST[prices ? 1 : 0]}` : `none: ${NAME} places it again` };
}
/** The rows under "More about the holding" besides the stop. */
export function holdingFacts(p: BookPosition, v: { days: number | null; share: number | null }) {
  return { held: `${v.days !== null ? `${v.days} ${v.days === 1 ? "day" : "days"}` : "—"}${p.opened ? ` · since ${day(p.opened)}` : ""}`,
    // #1333 b, c: the same words as the table ("Weight"), and a sector's name, not its fund's ticker
    weight: v.share !== null ? `${(v.share * 100).toFixed(1)}% of the pot` : "—",
    sector: sectorName(sectorText(p.sector)) ?? sectorOf(p.symbol) ?? "not known", dividends: p.dividends > 0 ? money(p.dividends) : null };
}

// ---------------------------------------------------------------- the next close

/** An order that expired at the close; R11-APP-1: some of its shares can have been filled. */
const expired = (u: Unfilled) => (u.filled > 0 ? { tag: partText(u.filled, u.qty, u.side === "buy"), tone: "" } : { tag: "not filled", tone: "canceled" });
export type NextOrder = PlanOrder & { rule: string; fillsAt: string | null; unfilled?: Unfilled | null; carry?: BuyState; carriedFrom?: string | null; /** how it stands (R10-APP-1) */ carried?: CarriedBuy };
/** #229 item 2: what the multi-day rule sends at the next close, and where each order stands. `extra` (#333): today's
 *  orders not filled at the close that the plan no longer lists. `tone`: the web's class for the state. */
export function nextClose(orders: NextOrder[], extra: Unfilled[] = [], today?: string, now: Date = new Date()) {
  const at = orders.find((o) => o.fillsAt)?.fillsAt ?? (extra.length ? today ?? null : null);
  const rows = orders.map((o) => {
    const d = o.sharesTarget - o.sharesNow;
    const what = o.sharesTarget === 0 ? `Sell all ${o.sharesNow}` : d > 0 ? `${o.sharesNow ? "Add" : "Buy"} ${d}` : `Sell ${-d}`;
    const plan = `${what} share${Math.abs(d) === 1 ? "" : "s"}${o.why ? ` · ${d < 0 || o.sharesTarget === 0 ? reasonText(o.why) : buyText(o.why)}` : ""}`;
    // #366: once the fill session is over a buy says where it stands: filled, carried, waiting or skipped (and why)
    const c = o.carry && o.carry.kind !== "order" ? buyStateText(o.carry) : null;
    return { key: `${o.rule}-${o.symbol}`, symbol: o.symbol,
      line: c && (o.carry?.kind !== "part" || !o.unfilled) ? `${plan}${c.line ? ` · ${c.line}` : ""}` : o.unfilled ? unfilledLine(o.unfilled) : o.carriedFrom ? `${plan} · ${carriedText(o.carried ?? { from: o.carriedFrom })}` : plan,
      ...(c ? { tag: c.tag, tone: c.tone as string } : o.unfilled ? expired(o.unfilled) : o.carriedFrom && !o.carried?.state ? { tag: carriedTag(o.carried ?? {}), tone: o.carried?.open === "over" ? "canceled" : "" }
        : { tag: `${stateText(o, o.fillsAt, now)}${o.state === "working" && o.sharesNow > 0 && o.sharesTarget > o.sharesNow ? ` · ${o.sharesNow} of ${o.sharesTarget} held` : ""}`, tone: o.state as string }) };
  });
  return { title: `At the ${at ? `close of ${day(at)}` : "next close"}`,
    rows: [...rows, ...extra.map((u) => ({ key: `u-${u.rule}-${u.symbol}-${u.ts}`, symbol: u.symbol, line: unfilledLine(u), ...expired(u) }))] };
}

/** `paper`: the count is of the last booked close. The line under the page's title: how many, how much, what share of the pot. Split where the web's figure ticks. */
export const countWords = (n: number, paper: boolean) => `${n} open${n || !paper ? "" : " at the last close"}`;
/** The pot bar's filter on cash. */
export const cashLine = (cash: number) => `Cash: ${money(Math.max(0, cash))} kept aside, no stock.`;
/** #1333 a: a sold holding's grey line under its day: why, how long, how many. It has no sheet, so nothing is cut. */
export const soldLine = (x: Sold) => `${reasonText(x.reason)}${x.days !== null ? ` · held ${x.days} ${x.days === 1 ? "day" : "days"}` : ""} · ${soldQtyText(x.qty)}${x.dividends ? ` · ${money(x.dividends)} of it dividends` : ""}`;
export const soldNewest = (n: number) => `The newest ${n}; older ones with “Show ${SOLD_PAGE} more” at the end.`;
/** Why a trade closed, short for a row; its sheet has exitText in full. */
const SHORT_EXIT: Record<string, string> = { time: "end of day", moc: "at the close", daily_stop: "daily loss stop", run_drawdown: "run loss limit", carried_over: "left over", watchdog: "by the watchdog", deadman: "dead-man check" };
export const exitShort = (code: string | null | undefined) => (code && SHORT_EXIT[code]) || exitText(code);
export const closedWhy = (t: Trade) => (t.exit_ts ? exitShort(t.exit_reason) : "open");
/** The day a trade stands under: when it closed, or (a replay's open one) when it was bought. */
export const closedDay = (t: Trade) => dateEt(t.exit_ts ?? t.entry_ts);
/** Rows under their day, days in the order they first come. */
export function byDay<T>(rows: readonly T[], dayOf: (r: T) => string): { day: string; rows: T[] }[] {
  const m = new Map<string, T[]>();
  for (const r of rows) { const d = dayOf(r), l = m.get(d); if (l) l.push(r); else m.set(d, [r]); }
  return [...m].map(([d, list]) => ({ day: d, rows: list }));
}
/** The line under a list whose rows carry the flask: said once, not on every row. */
export const experimentNotes = (rules: readonly string[], exps: Experiment[]) => [...new Set(rules)].filter((r) => findExperiment(r, exps)).map((r) => `${ruleName(r)} trades are a paper experiment.`);
export const ruleAndPrices = (rule: string, live: boolean) => `The rule ${RULE_WHAT[rule]}. ${live ? "Prices are live, from the paper account." : "Prices are at the last close."}`;
export { DAY_STOPS };

// ---------------------------------------------------------------- a stock's sheet

/** Where the price paid and the price now stand on one bar, 0 to 1; null when either is missing. */
export function paidAndNow(paid: number | null, now: number | null): { paid: number; now: number; up: boolean } | null {
  if (paid === null || now === null || !(paid > 0) || !(now > 0)) return null;
  // the two stand a fifth from the ends at a move of 5% or more; a smaller move is a shorter bar
  const wide = Math.min(1, Math.abs(now / paid - 1) / 0.05) * 0.3 + 0.04, up = now >= paid;
  return { paid: up ? 0.5 - wide : 0.5 + wide, now: up ? 0.5 + wide : 0.5 - wide, up };
}
/** What the big figure is: never "live" for a price that is not. */
export const worthWords = (live: boolean, note: string | null | undefined) => (!live ? "Worth at the last close" : note ? `Worth now · price ${note}` : "Worth now");
