// Everything Home shows, worked out from the server's answers in one place, with no markup: the pot and its changes, the
// comparison with SPY, the chart's line and ranges, the holdings, what comes next and how fresh each figure is. The web's
// pages/Home.tsx and the phone app's Home draw this, so a figure can never differ between them.
import type { Health, Overview, Run } from "./api";
import { type Book, type SeriesPoint, heldBook, mtmCurve, upToClose } from "./book";
import { RANGES, type RangeKey, changePct, chartCaption, rangesFor } from "./chartwords";
import { etToday } from "./derive";
import { runEnd } from "./endline";
import { dailyNote, showNote } from "./engineevents";
import { engineDetail, multiDayFrom, runExperiments } from "./experiment";
import { bookFreshness, holdingsFreshness, newsFreshness } from "./freshness";
import { holdingRows } from "./holdrows";
import { type Marks, homeLine, investedShare, potLive } from "./marks";
import { curve, stats } from "./model";
import { homeNext } from "./nextaction";
import { serverNow } from "./serverclock";
import { type PageLink, engineChip } from "./shellstate";

/** S7-16 (#1653): the words after a range's change ("+$412.10 (+0.43%) past week"). */
export const RANGE_WORDS: Record<Exclude<RangeKey, "ALL">, string> = { "1W": "past week", "1M": "past month", "3M": "past 3 months" };
/** A day's change in per cent as `changePct` writes it: a tiny move is not "0.00%". */
export const pctPrecise = (p: number) => changePct(100 + p, 100) || "0.0%";

export interface HomeInput { run: Run; runs: Run[]; overview: Overview; book: Book | undefined; series: SeriesPoint[] | undefined; /** live prices, null when there are none */ marks: Marks | null;
  events?: Health["events"]; /** the market's coming sessions, when some card has read them */ calendar?: string[]; link?: PageLink; /** the last visit's figures, shown with their time */ stored: boolean; range: RangeKey;
  watching: boolean; pricesAt: number | null }

