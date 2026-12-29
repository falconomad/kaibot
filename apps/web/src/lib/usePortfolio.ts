// Portfolio's data (split from pages/Positions.tsx for the phone app, decision 29): the queries, the open list, the next
// close's plan and the closed lists, for the web's page and the phone's.
import { runOver } from "./endline";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { booksCleared } from "./accountread";
import { type Overview, type Run, api } from "./api";
import { heldBook, holdingView } from "./book";
import { buyState, carriesFrom } from "./carry";
import { exitKinds } from "./engineevents";
import { unfilledFrom } from "./unfilled";
import { engineDetail, findExperiment, multiDayFrom, runExperiments } from "./experiment";
import { holdingsFreshness } from "./freshness";
import { markOf, potLive } from "./marks";
import { type Plan, type Sold, bookLine, parsePlan, parseSold, withExpired } from "./multiday";
import { planNotes } from "./planlate";
import { planRun, withStop } from "./planwords";
import { type CarriedBuy, carriedToday, carryHold, carryNow, currentPlans, sessionDate } from "./plantoday";
import { poll } from "./poll";
import { type NextOrder, type Open, SOLD_PAGE, TRADES_PAGE, bookCaps, countWords, limitsLine } from "./portfolioview";
import { holding, noHoldings, soldSince } from "./startover";
import { serverNow } from "./serverclock";
import { useBook } from "./useBook";
import { useExtended } from "./useExtended";
import { useMarks } from "./useMarks";
import { useRunProfile } from "../profiles/runs";

