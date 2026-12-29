// Audit loop, round 30, R30-APP-1: kb_multiday_plan's answers (0133) over the real engine's rows, and what both apps say of them. The answers are the
// database's own: tests/test_audit_loop_30_0133_sql.py checks that they still are.
import rows from "./testkit.auditloop30.rows.json";

const level = rows.level.plans, sector = rows.sector.plans;
const answer = (r: object, over: object = {}) => ({ rules: [{ ...r, ...over }] });
const V = { ...sector.after, buy_candidates: ["V", "PG"] };
export interface Case { name: string; plan: unknown; /** the moment it is looked at */ now: string; line: string; sheet: string[]; never?: RegExp }
const EVENING = "2027-01-19T21:30:00Z", AFTER = "2027-01-20T21:30:00Z", NOV = "2026-11-25T21:30:00Z";
const WAITS = "COST is not bought while stocks are 54% of the pot and the limit is 30%.", NEEDED = /needed no orders|May buy|may buy/;
export const HELD30: Case[] = [
  { name: "the evening, with more in stocks than the new level allows", plan: answer(level.evening), now: EVENING, line: "sell none · no buys as it stands · orders at the close of Wed 20 Jan", sheet: [WAITS], never: NEEDED },
  { name: "after the send", plan: answer(level.after), now: AFTER, line: "no orders at the close of Wed 20 Jan · the limit for stocks was reached: COST", sheet: ["it had no orders at the close of Wed 20 Jan", "Not bought: COST. Stocks were 54% of the pot, the limit is 30%."], never: NEEDED },
  { name: "with a sale that week", plan: answer(level.sold), now: "2027-01-06T21:30:00Z", line: "sell AMZN · buy none · orders at the close of Wed 6 Jan · the limit for stocks was reached: COST", sheet: ["Not bought: COST. Stocks were 58% of the pot, the limit is 30%."] },
  { name: "a sector near its limit, in the evening", plan: answer(sector.evening), now: "2026-11-24T21:30:00Z", line: "sell none · may buy V · orders at the close of Wed 25 Nov", sheet: ["May buy, best first, as far as places and cash allow: V."] },
  { name: "the same after the send", plan: answer(sector.after), now: NOV, line: "no orders at the close of Wed 25 Nov · its sector was at the limit: V", sheet: ["it had no orders", "Not bought: V. The limit for one sector was reached."], never: NEEDED },
  { name: "a week in which the rule adjusts its sizes", plan: answer(level.resize), now: "2027-01-12T21:30:00Z", line: "sell none · may buy COST as far as the size changes make room · orders at the close of Wed 13 Jan", sheet: ["May buy, best first, as far as the size changes make room: COST."], never: /no buys as it stands|not bought/ },
  // from here on one thing in the database's answer is changed by hand
  { name: "a sector over its limit, and another stock that may be bought", plan: answer(sector.evening, { buy_candidates: ["V", "PG"], limits: [{ why: "sector", symbols: ["V"], max: 40 }] }), now: "2026-11-24T21:30:00Z",
    line: "sell none · may buy PG · orders at the close of Wed 25 Nov", sheet: ["as far as places and cash allow: PG.", "V is not bought while its sector is over the limit of 40%."] },
  { name: "the cash used up in the evening", plan: answer(level.evening, { buy_candidates: ["COST", "LLY", "UNH"], limits: [{ why: "cash", symbols: ["COST", "LLY"] }] }), now: EVENING,
    line: "sell none · no buys as it stands · orders at the close of Wed 20 Jan", sheet: ["COST, LLY are not bought while the cash is used up, apart from the reserve the rule keeps."], never: NEEDED },
  { name: "a stock it holds and wanted more of", plan: answer(level.after, { buy_candidates: [], limits: [{ why: "cash", symbols: ["KO"], add: true }] }), now: AFTER, line: "no orders at the close of Wed 20 Jan", sheet: ["it had no orders", "Not added to: KO. The cash was used up"], never: NEEDED },
  { name: "a reason this page does not know", plan: answer(V, { limits: [{ why: "tomorrow", symbols: ["V", "PG"] }] }), now: NOV, line: "no orders at the close of Wed 25 Nov · a limit was reached: V, PG", sheet: ["Not bought: V, PG. A limit of the rule left no room."], never: NEEDED },
  { name: "an older database, with a buy the decision had named", plan: answer(sector.after, { limits: undefined }), now: NOV, line: "no orders at the close of Wed 25 Nov", sheet: ["it had no orders at the close of Wed 25 Nov."], never: NEEDED },
  { name: "a decision that named none", plan: answer(sector.after, { limits: [], buy_candidates: [] }), now: NOV, line: "no orders at the close of Wed 25 Nov", sheet: ["it needed no orders at the close of Wed 25 Nov."] },
];
/** kaibot.limit_kind's words -> the sentence. */
export const SENTENCE: [string, string][] = [["stocks", "The limit for money in stocks was reached."], ["cash", "The cash was used up, apart from the reserve the rule keeps."], ["sector", "The limit for one sector was reached."], ["places", "All places for stocks were taken."],
  ["market", "The rule buys nothing while the market is weak."], ["loss", "The limit for a loss overnight was reached."], ["one", "The limit for one stock was reached."], ["trade", "Too little is traded for an order of this size."], ["data", "The price data was not complete."], ["other", "A limit of the rule left no room."]];
export const withLimit = (why: string) => answer(level.after, { limits: [{ why, symbols: ["COST"] }] });
