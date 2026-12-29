// #1323 (UI-05, audit 5 section 5.11): what the run's two controls say. "Sell everything and end the run" confirms in a
// sheet that names the count, the value and the real time the sales go out; "Pause buying" leaves a receipt. Labels
// only: the commands sent are the same (`flatten_and_stop`, `pause`, `resume`). Pure: unit-tested in controlwords.test.ts.
import type { Heartbeat, Overview } from "./api";
import { lastPauseCommand } from "./pausewords";
import { addDays, closeMin, isTradingDay, OPEN_MIN } from "./nyse";
import { clock, dateWord } from "./fmt";
import { NAME } from "../brand/brand";
import type { TradingState } from "./tradingstate";
export * from "./pausewords";

/** Where the engine's state is not known; components/SafetyFallback.tsx says the same in its own copy (it is in the first load). */
export const CANT_TELL = `This page can't tell whether ${NAME} is running. The orders go out once it runs and the market is open.`;

const nyParts = (d: Date) => Object.fromEntries(new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York", year: "numeric", month: "2-digit",
  day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).formatToParts(d).map((p) => [p.type, p.value]));

/** Is the regular session open now (New York's calendar and hours, lib/nyse)? */
export function marketOpen(now: Date): boolean {
  const p = nyParts(now), day = `${p.year}-${p.month}-${p.day}`, min = Number(p.hour) * 60 + Number(p.minute);
  return isTradingDay(day) && min >= OPEN_MIN && min < closeMin(day);
}

/** The next regular open after `now`: the engine's own `next_open` when it sent one that is still ahead, else the next
 *  trading day of lib/nyse's calendar (a date only: its clock time is then said as "09:30 ET"). */
export function nextOpen(now: Date, beat?: Heartbeat | null): { iso: string | null; day: string } {
  const sent = beat?.detail?.next_open;
  if (typeof sent === "string" && Date.parse(sent) > now.getTime()) return { iso: sent, day: nyDay(new Date(sent)) };
  const p = nyParts(now);
  let d = `${p.year}-${p.month}-${p.day}`;
  const min = Number(p.hour) * 60 + Number(p.minute);
  if (!(isTradingDay(d) && min < OPEN_MIN)) d = addDays(d, 1);
  for (let i = 0; i < 10 && !isTradingDay(d); i++) d = addDays(d, 1);
  return { iso: null, day: d };
}
const nyDay = (d: Date) => { const p = nyParts(d); return `${p.year}-${p.month}-${p.day}`; };

/** Which run the two controls act on, in front of them on Safety: always said, by its name (W10-1). `viewed`: the run the other
 *  pages show, when it is another one. */
type Named = { id: number; label?: string | null };
export const runName = (r: Named) => r.label ?? `Run ${r.id}`;
/** The list of runs could not be read again, so a newer run may be in progress. The sale and Resume name their run and are refused
 *  for another one (migration 0110); a pause acts on whatever run is in progress. In front of the controls, and in the sale's question. */
export const unreadRun = (run: Named) => `Your runs couldn't be read again. If a new run has started since, Pause buying acts on that one, but Resume buying and Sell everything are only for ${runName(run)}.`;
export const unreadSale = (run: Named) => `Your runs couldn't be read again. This sale is only for ${runName(run)}: if a new run has started since, nothing is sold and this page tells you.`;
/** A command was refused because this run is over, and the list still can't be read (lib/rungone.ts): over what stands in then. */
export const goneRun = (run: Named) => `Your command for ${runName(run)} was not carried out: that run is no longer in progress. Your runs couldn't be read again, so these two controls are for the run in progress now.`;
export const controlsFor = (run: Named & { status: string }, viewed?: Named | null) =>
  `For ${runName(run)}, ${run.status === "scheduled" ? "the run that starts next" : "the run in progress"}.${viewed && viewed.id !== run.id ? ` The other pages show ${runName(viewed)}.` : ""}`;
/** In place of the controls. */
export const NO_LIVE_RUN = "No run is in progress now. Pause buying and Sell everything are here again with the next one.";
export const MAYBE_LIVE_RUN = "Your runs couldn't be read again: a new run may be in progress.";

export interface FlattenWords { title: string; what: string; when: string; ends: string; confirm: string;
  /** a new run waits for its start: what the sale then does */ behind: string | null }

/** The confirmation's sentences. `stocks` and `value` from the book (null: not known, because it still
 *  loads or, with `unread`, because it can't be read: the engine sells from its own books, so the sale never waits for
 *  the page's list, #1971); `since`: stocks may have been bought
 *  after the close the count is from (lib/startrun tradedSince), so no exact count is promised; `started` the run's first
 *  session; `state`: whether kaibo can send an order at all now (lib/tradingstate; audit 8, W8-3), so "now" is promised
 *  only then: a halt of new buys and a pause still sell; `zone` for tests. */
