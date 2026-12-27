// Audit loop, round 31: what the database answers (0133) over the real engine's rows on the evening of trims and price exits, and what both apps say of
// them. The answers are the database's own: tests/test_audit_loop_31_0133_sql.py checks that they still are.
import rows from "./testkit.auditloop31.rows.json";
import { parseBook } from "./lib/book";

type Json = Record<string, unknown>;
interface Answers { plan: unknown; book: Json; tape: Json[]; closed: Json[] }
const NOW: Record<string, string> = { "trims.sent": "2026-12-16T20:52:30Z", "trims.evening": "2026-12-16T22:00:00Z", "trims.end": "2026-12-17T22:00:00Z", "exits.sent": "2026-12-23T20:52:30Z", "exits.end": "2026-12-23T22:00:00Z" };
export type Moment = keyof typeof NOW & string;
/** The pages' queries of run 7 at one moment; `change`: something in the answers that is changed by hand. */
export function evening(at: Moment, change: (a: Answers) => void = () => undefined) {
  const [name, when] = at.split(".") as ["trims" | "exits", string], c = rows[name] as unknown as { answers: Record<string, Answers>; events: { ts: string; type: string; payload: Json }[] }, now = NOW[at];
  const a = JSON.parse(JSON.stringify(c.answers[when])) as Answers; change(a);
  const events = c.events.filter((e) => new Date(e.ts) <= new Date(now)).map((e, i) => ({ id: i + 1, run_id: 7, ...e })).reverse();
  return { now, tape: a.tape, seeds: [{ key: ["health"], data: { now, events, heartbeat: [], halts: [], pending_commands: [], deadman: { armed: true, jobs: [], runs: [] } } }, { key: ["md-plan", 7], data: a.plan }, { key: ["book", 7], data: parseBook(a.book, 7) },
    { key: ["trades", 7, 0], data: { total: 0, rows: [] } }, { key: ["tape", 7], data: { pages: [a.tape], pageParams: [undefined] } }, { key: ["md-sold", 7, 50], data: a.closed }] };
}
/** CAT's 27 shares, to be sold: only 10 went. */
const part = (a: Answers) => { a.tape = a.tape.map((x) => (x.symbol === "CAT" ? { ...x, qty: 10 } : x)); a.closed = []; };
const partHeld = (a: Answers) => { part(a); (a.book.positions as Json[]).push({ ...(a.book.positions as Json[])[0], symbol: "CAT", qty: 17 }); };
/** the moment, the stock, the day of its sale, why it was sold, whether its result is under Closed */
export const WHY: [Moment, string, string, string, boolean, ((a: Answers) => void)?][] = [
  ["trims.sent", "GOOGL", "2026-12-16", "trimmed to its size", false], ["trims.sent", "CAT", "2026-12-16", "fell out of the top ranks", true],
  ["trims.evening", "V", "2026-12-16", "trimmed to its size", false], ["trims.evening", "CAT", "2026-12-16", "fell out of the top ranks", true],
  ["trims.end", "KO", "2026-12-17", "trimmed to its size", false], ["trims.end", "GOOGL", "2026-12-16", "trimmed to its size", false],
  ["exits.sent", "LLY", "2026-12-23", "take profit: half sold", false], ["exits.sent", "KO", "2026-12-23", "longest time held", true],
  ["exits.end", "LLY", "2026-12-23", "take profit: half sold", false], ["exits.end", "AMZN", "2026-12-18", "stop loss", true], ["exits.end", "GOOGL", "2026-12-17", "longest time held", true],
  ["trims.sent", "CAT", "2026-12-16", "fell out of the top ranks", false, part], ["trims.evening", "CAT", "2026-12-16", "fell out of the top ranks", false, partHeld]];
export const TO_CLOSED = "The result of the holding is under";
const AT = { trims: "Wed 16 Dec", exits: "Wed 23 Dec" };
const up = (a: Answers) => { for (const o of (a.plan as { rules: { orders: Json[] }[] }).rules[0].orders) if (o.symbol === "XOM") o.action = "resize"; };
/** R31-APP-1, "At the close of ...": the moment, its day, and for each stock its line and its tag. */
export const CLOSE: [Moment, string, [string, string, string][], ((a: Answers) => void)?][] = [
  ["trims.sent", AT.trims, [["CAT", "Sell all 27 shares · fell out of the top ranks", "filled"], ["GOOGL", "Sell 11 shares", "5 of 11 sold so far"], ["NVDA", "Sell 12 shares", "refused by the broker"], ["V", "Sell 6 shares", "filled"]]],
  ["trims.evening", AT.trims, [["CAT", "Sell all 27 shares · fell out of the top ranks", "filled"], ["GOOGL", "6 shares not filled · expired at the close", "5 of 11 sold"], ["KO", "19 shares not filled · expired at the close", "not filled"], ["NVDA", "Sell 12 shares", "refused by the broker"], ["V", "Sell 6 shares", "filled"]]],
  ["exits.sent", AT.exits, [["KO", "Sell all 63 shares · longest time held", "filled"], ["LLY", "Sell 3 shares · take profit", "filled"], ["AMZN", "Buy 22 shares · bought at the close of Wed 23 Dec", "filled"]]],
  ["exits.end", AT.exits, [["V", "Sell all 19 shares · longest time held", "filled"], ["LLY", "Sell 3 shares · take profit", "filled"], ["AMZN", "Buy 22 shares · bought at the close of Wed 23 Dec", "filled"], ["XOM", "Buy 52 shares · bought at the close of Wed 23 Dec", "filled"]]],
  ["exits.end", AT.exits, [["XOM", "Buy 52 shares · bought at the close of Wed 23 Dec", "filled"]], up]];
