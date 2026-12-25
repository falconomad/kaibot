// The longer sentences about stop orders (lib/stopfacts.ts has the facts and the rule for them): only Help and Safety say them,
// so they are not in the first load. Pure: unit-tested in stopfacts.test.tsx.
import { NAME } from "../brand/brand";
import { NO_END } from "./rule";
import { type StopFacts, allByDesign, atDecision, holdingsLine, pctText, stocks } from "./stopfacts";

/** The book's end rule in one sentence: the protection a rule without stop orders has. */
export function endLine(f: StopFacts): string {
  if (f.endPct !== null && f.endPct >= 100) return NO_END;
  return `The book as a whole has an end rule instead: if it falls ${f.endPct !== null ? pctText(f.endPct) : "too far"} from its peak, ${NAME} sells all of it and buys no more in this run.`;
}

/** "How kaibo decides", step 6: the heading and its paragraphs, for the holdings as they are. */
export function stopSection(f: StopFacts): { h: string; p: string[] } {
  const where = "Positions shows it for each stock.";
  if (!f.known && !f.unbooked)
    return { h: "6. A stop order at the broker depends on the rule", p: [
      `This page could not read the holdings just now, so it does not say whether stop orders are at the broker. ${where}`] };
  if (f.unbooked || f.n === 0) {
    const rule = f.ruleExit === "target_list" ? ` The rule running now keeps no stop order at the broker: it sells a stock by its list, ${atDecision(f)}.`
      : f.ruleExit === "broker_stop" ? " The rule running now keeps a stop order at the broker for each stock it buys." : ` ${where}`;
    return { h: "6. A stop order at the broker depends on the rule", p: [`${f.unbooked ? "This run's first close is not booked yet, so this page does not say which stocks it holds." : `${NAME} ${f.sold ? "holds no stocks now" : "held no stocks at the last close"}.`}${rule}`,
      ...(f.ruleExit === "target_list" ? [endLine(f)] : [])] };
  }
  if (allByDesign(f))
    return { h: "6. This rule keeps no stop order at the broker", p: [
      `${NAME} keeps no stop order at the broker for the ${stocks(f.n)} it holds now. That is how the rule is written: it sells a stock by its list, ${atDecision(f)}${f.prices ? "" : ", and not at a price"}.`,
      endLine(f)] };
  if (f.resting.length === f.n)
    return { h: "6. Every stock it holds has a stop order at the broker", p: [
      `${f.n === 1 ? "The stock it holds now has" : `Each of the ${f.n} stocks it holds now has`} a stop order waiting at the broker. A stop order stays there when the engine, the Mac or this dashboard is down.`] };
  return { h: "6. Some of the stocks it holds have a stop order at the broker", p: [`${holdingsLine(f)} ${where}`,
    ...(f.byDesign.length ? [endLine(f)] : [])] };
}

/** "How kaibo decides", step 7: what the watchdog and the safety net do while the engine is silent (engine/failsafe.py,
 *  migration 0019). A description of the design, not of an order that exists now. */
export const FAILSAFE_TEXT = `A backup guard on the same Mac watches ${NAME}. If ${NAME} goes silent while the market is open, `
  + "the backup guard cancels buys that have not filled. It puts an emergency stop order, 10% below the last price, only under stocks whose rule was tested with stop orders. "
  + "A last-resort stop in the database does the same when the Mac is off.";
/** For a rule without stop orders (engine/failsafe.wants_stop, migration 0094; #1539): nothing is placed for it. */
export const FAILSAFE_NONE = `The rule running now was not: it sells by its list, so its stocks get no emergency stop and wait until ${NAME} runs again.`;