export function flattenWords(o: { newRun?: boolean; /** the run's name */ name?: string; stocks: number | null; value: number | null; unread?: boolean; since?: boolean; /** the count is what is held now, not the last close's (lib/startrun askHeld) */ fresh?: boolean; started: string | null; now: Date; beat?: Heartbeat | null; state?: Pick<TradingState, "kind"> | null; zone?: string }): FlattenWords {
  const { stocks, value } = o;
  const money = (v: number) => `$${Math.round(v).toLocaleString("en-US")}`;
  const what = stocks === null && o.unread ? `${NAME} can't read the holdings right now. It will still sell everything it holds.`
    : stocks === null ? `${NAME} will sell every stock of this run at the market price.`
    : stocks === 0 ? o.fresh ? "This run holds no stocks now." : "At the last close this run held no stocks. Anything bought since is sold too."
    : o.since ? `At the last close this run held ${stocks === 1 ? "1 stock" : `${stocks} stocks`}${value !== null ? ` (about ${money(value)})` : ""}. ${NAME} will sell everything it holds now, at the market price.`
    : `${NAME} will sell all ${stocks === 1 ? "1 stock" : `${stocks} stocks`}${value !== null ? ` (about ${money(value)})` : ""} at the market price.`;
  let when = "";
  if (stocks !== 0 || o.since) {
    const k = o.state?.kind, told = o.beat?.detail, open = marketOpen(o.now) && !(told?.state === "market_closed" && Date.parse(told.next_open ?? "") > o.now.getTime());
    if (k === "stopped") when = `${NAME} is stopped and can send no order now, not even a sale. The orders wait until it can trade again and the market is open.`;
    // also with the market closed: nothing says that it is back before the open
    else if (k === "not_running") when = `${NAME} is not running now. The orders wait, and go out once it runs and the market is open.`;
    else if (k === "offline" || k === "unknown") when = CANT_TELL;
    else if (open) when = "The market is open: the orders go out now, within about 10 seconds.";
    else {
      const n = nextOpen(o.now, o.beat);
      when = `The market is closed, so the orders go out at the next open: ${dateWord(n.day)}, ${n.iso ? clock(n.iso, o.zone) : "09:30 ET"}.`;
    }
  }
  return {
    title: "Sell everything and end this run?",
    what, when,
    behind: o.newRun ? `A new run is waiting to start: ${NAME} sells this run's stocks for it first. Sell everything is only for this run, so the new run still starts. To end that one too, press it again once it is shown here.` : null,
    ends: `This ends ${o.name ?? "the run"}${o.started ? `${o.name ? ", which" : " that"} started on ${dateWord(o.started)}` : ""}. It cannot be resumed.`,
    confirm: stocks && !o.since ? `Sell all ${stocks} and end the run` : stocks === null || o.since ? "Sell everything and end the run" : "End the run",
  };
}

export type PauseLine = { text: string; tone: "calm" | "warn" } | null;

/** The line under "Pause buying" / "Resume buying": sent, then applied (with the time the engine applied it when the
 *  page saw the change happen), and what pausing means for the rule. */
export function pauseLine(o: { paused: boolean; pending: Overview["pending_commands"]; sentAt: string | null; appliedAt: string | null; zone?: string }): PauseLine {
  const cmd = lastPauseCommand(o.pending);
  if (cmd) {
    const what = cmd.kind === "resume" ? "Resume" : "Pause";
    // #2119: nothing read since says what became of a resume (lib/commandstate.ts, rule g). True with or without an answer
    if (cmd.payload?.unsure) return { text: `${what} asked for ${clock(cmd.ts, o.zone)} · not known yet if buying is paused or on`, tone: "warn" };
    const back = (cmd.kind === "pause") === o.paused ? ""
      : cmd.kind === "resume" ? " · until then you can take it back: the run then stays paused"
      : " · until then you can take it back: buying then goes on";
    return { text: `${what} sent ${clock(cmd.ts, o.zone)} · waiting for the engine to apply it${back}`, tone: "warn" };
  }
  if (o.paused) {
    const when = [o.sentAt ? `sent ${clock(o.sentAt, o.zone)}` : null, o.appliedAt ? `applied by the engine ${clock(o.appliedAt, o.zone)}` : null].filter(Boolean).join(" · ");
    return { text: `Paused${when ? ` (${when})` : ""} · ${NAME} will not buy at the next decision · sales still happen`, tone: "calm" };
  }
  if (o.appliedAt) return { text: `Buying again (applied by the engine ${clock(o.appliedAt, o.zone)})`, tone: "calm" };
  return null;
}

