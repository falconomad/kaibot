// v4 Activity (docs/design/mobile_first_v4.md, "Activity"; was Tape): what Kaibot did and passed on, newest first,
// grouped by day. One row per event: what happened, one plain sentence why, one number. A tap opens the row's sheet:
// the full "why", prices, the counterfactual, the agent room's transcript and the trade. Test-only (shadow) rows are
// off by default; the "Test only" chip turns them on (Product, 16 Nov 2026). Today's halts are listed as alerts.
import "./activity.css";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { PortfolioSeg } from "../components/SegLinks";
import { engineChip, useRunCtx } from "../components/Shell";
import { nextAction } from "../lib/nextaction";
import { poll, stackPoll } from "../lib/poll";
import { api, type Halt, type TapeItem } from "../lib/api";
import { RoomBySignal } from "../components/Room";
import { fmtR, haltText } from "../lib/derive";
import { roomOutcome } from "../lib/roomview";
import { causeText, exitText, explainSignal, ruleName } from "../lib/explain";
import { type Experiment, experimentTag, experimentView, findExperiment, haltTone } from "../lib/experiment";
import { clock, dateEt, day, money, px, signedMoney, shares, timeEt } from "../lib/fmt";
import { experimentsOf } from "../components/Experiment";
import { HaltSheetBody } from "../components/HaltChip";
import { Sheet } from "../components/Sheet";
import { Skeleton } from "../components/Skeleton";
import { Empty, ErrorState } from "../components/States";
import { NAME } from "../brand/brand";
import { type CaEvent, caEvents } from "../lib/corpactions";
import { type Unfilled, unfilledDetail, unfilledFrom, unfilledLine, unfilledNext, unfilledText } from "../lib/engineevents";
import { SystemTile, tint } from "../components/StockBadge";
import { SideTile, type Tone } from "../components/Tone";
import { useBook } from "../components/useBook";
import { STATE_TEXT, parsePlan, reasonText } from "../lib/multiday";
import { carriedToday, lastPlan, sessionDate } from "../lib/plantoday";
import { carriesFrom } from "../lib/carry";
import { FAILSAFE_STOP, type Fill, eventsFrom, failsafeCoid, fillTime, healthSales, mergeSales } from "../lib/tapesales";
import { type Order, daySummary, groupOrders, sessionOf, sharesText, summaryText } from "../lib/orders";
import { type Plan, parseSold } from "../lib/multiday";
import { dedupeTape, nextTapeBefore } from "../lib/results";

const PAGE = 100;
// #1325 (UI-07): four filters; one is shown only when it can match something in the loaded part (All always is).
type Filter = "all" | "orders" | "decisions" | "alerts";
const FILTERS: [Filter, string][] = [["all", "All"], ["orders", "Orders"], ["decisions", "Decisions"], ["alerts", "Alerts"]];
/** ?show= of older links ("Since you last looked", bookmarks) to today's filters. */
const OLD_SHOW: Record<string, Filter> = { fills: "orders", skipped: "decisions", room: "decisions" };
const showParam = (v: string | null): Filter => (v && (OLD_SHOW[v] ?? FILTERS.find(([k]) => k === v)?.[0])) || "all";
type Signal = Extract<TapeItem, { kind: "signal" }>;
/** What the tape lists as a row of its own: a signal or a fill (0056's events become rows through their own kinds). */
type Item = Exclude<TapeItem, { kind: "event" }>;
type Row = { kind: "item"; it: Signal; ts: string } | { kind: "order"; o: Order; ts: string } | { kind: "plan"; p: Plan; ts: string }
  | { kind: "halt"; h: Halt; ts: string } | { kind: "ca"; c: CaEvent; ts: string } | { kind: "unf"; u: Unfilled; ts: string };
const tone = (v: number | null | undefined) => (!v ? "flat" : v > 0 ? "gain" : "loss");

const taken = (it: Signal) => it.mode === "live" && !!it.approved && !it.veto && (it.qty ?? 0) > 0;
function roomWhy(it: Signal) {
  const room = it.room ?? null;
  if (!room || taken(it)) return null;
  const blocked = room.status === "done" ? room.verdict === "veto" : ["timeout", "invalid", "error"].includes(room.status);
  const out = roomOutcome(room.status, room.verdict);
  return blocked && out ? `${out.label}${room.cause ? `: ${causeText(room.cause)}` : ""}` : null;
}