/** `tab`: the segment on screen; `page`: the page of closed trades. */
export function usePortfolio(run: Run, overview: Overview | undefined, tab: "open" | "closed", page: number) {
  const { book } = useBook(run), b = heldBook(book.data, overview?.ledger);
  const mk = useMarks(run, overview);
  // #1070: outside the regular session, each holding's latest extended-hours price on its own line
  const ext = useExtended(run, b);
  const closed = useQuery({ queryKey: ["trades", run.id, page], queryFn: () => api.trades(run.id, TRADES_PAGE, page * TRADES_PAGE), placeholderData: keepPreviousData,
    enabled: tab === "closed" || run.kind === "replay" });
  const exps = runExperiments(run, overview?.heartbeat);
  // #229 (PR #247): the next close's plan, the book's stop line, and the sold holdings. Absent until 0020 and the
  // engine code are live: then nothing new shows.
  const paper = run.kind === "paper";
  const planQ = useQuery({ queryKey: ["md-plan", run.id], queryFn: () => api.multidayPlan(run.id), enabled: paper, retry: false, ...poll(60_000) });
  // W6-24 (#1586): the newest SOLD_PAGE sold holdings, and "Show more" asks for SOLD_PAGE more; the limit is part of the
  // query key, so Activity and Results (other limits) never fill this list's cache
  const [soldLimit, setSoldLimit] = useState(SOLD_PAGE);
  const soldQ = useQuery({ queryKey: ["md-sold", run.id, soldLimit], queryFn: () => api.bookClosed(run.id, soldLimit), enabled: paper && tab === "closed",
    retry: false, placeholderData: keepPreviousData });
  const sold: Sold[] = parseSold(soldQ.data, soldLimit);
  // #333: orders the venue let expire at the close (kb_health's events; the same query as Activity's and Engine's)
  const health = useQuery({ queryKey: ["health"], queryFn: api.health, enabled: paper, retry: false, ...poll(60_000) });
  const gone = unfilledFrom(health.data?.events, run.id), plans: Plan[] = withStop(withExpired(parsePlan(planQ.data), gone), planRun(run, overview), overview?.pending_commands);
  const line = bookLine((engineDetail(overview?.heartbeat) as { multi_day?: unknown } | null)?.multi_day, run.id);
  // Product, 24 Nov 2026: only a plan whose fill session is today's (New York date) or a later one; a plan of a past
  // session is history, never "planned buys" here (Activity says in one line how it ended; lib/plantoday.ts).
  const today = sessionDate();
  const current = currentPlans(plans, today);
  const tonight = current.flatMap((pl) => pl.orders.map((o) => ({ ...o, rule: pl.rule, fillsAt: pl.fillsAt as string | null, carriedFrom: null as string | null, carried: undefined as CarriedBuy | undefined })));
  const unfilled = gone.filter((u) => u.session === today);
  const matchU = (rule: string, symbol: string, at: string | null) => unfilled.find((u) => u.rule === rule && u.symbol === symbol && (!at || u.session === at)) ?? null;
  // #366: a decision's buys still short after their fill session are carried at the next sessions' closes until the
  // next decision (multi_day_carry events, kb_health); each planned buy says where it stands (lib/carry.ts)
  const carries = carriesFrom(health.data?.events, run.id);
  // QA on #620: a past plan's buy the engine carries into today's close is a current order (lib/plantoday.ts)
  for (const c of carriedToday(plans, carries, today, carryNow(run, overview, b)))
    if (!tonight.some((o) => o.rule === c.rule && o.symbol === c.symbol))
      tonight.push({ symbol: c.symbol, action: "buy", sharesNow: c.held, sharesTarget: c.target, why: c.why, state: c.state ?? "working", ...(c.reason !== undefined ? { held: c.reason } : {}), rule: c.rule, fillsAt: today, carriedFrom: c.from, carried: c });
  // #621: the market filter holds the carried buys: one plain line instead of "sent again at today's close"
  const hold = carryHold(plans, carries, today);
  // M9 1.3 / 1.4 (#517, #518): a decision taken late, and a decision sent late (lib/planlate.ts)
  const notes = planNotes(plans, carries, today);
  const withCarry = tonight.map((o) => {
    const pl = current.find((x) => x.rule === o.rule);
    // R31-APP-1: only an order that buys; a sale, a trim or a part sale says the order's own state
    return pl && !o.carriedFrom && o.sharesTarget > o.sharesNow ? { ...o, carry: buyState(pl, o, carries, b, today) } : o;
  });
  const unmatched = unfilled.filter((u) => !tonight.some((o) => o.rule === u.rule && o.symbol === u.symbol && (!o.fillsAt || o.fillsAt === u.session)));
  const exits = exitKinds(multiDayFrom(engineDetail(overview?.heartbeat)));
  const booksAgree = booksCleared(b?.reconciled, overview?.heartbeat.find((h) => h.process === "engine"), health.data?.events, serverNow(), run.id);
  const live = run.kind === "paper" ? potLive(run, overview, b, undefined, mk.marks) : null;
  const open: Open[] = [
    ...Object.entries(live?.positions ?? {}).map(([symbol, p]): Open => {
      const now = p.last ?? p.fill ?? 0;
      return { kind: "day", symbol, p, value: p.qty * now, rank: p.qty * now, gain: p.fill !== null && p.last !== null ? (p.last - p.fill) * p.qty : null };
    }),
    ...(b?.positions ?? []).map((p): Open => {
      const v = holdingView(p, b!, markOf(live?.live ?? live?.engine, p.symbol));
      return { kind: "book", symbol: p.symbol, p, value: v.value, gain: v.gain, day: v.dayPct, note: v.note, rank: p.qty * p.mark };
    }),
  ].sort((x, y) => y.rank - x.rank);
  // for Tick: a change of source (live prices, the engine's row, close marks) replaces a figure without the tint of a move
  const from = live?.live ? "live" : live?.engine ? "engine" : "close";
  // R5-APP-1: what was bought since the close has no row of its own yet, but it is held: it counts, and so does its value
  const bought = b?.now?.bought ?? [], held = open.length + bought.length, listed = open.reduce((a, o) => a + o.value, 0);
  const more = bought.length ? b!.invested! + open.reduce((a, o) => a + (o.kind === "day" ? o.value : 0), 0) - listed : 0, invested = listed + more;
  const pot = live?.pot ?? null;
  // #1324: the rule's name and tag per row only when more than one rule holds stocks
  const multiRule = new Set(open.map((o) => (o.kind === "book" ? o.p.rule : "day"))).size > 1;
  const expHeld = exps.find((e) => e.experiment && open.some((o) => o.kind === "book" && findExperiment(o.p.rule, [e])));
  // an open trade is not a closed one: Closed leaves it out (a replay's list has every trade)
  const closedRows = (closed.data?.rows ?? []).filter((t) => run.kind === "replay" || t.exit_ts);
  const showClosed = tab === "closed" || run.kind === "replay";
  // #1971: "0 open" only of a booked close, and as of it; before the run's first close the count is not known
  const countKnown = run.kind !== "paper" || (!!b && holding(b) !== null) || held > 0;
  const none = noHoldings(b, book.isError, !["ended", "stopped"].includes(run.status) && !runOver(overview, run.id));

  const orders: NextOrder[] = withCarry.map((o) => ({ ...o, unfilled: matchU(o.rule, o.symbol, o.fillsAt) }));
  const fresh = paper && ["running", "paused"].includes(run.status) ? holdingsFreshness(live, b?.session, mk.watching, mk.pricesAt) : null;
  // a Custom run sets its own limits: until the profile is read no limit is named
  const rp = useRunProfile(run.id, paper).data, caps = paper && rp === undefined ? null : bookCaps(run.level, rp?.profile);
  const sectorLimit = caps?.sectorPct !== undefined && caps.sectorPct < 100 ? caps.sectorPct : null, limits = b?.session && !bought.length ? limitsLine(b, caps) : null;
  const markNow = (symbol: string) => markOf(live?.live ?? live?.engine, symbol);
  return { paper, book, b, mk, ext, closed, exps, current, soldQ, sold, soldLimit, moreSold: () => setSoldLimit((n) => n + SOLD_PAGE), line, today, unmatched, hold, notes, orders, exits, booksAgree, live, open, from,
    invested, pot, multiRule, expHeld, closedRows, showClosed, countKnown, count: countWords(held, paper && !b?.now), held,
    /** the stocks bought since the close, for the ring (in cents they add up to the row's own sum), and for the table: their value and its gain */
    bought: bought.map((p) => ({ symbol: p.symbol, value: more * p.qty * p.mark / bought.reduce((a, q) => a + q.qty * q.mark, 0), sector: null })), more: more ? { value: more, gain: bought.reduce((a, p) => a + p.qty * (p.mark - p.avgCost), 0) } : null,
    /** R5-APP-1: what was traded since the last close, where the list in its place does not say it */ soldNote: showClosed || open.length ? soldSince(b, undefined, showClosed) : null, none, fresh, markNow, sectorLimit, limits };
}