const open = (r: Run) => ["scheduled", "running", "paused"].includes(r.status);
export function homeView(x: HomeInput) {
  const { run, runs, overview, marks, events, calendar, link, stored } = x, book = heldBook(x.book, overview.ledger);
  const series = x.series && upToClose(x.series, x.book); // R7-APP-1
  const daily = overview.daily;
  const marked = (series ?? []).filter((p) => p.marked);
  const closes = marked.length ? mtmCurve(run.amount_usd, series!, daily) : curve(run.amount_usd, daily);
  // Product, 16 Nov 2026: the line ends at the hero figure. Stakeholder, 18 Nov 2026: the hero and the line are the
  // marked book (kb_book close_equity, the same series), never the sum of closed trades. 19 Nov 2026: live prices when
  // the account holds exactly the book, else the engine's minute ledger (potLive); the earlier points stay the booked
  // closes. 24 Nov 2026: the hero, "Ahead of / Behind the S&P 500" and the chart's legend all read ONE last point
  // (lib/marks.homeLine). While the pot is live it is today's point, and its S&P 500 value moves with SPY now (the
  // last close's SPY value x SPY now / SPY's previous close, from the same /api/marks answer, at most 30 s old). With no
  // fresh SPY price it holds the last close, as before, and the text says "at last close": never a silent mix.
  const live = run.kind === "paper" ? potLive(run, overview, book, x.series, marks) : null;
  const { curve: c, end, spyAt } = homeLine(closes, live, marks?.spy, etToday(), run.amount_usd);
  // Stakeholder, 19 Nov 2026: with few sessions every range drew the same line; only ranges that show less than All
  const ranges = rangesFor(c.length);
  const range = ranges.includes(x.range) ? x.range : "ALL";
  const keep = RANGES.find((r) => r[0] === range)![1];
  // #1331 (charts_v1 section 2): how far each close is under the run's running peak (from the run's start, whatever the
  // range), for the chart's Below peak view; and the dotted line is the same amount in SPY when every point carries it
  // (owner's choice 1A, the fair comparison), SPY fully invested otherwise.
  let peakSoFar = run.amount_usd;
  const below = c.map((p) => { peakSoFar = Math.max(peakSoFar, p.pot); return peakSoFar > 0 ? Math.max(0, (1 - p.pot / peakSoFar) * 100) : 0; });
  const sameAll = c.length > 0 && c.every((p) => p.spyMatched !== undefined);
  const shown = keep && c.length > keep ? c.slice(-keep - 1) : c;
  const shownBelow = keep && below.length > keep ? below.slice(-keep - 1) : below;
  // only the curve's figures (net and SPY) are read here; they come from the daily rows, not from trades
  const s = stats(run.amount_usd, daily, []);
  const told = engineChip(overview, run, events, serverNow(), link); // M-2 (#1279)
  // R13-APP-1: the last visit's check-in only ages: it says nothing about now until the first answer is there
  const chip = { ...told, checking: stored };
  const pot = end?.pot ?? live?.pot ?? run.amount_usd;
  // the pot's gain (marked) against SPY's from the same start, both read from the line's last point
  const vsSpy = (live ? pot - run.amount_usd : s.netUsd) - (end ? end.spy - run.amount_usd : 0);
  const spyPct = end ? ((end.spy - run.amount_usd) / run.amount_usd) * 100 : s.spyPct;
  // #719 (audit 2 8.1): the same gap against SPY held at the pot's own invested share each day, read from the same
  // point; only when the line carries it (the marked series with its exposure). The line above stays as it is.
  const same = end?.spyMatched;
  const vsSame = same !== undefined ? (live ? pot - run.amount_usd : s.netUsd) - (same - run.amount_usd) : null;
  const samePct = same !== undefined ? ((same - run.amount_usd) / run.amount_usd) * 100 : null;
  // Stakeholder, 16 Nov 2026: while a newer run is scheduled, an ended run's pot must not read as the current one.
  const ended = run.kind === "paper" && !open(run);
  const newer = ended ? runs.filter((r) => r.kind === "paper" && r.id !== run.id && r.created_at >= run.created_at
    && open(r)).sort((a, b) => b.created_at.localeCompare(a.created_at))[0] ?? null : null;

  const rows = holdingRows(live?.positions ?? {}, book, live?.live ?? live?.engine);
  const noteNow = run.kind === "paper" && !ended
    ? dailyNote(multiDayFrom(engineDetail(overview.heartbeat)), (events ?? []).filter((e) => e.run_id === null || e.run_id === run.id)) : null;
  const note = noteNow && showNote(noteNow) ? noteNow : null;
  // W-8 (#885): the running rule's own limits (the heartbeat's experiment row at the run's level), not the day rules'
  const runExps = runExperiments(run, overview.heartbeat);
  const runRule = runExps.find((e) => e.level === run.level) ?? runExps[0] ?? null;
  // S7-10 (#1650): the one end line (lib/endline); R5-APP-3: 100% is off; R58-WEB-2: of an ended run only the engine's own figure, its rule is not read here
  const e = runEnd(overview, run), endL = e && e.pct < 100 && !(ended && e.source !== "book") ? e : null;
  const allTime = pot - run.amount_usd;
  const src = live?.fresh?.kind ?? "none";
  // #604: one freshness rule for the pot, the holdings and the headlines (lib/freshness.ts); words only when not live
  const potFresh = run.kind === "paper" && !ended && !stored ? bookFreshness(live?.fresh, x.watching, x.pricesAt) : null;
  const rowsFresh = run.kind === "paper" && !ended && !stored ? holdingsFreshness(live, book?.session, x.watching, x.pricesAt) : null;
  const beat = overview.heartbeat.find((h) => h.process === "engine");
  const newsFresh = newsFreshness(beat?.detail, !chip.asleep);
  const next = homeNext({ run, detail: beat?.detail, engine: chip, held: book?.positions.length ?? 0, holds: book?.positions.map((p) => p.symbol), pending: overview.pending_commands,
    events: (events ?? []).filter((e) => e.run_id === null || e.run_id === run.id), calendar });
  const chartStart = range === "ALL" ? run.amount_usd : shown[0]?.pot ?? run.amount_usd;
  // S7-16: the chosen range's change, from the first point the chart shows to the pot now
  const rangeChange = range !== "ALL" && shown.length ? { usd: pot - chartStart, pct: changePct(pot, chartStart) || "0.0%", words: RANGE_WORDS[range] } : null;
  // W-4 (third audit): under the legend at every width, how much of the pot is in stocks and how much is cash (the SPY
  // line beside it is fully invested). The share of the pot on screen, from the same source as the pot (lib/marks.ts);
  // "at the last close" only when the pot is today's and the share could only be read from the last booked close.
  const inv = run.kind === "paper" ? investedShare(book, live, overview) : null;
  const caption = run.kind === "paper" ? chartCaption(c.filter((p) => !p.live).length, inv?.share ?? null,
    inv?.at === "close" && src !== "close" && src !== "none", sameAll, ended) : null;
  return { daily, curve: c, live, end, spyAt, ranges, range, shown, shownBelow, sameAll, chip, pot, vsSpy, spyPct, vsSame, samePct, ended, newer, rows, note, runRule, endL, allTime, src, potFresh, rowsFresh, newsFresh,
    next, chartStart, rangeChange, caption, book };
}