/** Why a sale sold: a multi-day fill (0050) carries the rule's sell code, an intraday fill the trade's exit reason.
 *  #884: a fill of a fail-safe stop (its client id) is that, whatever the decision said for the stock; a sale the
 *  watchdog made comes as `watchdog_close` (lib/tapesales.ts). */
function fillWhy(it: Fill) {
  if (it.source === "multi_day") return reasonText(failsafeCoid(it.coid) ? FAILSAFE_STOP : it.exit_reason);
  return it.exit_reason ? exitText(it.exit_reason) : "sold";
}
/** A tape item's time to show and sort by: a fill's broker time when it has one (#884), else the item's own. */
const itemTs = (it: Item) => (it.kind === "fill" ? fillTime(it).ts : it.ts);

/** #1325: one order, whatever the number of fills: "Sold BIIB" · "9 shares at $301.11 average · a big daily move".
 *  The right side (approved prototype, 22 Dec 2026): a sale's result as a pill, a buy's amount plain. A sale whose result
 *  is not known yet shows its proceeds, plain; the proceeds of every sale are in its sheet. */
function orderView(o: Order): View {
  const sold = o.side === "sell";
  const why = sold ? orderWhy(o) : null;
  const at = `${sharesText(o.qty)} at ${px(o.avgPx)}${o.fills.length > 1 ? " average" : ""}`;
  return { icon: sold ? "sold" : "bought", head: `${sold ? "Sold" : "Bought"} ${o.symbol}`,
    line: [at, why, o.fills.length > 1 ? `${o.fills.length} fills` : null].filter(Boolean).join(" · "),
    ...(o.pnl !== null ? { value: signedMoney(o.pnl), valueTone: tone(o.pnl), result: true } : { value: money(o.value), valueTone: "" }) };
}
/** What one row shows. `result`: `value` is a sale's gain or loss, said so to a screen reader. */
interface View { icon: string; head: string; line: string; value: string; valueTone: string; result?: boolean }

/** S7-22 (#1657): the clock time most of a day's timed rows share ("21:59 (15:59 ET)": every order of the weekly rule
 *  fills at the close), said once in the day's header; a row keeps its own time only when it differs. Null when no
 *  time is shared by two rows. */
export function sharedTimes(rows: { ts: string; timed: boolean }[], zone?: string): Map<string, string> {
  const by = new Map<string, Map<string, number>>();
  for (const r of rows) {
    if (!r.timed) continue;
    const d = dateEt(r.ts), t = clock(r.ts, zone);
    const m = by.get(d) ?? new Map<string, number>();
    m.set(t, (m.get(t) ?? 0) + 1);
    by.set(d, m);
  }
  const out = new Map<string, string>();
  for (const [d, m] of by) {
    const [t, n] = [...m].sort((a, b) => b[1] - a[1])[0];
    if (n >= 2) out.set(d, t);
  }
  return out;
}
/** "at the close, 21:59 (15:59 ET)" for the last ten minutes of the session in New York, else "at 14:02 (08:02 ET)". */
export const atWords = (ts: string, t: string) => { const et = timeEt(ts); return et >= "15:50" && et <= "16:00" ? `at the close, ${t}` : `at ${t}`; };
function orderWhy(o: Order) {
  const f = o.fills.find((x) => x.exit_reason) ?? o.fills[0];
  return fillWhy(f);
}
/** #1325: the weekly decision as a row: what it sells and buys, and when the orders go out. */
function planView(p: Plan): View {
  const sells = p.orders.filter((o) => o.action === "sell" || o.sharesTarget < o.sharesNow).map((o) => o.symbol);
  const buys = p.orders.filter((o) => o.action === "buy" || (o.action === "resize" && o.sharesTarget > o.sharesNow)).map((o) => o.symbol);
  const list = (xs: string[]) => (xs.length ? (xs.length > 6 ? `${xs.slice(0, 6).join(", ")} +${xs.length - 6}` : xs.join(", ")) : "none");
  return { icon: "took", head: `Decided: ${ruleName(p.rule)}`,
    line: `sell ${list(sells)} · buy ${list(buys)}${p.fillsAt ? ` · orders at the close of ${day(p.fillsAt)}` : ""}`, value: "", valueTone: "" };
}

