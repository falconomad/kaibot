// The start footer (profiles_v1.md section 3.2) in words: the pot field, what a main run sells and ends, why the button
// waits. Shared by the web's StartFooter and the phone app's, so the warning before a run is replaced is one text.
import { useState } from "react";
import { NAME } from "../brand/brand";
import { money, timeBoth } from "../lib/fmt";
import { BOOK_LEVELS } from "../lib/model";
import { engineDetail } from "../lib/experiment";
import { startsRetired } from "../lib/retired";
import { byDigits, typedNumber } from "../lib/typednumber";
import { startLabel, stocksWord } from "../lib/startrun";
import type { ProfileStart, RunRole } from "./useStart";
import { wasRefused } from "../lib/errorwords";
import { said } from "../lib/writes";

export const POT_RANGE = "paper dollars, $1,000 to $100,000";
export const clampPot = (v: number) => Math.min(100000, Math.max(1000, Math.round(v / 500) * 500));
/** What is typed in the pot field as an amount, exactly as typed; nothing typed, or nothing that reads as an amount, is null, never an
 *  amount nobody chose. It is never changed for her: one outside the range or with cents is refused in words (audit 8, W8-8; R20-APP-1). */
export const typedPot = (text: string) => typedNumber(text) || null;
const inRange = (v: number) => Number.isInteger(v) && v >= 1000 && v <= 100000;
export const potText = (amount: number | null) => (amount === null ? "" : money(amount).replace(".00", ""));

/** The pot field of the web and the phones. R20-APP-1: a point or comma she typed stays as she typed it until she leaves the
 *  field (redrawn without it after every key, 1000,00 became $100,000). An amount of digits alone is written as "$1,000" at once.
 *  `change` says whether it wrote the text anew. */
export function usePotText(amount: number | null, setAmount: (n: number | null) => void) {
  const [typed, setTyped] = useState("");
  const text = typed && typedPot(typed) === amount ? typed : potText(amount);
  const put = (n: number | null, own = "") => { setTyped(own); setAmount(n); };
  return { text, step: (by: number) => put(clampPot((amount ?? 0) + by)), leave: () => { if (amount !== null && inRange(amount)) setTyped(""); },
    change: (now: string, pasted = false) => {
      const anew = byDigits(text, now, pasted);
      if (anew) put(Number(now.replace(/\D/g, "")) || null); else put(typedPot(now), now);
      return anew;
    } };
}

/** R15-APP-6: under the pot field. A run of $1,000 bought nothing at all in the audit: kaibo buys whole shares, and a share that costs more
 *  than its part of the pot is left out. The number is the level's own most for one stock (lib/model BOOK_LEVELS); a
 *  Custom rule has its own, so none is named. Null for a pot that is not small. */
const SMALL = 5000;
export function smallPot(amount: number | null, i: { kind: string; settings: Record<string, unknown> }): string | null {
  if (amount === null || !inRange(amount) || amount >= SMALL) return null;
  const pct = i.kind === "custom" ? null : (BOOK_LEVELS[i.settings.level as keyof typeof BOOK_LEVELS] ?? BOOK_LEVELS.balanced).namePct;
  return `A small pot may buy few stocks, or none: ${NAME} buys whole shares only${pct === null ? ", and leaves out a stock whose share costs too much for the pot." : `, for at most ${potText(amount * pct / 100)} a stock (${pct}% of the pot), often less.`}`;
}

/** Side run or main run, and nothing chosen without her seeing it. While a run is in progress the side run is the first
 *  choice (a main run sells). With none in progress, or while that is not known, she chooses when both are possible (null).
 *  It never moves to the main run by itself; her own choice stays. */
export function useRole(s: ProfileStart): [RunRole | null, (r: RunRole) => void] {
  const [mine, setRole] = useState<RunRole | null>(null);
  const [offered, setOffered] = useState(s.sideLive); // offered once: losing the answer does not choose the main run
  if (s.sideLive && !offered) setOffered(true);
  return [mine ?? (!offered ? "main" : s.current ? "side" : null), setRole];
}

