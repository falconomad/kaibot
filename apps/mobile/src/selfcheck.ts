// The trading day, the market's hours and every amount come from the phone's own date and number functions, and each phone
// has its own. Nothing outside a phone can prove them (Hermes runs neither on the build machine nor in CI), so the app asks
// itself at start: fixed moments with one right answer. A difference is said on every page; nothing is switched off, because
// Pause buying and Sell everything do not depend on it.
import { etToday } from "@kaibot/shared/derive";
import { marketHours } from "@kaibot/shared/engineclock";
import { clock, dateWord, money } from "@kaibot/shared/fmt";

const real = { today: etToday, open: (d: Date) => marketHours(d), clock: (d: Date) => clock(d, "Europe/Berlin"), date: (s: string) => dateWord(s, new Date("2026-06-01T12:00:00Z")), money };
/** What this phone answers wrongly: "day 12/23/2026 for 2026-12-23". Empty when all is well. */
export function differs(mine: Partial<typeof real> = {}): string[] {
  const f = { ...real, ...mine }, at = (s: string) => new Date(s);
  const asked: [string, () => unknown, unknown][] = [
    ["day", () => f.today(at("2026-12-23T17:00:00Z")), "2026-12-23"],
    ["day before midnight", () => f.today(at("2026-12-23T04:59:00Z")), "2026-12-22"],
    ["day in summer", () => f.today(at("2026-07-01T04:00:00Z")), "2026-07-01"],
    ["before the open", () => f.open(at("2026-12-23T14:29:00Z")), false],
    ["at the open", () => f.open(at("2026-12-23T14:30:00Z")), true],
    ["at the close", () => f.open(at("2026-12-23T21:00:00Z")), false],
    ["at the summer open", () => f.open(at("2026-07-01T13:30:00Z")), true],
    ["clock", () => f.clock(at("2026-12-23T05:05:00Z")), "06:05 (00:05 ET)"],
    ["date", () => f.date("2026-12-23"), "Wed 23 Dec"],
    ["amount", () => f.money(1234567.891), "$1,234,567.89"],
  ];
  return asked.flatMap(([name, ask, right]) => {
    let got: unknown;
    try { got = ask(); } catch (e) { got = `error ${e instanceof Error ? e.message : String(e)}`; }
    return got === right ? [] : [`${name} ${String(got)} for ${String(right)}`];
  });
}
let kept: string[] | undefined;
/** Asked once, at the first page. */
export const oddities = () => kept ??= differs();