/** What one row says: the word for what happened, the stock, one plain sentence, one number. */
function rowView(it: Signal): View {
  const ex = explainSignal(it, { taken: taken(it), roomWhy: roomWhy(it) });
  const cf = it.counterfactual ?? (!taken(it) ? it.room?.counterfactual ?? null : null);
  const word = it.mode === "shadow" ? "Test" : taken(it) ? "Took" : "Skipped";
  return { icon: it.mode === "shadow" ? "test" : taken(it) ? "took" : "skipped", head: `${word} ${it.symbol}`,
    line: ex.outcome.replace(/^Not bought: /, "").replace(/\.$/, ""),
    value: cf?.pnl_usd !== undefined ? `${it.mode === "shadow" ? "" : "would have "}${signedMoney(cf.pnl_usd)}` : taken(it) ? shares(it.qty ?? 0) : "",
    valueTone: cf?.pnl_usd !== undefined ? tone(cf.pnl_usd) : "" };
}

const ICON: Record<string, string> = {
  bought: "M12 19 V5 M6 11 L12 5 L18 11", sold: "M12 5 V19 M6 13 L12 19 L18 13", took: "M5 12 L10 17 L19 7",
  skipped: "M7 7 L17 17 M17 7 L7 17", test: "M9 3 H15 M10 3 V9 L5 19 H19 L14 9 V3", halt: "M9 6 V18 M15 6 V18",
};