export function startView(s: ProfileStart, role: RunRole | null, disabled = false, filterOff = false, /** the rule the run would use (null: not known) */ rule: string | null = null) {
  const replacing = !!s.current && role === "main";
  /** whether a run is in progress is not known: a main run could sell it, so none starts */
  const unsure = role === "main" && !s.current && !s.runsKnown;
  const pot = s.amount !== null && inRange(s.amount) ? ` · ${potText(s.amount)}` : "", off = `${pot}${filterOff ? " · filter off" : ""}`;
  const held = s.held;
  const since = !!held && s.since;
  const what = held && held.stocks && since
    ? `This sells everything your current run holds as soon as the market is open, and ends that run for good. At the last close it held ${stocksWord(held.stocks)} (about ${money(held.invested)}).`
    : held && held.stocks
    ? `This sells all ${stocksWord(held.stocks)} of your current run (about ${money(held.invested)}) as soon as the market is open, and ends that run for good.`
    : held ? `This ends your current run for good. ${s.fresh ? "It holds no stocks now." : "At the last close it held no stocks. Anything bought since is sold too."}`
    : s.unread ? `${NAME} can't read what your current run holds right now. Starting sells everything it holds and ends that run for good.`
    : "Loading what your current run holds…";
  const e = s.start.error;
  /** R21-APP-3: answered, its key is used up: a press while the next page is on its way would start a second run. A failed one can be pressed again */
  const sending = s.start.isPending || s.start.isSuccess;
  return {
    replacing,
    /** R17-APP-2: a main run on a retired rule buys nothing; a side run is played on past days */
    retired: role === "main" ? startsRetired(engineDetail(s.health?.data?.heartbeat), rule) : null,
    /** both are possible, or a run is in progress (then an unavailable side run is shown greyed) */
    choice: !!s.current || s.sideLive,
    blocked: disabled || !role || unsure || sending || (replacing && !held && !s.unread) || s.amount === null || !inRange(s.amount) || !!s.waiting || (role === "side" && !s.sideLive),
    /** the button names what is sent, the amount too */
    button: sending ? "Queuing…" : replacing ? `${startLabel(held, true, since)}${pot}` : !role ? "Start" : role === "side" ? `Start as a side run${off}` : `Start as the main run${off}`,
    side: s.current && !s.sideLive ? "Side runs, simulated each evening next to your main run: coming soon."
      : !role ? "Choose where it runs: Side run or Main run."
      : role === "side" ? `Simulated, not sent to Alpaca, not tested. ${s.current ? "Your main run stays as it is." : "No main run is started."}` : null,
    /** the runs can't be read (`again`: ask once more), or are still loading */
    unsure: !unsure ? null : { again: s.runs.isError, text: s.runs.isError ? `${NAME} can't read your runs right now, so it can't say what a main run would sell.` : "Checking whether a run is in progress…" },
    /** [the bold part, the rest] */
    warn: replacing ? [what, held || s.unread ? " Its record stays readable; it cannot be resumed." : ""] as const : null,
    waiting: s.waiting ? [`A new run is already waiting for ${NAME}`, ` (sent ${timeBoth(s.waiting.ts)}). It starts when ${NAME} picks it up; a second one is not sent.`] as const : null,
    error: s.start.isError ? wasRefused(e) ? `The run was not started: ${(e as unknown as Error).message}.` : said(e, `The new run was not confirmed: ${e instanceof Error ? e.message : String(e)}. Press again to retry; the same request is queued only once.`) : null,
    needPot: s.amount !== null && !inRange(s.amount) ? `The pot must be $1,000 to $100,000.${Number.isInteger(s.amount) ? "" : " Whole dollars only, without cents."}` : s.amount === null && !(s.current && s.book.isPending) ? "Type the pot to start with: $1,000 to $100,000." : null,
    when: s.current || role !== "main" || unsure ? null : `${NAME} starts it at the next open. If the market is open now, it starts within a few minutes.`,
  };
}
