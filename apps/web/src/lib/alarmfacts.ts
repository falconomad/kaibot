// R17-QA-3: two critical events of the engine that need the owner and that no check-in carries, as rows of Safety's "Needs a look"
// (web and phones): a stop that could not be judged two evenings in a row, and a run that ended before a merger or a spin-off could be
// checked. The push says the same (0128 kaibot.notify_safety_text). Pure; loaded with Safety's page.
import { NAME } from "../brand/brand";
import type { Health, Run } from "./api";
import { ruleName } from "./explain";
import { unjudged } from "./eventcause";
import { day, dateEt } from "./fmt";
import type { StatusFact } from "./statusrows";
import { refusedSales } from "./refusedsales";
import type { StopFacts } from "./stopfacts";

type Ev = Health["events"][number];
const newest = (es: Ev[]) => es.reduce<Ev | null>((a, b) => (a && Date.parse(a.ts) >= Date.parse(b.ts) ? a : b), null);
const text = (v: unknown) => (typeof v === "string" && v.trim() ? v : null);
const isDay = (v: unknown): v is string => typeof v === "string" && /^\d{4}-\d\d-\d\d$/.test(v) && !Number.isNaN(Date.parse(v));

/** A stop is said once for as long as it lasts and nothing says that it is over, so its row names the evening, and goes with the stock
 *  or the run. A stock counts as sold only where the book was read (`stops.known`). */
function unjudgedFact(events: Ev[], run: Run, stops: StopFacts): StatusFact[] {
  if (run.kind !== "paper" || !["scheduled", "running", "paused"].includes(run.status)) return [];
  const held = stops.known ? new Set([...stops.resting, ...stops.rearming, ...stops.missing, ...stops.byDesign]) : null;
  const last = new Map<string, Ev>(); // the newest event of each stock
  let blank: Ev | null = null;
  for (const e of [...events].sort((a, b) => Date.parse(a.ts) - Date.parse(b.ts))) {
    if (e.type !== "stop_not_judged" || e.run_id !== run.id) continue;
    const s = unjudged(e.payload);
    for (const x of s) last.set(x, e);
    if (!s.length) blank = e;
  }
  const names = [...last.keys()].filter((s) => !held || held.has(s)).sort(), e = newest([...names.map((s) => last.get(s)!), ...(blank ? [blank] : [])]);
  if (!e) return [];
  const on = (x: Ev) => (isDay(x.payload?.session) ? day(x.payload.session) : dateEt(x.ts)), who = names.join(", ") || "a stock this run holds";
  const why = names.map((s) => { const x = last.get(s)!, w = text((x.payload!.stocks as Record<string, unknown>)[s]); return `${s}, ${on(x)}${text(x.payload!.strategy) ? `, ${ruleName(x.payload!.strategy as string)}` : ""}${w ? `: ${w}` : ""}`; });
  return [{ key: "unjudged", tone: "breach", title: "A stop loss or take profit could not be checked", text: `${names.join(", ") || "A stock"} · evening of ${on(e)}`, more: "needs you", body: [
    { p: `Two evenings in a row the day's prices could not be used to check the stop loss or take profit of ${who}. ${NAME} sold nothing on a guess. It tries again every evening. It says this once for as long as it lasts, so this page cannot tell when it is over.` },
    { p: `What you can do: look at the price of ${names.length === 1 ? names[0] : names.length ? "these stocks" : "the stock"} yourself. The only sale you can start here is Sell everything: it sells all stocks and ends the run. A sale by hand at Alpaca would make the books differ, and new buys would stop.` },
    ...why.map((p) => ({ p, muted: true, small: true, hint: "engine note" }))] }];
}

/** R49-WEB-1: a refused sale, for as long as the stock is held. The engine's check-in carries only the buys still to be made. */
function refusedFact(events: Ev[], run: Run, stops: StopFacts): StatusFact[] {
  if (run.kind !== "paper" || !["running", "paused"].includes(run.status)) return [];
  const r = refusedSales(events.filter((e) => e.run_id === run.id));
  const held = stops.known ? new Set([...stops.resting, ...stops.rearming, ...stops.missing, ...stops.byDesign]) : null;
  const names = r?.names.filter((s) => !held || held.has(s)) ?? [];
  if (!r || !names.length) return [];
  const list = names.join(", ");
  return [{ key: "refused", tone: "breach", title: `The broker refused the sale of ${list}`, text: day(r.session), more: "tried again next session", body: [
    { p: `${NAME} tried to sell ${list} through the whole send window of ${day(r.session)} and the broker refused each time. ${NAME} still holds ${names.length > 1 ? "them" : "it"} and tries again near the close of the next trading day.` },
    ...(r.why ? [{ p: r.why, muted: true, small: true, hint: "the broker's words" }] : [])] }];
}

/** The end of a run is said on that run only: the one on the page, or the one the other pages show (a notification's own). */
function endedFact(events: Ev[], run: Run, viewed: Run | null | undefined): StatusFact[] {
  return [run, ...(viewed && viewed.id !== run.id ? [viewed] : [])].flatMap((r): StatusFact[] => {
    const e = newest(events.filter((x) => x.type === "run_ended_unchecked" && x.run_id === r.id));
    if (!e) return [];
    const p = e.payload, left = p?.ledger_shares && typeof p.ledger_shares === "object" && !Array.isArray(p.ledger_shares) ? Object.entries(p.ledger_shares).filter(([s]) => /\w/.test(s)).sort(([a], [b]) => (a < b ? -1 : 1)) : [];
    const books = left.map(([s, q]) => (typeof q === "number" && Number.isFinite(q) ? `${q} ${s}` : s)).join(", "), why = text(p?.why);
    return [{ key: `unchecked-${r.id}`, tone: "breach", title: "A run ended before a merger or spin-off could be checked", text: `${r.id === run.id ? "This run" : "The run the other pages show"}, ${dateEt(e.ts)}`, more: "needs you", body: [
      { p: `The run waited one full session, and what a merger, a spin-off or a new ticker did to its stocks still could not be checked or booked. Then it ended. Nothing was booked on a guess, so its books may differ from the paper account.${books ? ` Still in its books: ${books}.` : ""}` },
      { p: "What you can do: compare the shares and the cash in the Alpaca paper account with this run, and sell there what is left of it." },
      ...(why ? [{ p: why, muted: true, small: true, hint: "engine note" }] : [])] }];
  });
}

export const alarmFacts = (o: { events: Ev[]; run: Run; viewed?: Run | null; stops: StopFacts }): StatusFact[] => [...refusedFact(o.events, o.run, o.stops), ...unjudgedFact(o.events, o.run, o.stops), ...endedFact(o.events, o.run, o.viewed)];