export function Tape() {
  const { run, overview } = useRunCtx();
  // N10 (#724): "Since you last looked" opens a row here: ?show=<filter> picks the chip, ?at=<ts> opens that row once
  // N7-12 (#1675): the chip is in the address from then on (?show=orders; All has none), replaced so it adds no history
  // entry: back from a row's page, a reload or a shared link keeps it
  const [params, setParams] = useSearchParams();
  const filter = showParam(params.get("show"));
  const setFilter = (k: Filter) => setParams((p) => {
    const q = new URLSearchParams(p);
    if (k === "all") q.delete("show"); else q.set("show", k);
    return q;
  }, { replace: true, preventScrollReset: true });
  const [at, setAt] = useState(() => params.get("at"));
  // #1333 e: ?symbol=PG (the stock sheet's "Orders for PG") shows that stock's rows only, until cleared
  // S7-22 (#1657): and a search field beside the chips: the rows of the stocks whose ticker starts with what is typed
  const [symbol, setSymbolRaw] = useState(() => params.get("symbol")?.trim().toUpperCase().slice(0, 12) || null);
  const setSymbol = (v: string | null) => setSymbolRaw(v?.trim().toUpperCase().replace(/[^A-Z0-9.\-]/g, "").slice(0, 12) || null);
  const [testOnly, setTestOnly] = useState(false);
  const [open, setOpen] = useState<Row | null>(null);
  const q = useInfiniteQuery({
    queryKey: ["tape", run.id],
    queryFn: ({ pageParam }) => api.tape(run.id, PAGE, pageParam),
    initialPageParam: undefined as string | undefined,
    // W6-9 (#1598): the next page overlaps the last row's instant, so rows sharing it are not skipped (lib/results)
    getNextPageParam: (last, _all, lastParam) => (last.length === PAGE ? nextTapeBefore(last[last.length - 1].ts, lastParam) : undefined),
    ...stackPoll(run.kind === "paper" ? 15_000 : false),
  });
  // P7-12 (#1678): with older pages shown, only the newest page is asked again (not every loaded page)
  const stacked = (q.data?.pages.length ?? 0) > 1;
  const head = useQuery({ queryKey: ["tape-head", run.id], queryFn: () => api.tape(run.id, PAGE), enabled: stacked,
    ...poll(run.kind === "paper" ? 15_000 : false) });
  const exps = experimentsOf(overview?.heartbeat);
  // #266: buys the multi-day rule left out because of an announced corporate action (engine events, read through
  // kb_health; none until the engine and the RPC send them). The same query as Engine's, so it is shared.
  const health = useQuery({ queryKey: ["health"], queryFn: api.health, enabled: run.kind === "paper", retry: false, ...poll(60_000) });
  const loaded = dedupeTape([...(stacked ? head.data ?? [] : []), ...(q.data?.pages.flat() ?? [])]);
  // #884 (W-7): the tape's own events (0056) with kb_health's, once each; none of them is a tape row of its own
  const events = eventsFrom(loaded, health.data?.events);
  const caRows: Row[] = caEvents(events.filter((e) => e.run_id === null || e.run_id === run.id))
    .map((c) => ({ kind: "ca", c, ts: c.ts }));
  // #333: an order of the multi-day rule the venue let expire at the close with shares left (kb_health's events)
  const unfRows: Row[] = unfilledFrom(events, run.id).map((u) => ({ kind: "unf", u, ts: u.ts }));
  // Product, 24 Nov 2026: a plan whose fill session is over is not shown as planned buys anywhere; here it is one quiet
  // line, how it ended (lib/plantoday.ts). Same queries as Positions', so they are shared.
  const paper = run.kind === "paper";
  const planQ = useQuery({ queryKey: ["md-plan", run.id], queryFn: () => api.multidayPlan(run.id), enabled: paper, retry: false, ...poll(60_000) });
  const { book } = useBook(run);
  const plans = parsePlan(planQ.data), today = sessionDate();
  const last = paper ? lastPlan(plans, unfilledFrom(health.data?.events, run.id), book.data, today,
    carriedToday(plans, carriesFrom(health.data?.events, run.id), today)) : null;
  // #884: sales the watchdog made, from kb_health while the tape does not list them (before 0056)
  const all: Item[] = [...loaded.filter((it): it is Item => it.kind !== "event"),
    ...mergeSales(loaded, healthSales(health.data?.events, run.id), !q.hasNextPage)];
  const halts: Row[] = (overview?.halts_today ?? []).map((h) => ({ kind: "halt", h, ts: h.ts }));
  // #1325: fills become orders; a multi-day sale's result comes from the closed holding (the same query as Positions')
  const soldQ = useQuery({ queryKey: ["md-sold", run.id, 50], queryFn: () => api.bookClosed(run.id, 50), enabled: paper, retry: false, ...poll(300_000) });
  const orders = groupOrders(all.filter((it): it is Fill => it.kind === "fill"), parseSold(soldQ.data));
  const orderRows: Row[] = orders.map((o) => ({ kind: "order", o, ts: o.ts }));
  const signalRows: Row[] = all.filter((it): it is Signal => it.kind === "signal" && (testOnly || it.mode !== "shadow"))
    .map((it) => ({ kind: "item", it, ts: itemTs(it) }));
  const planRows: Row[] = plans.filter((p) => p.decidedAt && (p.orders.length || p.sellSoon.length)).map((p) => ({ kind: "plan", p, ts: p.decidedAt! }));
  const kindOf = (r: Row): Filter => r.kind === "order" || r.kind === "unf" ? "orders"
    : r.kind === "item" || r.kind === "plan" ? "decisions"
    : r.kind === "halt" ? "alerts"
    : r.kind === "ca" ? (r.c.type === "spin_off_adopted" ? "orders" : r.c.type === "multi_day_ca_skip" ? "decisions" : r.c.tone !== "note" ? "alerts" : "all")
    : "all";
  const everyRow = [...halts, ...caRows, ...unfRows, ...orderRows, ...signalRows, ...planRows].sort((a, b) => b.ts.localeCompare(a.ts));
  const rows = everyRow.filter((r) => (filter === "all" || kindOf(r) === filter) && (!symbol || rowHas(r, symbol)));
  const shownFilters = FILTERS.filter(([k]) => k === "all" || k === filter || everyRow.some((r) => kindOf(r) === k));
  // #1325: a send day under one header with its summary
  const daySummaries = new Map<string, string>();
  for (const d of new Set(orders.map((o) => o.session))) {
    const os = orders.filter((o) => o.session === d);
    const nf = unfilledFrom(events, run.id).filter((u) => sessionOf(u.ts) === d).length;
    daySummaries.set(d, summaryText(daySummary(os, plans, nf)));
  }
  const loading = q.isPending || (paper && health.isPending);
  // S7-13 (#1679): an empty Activity says when the first orders go out (lib/nextaction.ts)
  const emptyNext = paper && overview ? nextAction({ run, detail: overview.heartbeat.find((h) => h.process === "engine")?.detail,
    engine: engineChip(overview, run, health.data?.events), held: book.data?.positions.length ?? 0, events: (health.data?.events ?? []).filter((e) => e.run_id === null || e.run_id === run.id) }) : null;
  useEffect(() => {
    if (!at || loading) return;
    const r = rows.find((x) => x.ts === at || Date.parse(x.ts) === Date.parse(at) || (x.kind === "item" && Date.parse(x.it.ts) === Date.parse(at)));
    if (r) setOpen(r);
    setAt(null);
  }, [at, loading]); // eslint-disable-line react-hooks/exhaustive-deps
  const expShown = exps.find((e) => e.experiment && rows.some((r) => (r.kind === "item" && findExperiment(r.it.strategy, [e]))
    || (r.kind === "order" && findExperiment(r.o.strategy, [e])))) ?? null;
  const shadowN = all.filter((it) => it.kind === "signal" && it.mode === "shadow").length;
  const timedKind = (r: Row) => r.kind === "item" || r.kind === "order" || r.kind === "plan";
  const shared = sharedTimes(rows.map((r) => ({ ts: r.ts, timed: timedKind(r) })));
  let lastDay = "";
  return (
    <>
      <section aria-labelledby="act-h" className="pos-head">
        <h1 id="act-h" className="page-title">Portfolio</h1>
        {/* page map v6 (#1600): Activity is Portfolio's third segment */}
        <PortfolioSeg at="activity" />
        <p className="muted desk-only" style={{ margin: 0 }}>What {NAME} did, and what it passed on.</p>
        <div className="act-tools">
          <div className="seg" role="group" aria-label="Show">
            {shownFilters.map(([k, l]) => <button key={k} type="button" aria-pressed={filter === k} onClick={() => setFilter(k)}>{l}</button>)}
          </div>
          <span className="act-search">
            <svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round"><path d="M10.5 17 A6.5 6.5 0 1 0 10.5 4 A6.5 6.5 0 1 0 10.5 17 Z M15.5 15.5 L20 20" /></svg>
            <input type="search" value={symbol ?? ""} onChange={(e) => setSymbol(e.target.value)} placeholder="Stock" aria-label="Find a stock"
              autoCapitalize="characters" autoCorrect="off" spellCheck={false} enterKeyHint="search" maxLength={12} />
            {symbol && <button type="button" className="act-search-x" onClick={() => setSymbol(null)} aria-label={`Only ${symbol}: show every stock`}><span aria-hidden="true">×</span></button>}
          </span>
          {(shadowN > 0 || testOnly) && <button type="button" className="chip-btn" aria-pressed={testOnly} onClick={() => setTestOnly(!testOnly)}
            title="Rules that are only measured, never traded">Test only{shadowN ? ` · ${shadowN}` : ""}</button>}
        </div>
      </section>
      {last && <p className="muted last-plan" style={{ margin: "0 0 var(--sp-2)" }}>{last.text}</p>}
      {q.isPending ? <Skeleton /> : q.isError ? <ErrorState compact what="The activity" error={q.error} retry={() => q.refetch()} /> : !rows.length ? (
        <Empty next={!all.length ? emptyNext : null} action={!all.length && run.kind === "paper" ? <Link to="/rule">What the rule does ›</Link> : undefined}>{run.kind === "replay" ? "Replays don't record activity: only live paper runs do."
          : symbol && all.length ? `Nothing for ${symbol} in the loaded part. Load older entries, or show every stock.`
          : all.length ? "Nothing of this kind in the loaded part. Choose All, or load older entries."
          : `Nothing yet. ${NAME}'s buys and sells are listed here as the broker fills them.`}</Empty>
      ) : (
        <ul className="act-rows tinted" aria-label={expShown ? `Activity · ${ruleName(expShown.strategy)}: ${experimentTag(expShown)}` : "Activity"}>
          {rows.map((r, i) => {
            const d = dateEt(r.ts), head = d !== lastDay;
            lastDay = d;
            const dayTime = shared.get(d);
            const sum = head && !symbol ? daySummaries.get(sessionOf(r.ts)) : undefined; // a day's summary counts every stock
            const v: View = r.kind === "halt"
              ? { icon: "halt", head: haltText(r.h), line: `${haltTone(r.h.kind) === "breach" ? "Limit or safety halt" : "Note"} · ${clock(r.ts)}`, value: "", valueTone: "" }
              : r.kind === "ca" ? caView(r.c) : r.kind === "unf" ? unfView(r.u) : r.kind === "order" ? orderView(r.o) : r.kind === "plan" ? planView(r.p) : rowView(r.it);
            const sym = r.kind === "item" ? r.it.symbol : r.kind === "order" ? r.o.symbol : r.kind === "ca" ? r.c.symbol : r.kind === "unf" ? r.u.symbol : null;
            const side = r.kind === "order" ? r.o.side : null; // the corner mark: bought or sold
            // colour v6: a decision is blue, a halt or an alert amber (approved prototype); the words say which limit
            const t: Tone | null = sym ? null : r.kind === "plan" ? "blue" : r.kind === "halt" || (r.kind === "ca" && r.c.tone !== "note") ? "amber" : "grey";
            const own = timedKind(r) ? clock(r.ts) : null;
            const timed = own !== null && own !== dayTime;
            return (
              <li key={`${r.kind}-${r.ts}-${i}`} className={`${head ? "day-first" : ""}${rows[i + 1] && dateEt(rows[i + 1].ts) === d ? "" : " day-last"}`}>
                {head && <h2 className="day-head">{d}{dayTime && <span className="day-sum day-time"> · {atWords(r.ts, dayTime)}</span>}{sum && <span className="day-sum"> · {sum}</span>}</h2>}
                <button type="button" className={`row ${(r.kind === "halt" && haltTone(r.h.kind) === "breach") || (r.kind === "ca" && r.c.tone === "alert") ? "alert" : ""}${t && t !== "grey" ? ` tn t-${t}` : ""}`} style={sym ? tint(sym) : undefined} aria-haspopup="dialog" onClick={() => setOpen(r)}>
                  {/* the company's tile when the row is about a stock; a neutral icon tile otherwise, so the column lines up */}
                  {sym ? <SideTile symbol={sym} side={side} size={40} />
                      : <SystemTile size={40} tone={`${v.icon} t-${t}`}><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"><path d={ICON[v.icon]} /></svg></SystemTile>}
                  {/* #1325: no "Experiment" tag on every row: one rule runs, and the row above the list says it once */}
                  <span className="row-mid"><b>{v.head}</b><span className="muted">{v.line}{timed ? ` · ${own}` : ""}</span></span>
                  {/* the tone (and its arrow) on the figure itself: on the column it was a flex item of its own, above the figure */}
                  {v.value && <span className="row-end num">{v.result && <span className="sr-only">result </span>}<b className={v.valueTone || undefined}>{v.value}</b></span>}
                </button>
              </li>
            );
          })}
        </ul>
      )}
      {q.hasNextPage && <p><button disabled={q.isFetchingNextPage} onClick={() => q.fetchNextPage()}>{q.isFetchingNextPage ? "Loading…" : "Older"}</button></p>}
      <Sheet open={open !== null} onClose={() => setOpen(null)} title={open ? (open.kind === "halt" ? "Halt" : open.kind === "ca" ? caView(open.c).head : open.kind === "unf" ? unfilledText(open.u)
        : open.kind === "order" ? orderView(open.o).head : open.kind === "plan" ? planView(open.p).head : rowView(open.it).head) : ""}>
        {open && (open.kind === "halt" ? <HaltSheetBody h={open.h} /> : open.kind === "ca" ? <CaSheet c={open.c} /> : open.kind === "unf" ? <UnfilledSheet u={open.u} />
          : open.kind === "order" ? <OrderSheet o={open.o} exp={findExperiment(open.o.strategy, exps)} />
          : open.kind === "plan" ? <PlanSheet p={open.p} />
          : <ItemSheet it={open.it} exp={findExperiment(open.it.strategy, exps)} />)}
      </Sheet>
    </>
  );
}

/** #1333 e: whether a row is about the stock (a decision: when it buys or sells it). S7-22: a ticker that starts with
 *  what is typed ("NV" finds NVDA). */
function rowHas(r: Row, sym: string) {
  const is = (s: string | null | undefined) => !!s && s.toUpperCase().startsWith(sym);
  switch (r.kind) {
    case "item": return is(r.it.symbol);
    case "order": return is(r.o.symbol);
    case "ca": return is(r.c.symbol);
    case "unf": return is(r.u.symbol);
    case "plan": return r.p.orders.some((o) => is(o.symbol)) || r.p.sellSoon.some(is);
    default: return false;
  }
}

/** A corporate-action event as a row: its words come from lib/corpactions. */
function caView(c: CaEvent): View {
  return { icon: c.icon, head: c.head, line: `${c.line} · ${clock(c.ts)}`, value: "", valueTone: "" };
}

/** #333: not filled at the close. */
function unfView(u: Unfilled): View {
  return { icon: "skipped", head: u.symbol, line: `${unfilledLine(u)} · ${clock(u.ts)}`, value: "", valueTone: "" };
}

function UnfilledSheet({ u }: { u: Unfilled }) {
  return (
    <>
      <p>{unfilledDetail(u)}</p>
      <p className="muted">{unfilledNext(u)} A near-close order that is not filled by 16:00 ET expires.</p>
      <p className="muted" style={{ fontSize: "var(--t-sm)" }}>{ruleName(u.rule)}{u.session ? ` · close of ${day(u.session)}` : ""} · reported {dateEt(u.ts)} {clock(u.ts)}</p>
    </>
  );
}

function CaSheet({ c }: { c: CaEvent }) {
  return <p>{c.detail}</p>;
}


/** #884: when the broker filled it, to the second, in ET and CET; an older row that has only the engine's booking
 *  time says so instead of passing it off as the fill's time. */
function FillTimeLine({ it }: { it: Fill }) {
  const t = fillTime(it);
  return (
    <p className="muted" style={{ fontSize: "var(--t-sm)" }}>
      {t.broker ? `Filled at the broker ${dateEt(t.ts)} ${secEt(t.ts)} ET (${secCet(t.ts)} CET)`
        : `Booked by ${NAME} ${dateEt(t.ts)} ${clock(t.ts)}. The broker's own fill time was not sent with this row; it can be a minute earlier.`}
    </p>
  );
}
const secEt = (iso: string) => new Intl.DateTimeFormat("en-GB", { timeZone: "America/New_York", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" }).format(new Date(iso));
const secCet = (iso: string) => new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Berlin", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" }).format(new Date(iso));

/** #1325: an order's sheet: the total, why, the result, and each fill with its broker time. */
function OrderSheet({ o, exp }: { o: Order; exp: Experiment | null }) {
  if (o.fills.length === 1) return <ItemSheet it={o.fills[0]} exp={exp} />;
  const sold = o.side === "sell", md = o.source === "multi_day";
  return (
    <>
      {exp && <p style={{ margin: "0 0 var(--sp-3)" }}><span className="tag info exp-pill">{experimentView(exp).text}</span></p>}
      <div className="kv">
        <span>{sold ? "Sold" : "Bought"}</span><span /><span className="v num">{sharesText(o.qty)} at {px(o.avgPx)} average</span>
        <span>{sold ? "Proceeds" : "Cost"}</span><span /><span className="v num">{money(o.value)}</span>
        <span>Rule</span><span /><span className="v">{ruleName(o.strategy)}</span>
        {sold && <><span>Why it sold</span><span /><span className="v">{orderWhy(o)}</span></>}
        {sold && o.pnl !== null && <><span>Result</span><span /><span className={`v num ${tone(o.pnl)}`}>{signedMoney(o.pnl)}</span></>}
      </div>
      <h3 style={{ fontSize: "var(--t-sm)", margin: "var(--sp-4) 0 var(--sp-1)" }}>{o.fills.length} fills</h3>
      <ul className="order-fills num">
        {o.fills.map((f, i) => {
          const t = fillTime(f);
          return <li key={i}>{sharesText(f.qty)} at {px(f.venue_px)} <span className="muted">· {dateEt(t.ts)} {secEt(t.ts)} ET ({secCet(t.ts)} CET){t.broker ? "" : ", booked by " + NAME}</span></li>;
        })}
      </ul>
      {md && sold && o.pnl === null && <p className="muted" style={{ fontSize: "var(--t-sm)" }}>The result of the holding is under <Link to="/positions">Positions</Link>, Closed.</p>}
      {o.tradeId && <Link to={`/positions/${o.tradeId}`} className="btn sheet-cta">Full trade details</Link>}
    </>
  );
}

/** #1325: the decision's sheet: each planned order and where it stands. */
function PlanSheet({ p }: { p: Plan }) {
  return (
    <>
      <p>{ruleName(p.rule)} decided{p.decidedAfter ? ` after the close of ${day(p.decidedAfter)}` : ""}{p.fillsAt ? `; its orders go out at the close of ${day(p.fillsAt)}` : ""}.</p>
      {p.orders.length ? (
        <ul className="order-fills num">
          {p.orders.map((o) => <li key={`${o.symbol}-${o.action}`}><b>{o.action === "buy" ? "Buy" : o.sharesTarget === 0 ? "Sell" : o.sharesTarget > o.sharesNow ? "Add to" : "Trim"} {o.symbol}</b>{" "}
            {sharesText(Math.abs(o.sharesTarget - o.sharesNow))}{o.why ? ` · ${o.action === "sell" || o.sharesTarget < o.sharesNow ? reasonText(o.why) : o.why.replace(/_/g, " ")}` : ""}
            <span className="muted"> · {STATE_TEXT[o.state]}</span></li>)}
        </ul>
      ) : p.sellSoon.length ? <p>To sell: {p.sellSoon.join(", ")}.</p> : null}
      {p.note && <p className="muted">{p.note}</p>}
    </>
  );
}

function ItemSheet({ it, exp }: { it: Item; exp: Experiment | null }) {
  const label = exp ? <p style={{ margin: "0 0 var(--sp-3)" }}><span className="tag info exp-pill">{experimentView(exp).text}</span></p> : null;
  if (it.kind === "fill") {
    // 0050: a multi-day fill has no shadow price or fees unless the engine sends them (null, or a key left out): those
    // lines are left out, never a dash
    const md = it.source === "multi_day";
    const cost = it.shadow_px != null ? Math.abs(it.venue_px - it.shadow_px) * it.qty + (it.fees ?? 0) : null;
    return (
      <>
        {label}
        <div className="kv">
          <span>{it.side === "buy" ? "Bought" : "Sold"}</span><span /><span className="v num">{it.qty} at {px(it.venue_px)}</span>
          {md && <><span>{it.side === "buy" ? "Cost" : "Proceeds"}</span><span /><span className="v num">{money(it.qty * it.venue_px)}</span></>}
          {it.shadow_px != null && <><span>Shadow price</span><span /><span className="v num">{px(it.shadow_px)}</span></>}
          {it.fees != null && <><span>Fees</span><span /><span className="v num">{money(it.fees)}</span></>}
          {cost !== null && <><span>Costs vs the shadow model</span><span /><span className="v num">{money(cost)}</span></>}
          <span>Rule</span><span /><span className="v">{ruleName(it.strategy)}</span>
          {it.side === "sell" && <><span>Why it sold</span><span /><span className="v">{md ? fillWhy(it) : exitText(it.exit_reason)}</span></>}
          {it.side === "sell" && (!md || it.pnl_usd != null) && <><span>Result</span><span /><span className={`v num ${tone(it.pnl_usd)}`}>{signedMoney(it.pnl_usd)}</span></>}
        </div>
        {md && it.side === "sell" && <p className="muted" style={{ fontSize: "var(--t-sm)" }}>The result of the holding is under <Link to="/positions">Positions</Link>, Closed.</p>}
        <FillTimeLine it={it} />
        {it.trade_id && <Link to={`/positions/${it.trade_id}`} className="btn sheet-cta">Full trade details</Link>}
      </>
    );
  }
  const ex = explainSignal(it, { taken: taken(it), roomWhy: roomWhy(it) });
  const cf = it.counterfactual ?? (!taken(it) ? it.room?.counterfactual ?? null : null);
  return (
    <>
      {label}
      <p>{ex.outcome}</p>
      <p className="muted">{ex.saw}</p>
      <div className="kv">
        {it.entry !== null && <><span>Reference price</span><span /><span className="v num">{px(it.entry)}</span></>}
        {it.stop !== null && <><span>Stop</span><span /><span className="v num">{px(it.stop)}</span></>}
        {it.target !== null && <><span>Target</span><span /><span className="v num">{px(it.target)}</span></>}
        {cf?.pnl_usd !== undefined && <><span>{it.mode === "shadow" ? "Result if traded" : "Would have made"}</span><span /><span className={`v num ${tone(cf.pnl_usd)}`}>{signedMoney(cf.pnl_usd)} · {fmtR(cf.r_multiple)}</span></>}
      </div>
      {ex.detail && <p className="muted" style={{ fontSize: "var(--t-sm)" }} title="engine codes">{ex.detail}</p>}
      {it.signal_id !== undefined && it.room && <RoomBySignal signalId={it.signal_id} />}
      {it.trade_id && <Link to={`/positions/${it.trade_id}`} className="btn sheet-cta">Full trade details</Link>}
    </>
  );
}
