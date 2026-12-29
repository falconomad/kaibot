// Help ("How kaibo decides") in words, for both apps (pages/HowItDecides.tsx, the phone app's HelpScreen).
import { NAME } from "../brand/brand";
import { type StopFacts, keepsStops, salesLine } from "./stopfacts";
import { FAILSAFE_NONE, FAILSAFE_TEXT, stopSection } from "./stopwords";
import { TEST_PHASE } from "./explain";

/** What the news check does: it only watches (the shadow review, as Safety says), or it acts, when the newest review the
 *  engine reported is one that may hold back a buy (`multi_day_review`). Audit 8, W8-7. */
export type NewsMode = "watches" | "acts";
export function newsMode(events: { type: string; ts: string }[] | undefined): NewsMode {
  const last = (events ?? []).filter((e) => e.type === "multi_day_review" || e.type === "multi_day_review_shadow").sort((a, b) => Date.parse(b.ts) - Date.parse(a.ts))[0];
  return last?.type === "multi_day_review" ? "acts" : "watches";
}

export function steps(f: StopFacts, news: NewsMode = "watches"): { h: string; /** the page's one line; the full text is in the sheet */ s: string; p: string[] }[] {
  return [
    { h: "1. It looks at yesterday's closing prices", s: "Until they are in, it makes no new decision. Sales go on. Never a later price.", p: [
      `After each close ${NAME} fetches the day's closing prices for the stocks it follows. Until they are in, it makes no new decision. ${salesLine(f)}`,
      "It uses only prices that were known at the time of the decision, never a later one." ] },
    { h: "2. One rule picks the stocks", s: "The standard rule, Trend momentum, holds the strongest steady uptrends. A language model never picks a stock, a price, a size, a stop or the moment to sell.", p: [
      "The standard rule is Trend momentum: it holds the stocks with the strongest steady uptrends and replaces them as the list changes. A run with a rule of your own follows that one instead. A rule decides on its set days, not every day.",
      "The rule is a written formula. A language model never picks a stock, a price, a size, a stop or the moment to sell." ] },
    { h: "3. Fixed limits decide how much", s: "If a check fails, the order is made smaller or not sent. The engine can only tighten the limits.", p: [
      // #1334 g: the live rule's limits (W4-05), not the retired day rules' daily stop
      "Every order passes a set of checks before it can go out: how much one stock may take of the pot, how much one sector and the whole book may hold, and how far the book may fall from its peak before the rule ends. Your level sets these, or your own rule where it has its own.",
      "If a check fails, the order is made smaller or not sent. The limits can only be tightened, never loosened by the engine." ] },
    news === "watches" ? { h: "4. A language model reads the news", s: "It only watches for now: its opinion is recorded and changes no order.", p: [
      "Before the open a language model reads the news of the planned buys and says which it would hold back or halve. For now it only watches: the plan and the orders are the same with it or without it. Its opinions are recorded, to judge them later.",
      "It never picks a stock, a price, a size, a stop or the moment to sell." ] }
    : { h: "4. A reviewer can only say no", s: "A language model reads the news. It may hold back a buy or halve it, nothing else.", p: [
      "Before the open a language model reads the news of the planned buys. It may hold back a buy or halve it, and nothing else. Its verdicts are recorded either way." ] },
    { h: "5. Orders go out near the close", s: "What has not filled by the close expires.", p: [
      "The day's buys and sells are sent shortly before the market closes, so they trade near the closing price. An order the market does not fill by the close (16:00 ET, 13:00 ET on a short day) expires, and the next session decides again." ] },
    (() => {
      const s = stopSection(f);
      return { h: s.h, s: "Portfolio shows it for each stock.", p: [...s.p,
        // "the book's end rule": what this page said as "the stop line", which next to the words "stop order" read as a
        // per-stock stop; it is the book's line (lib/multiday.bookLine, measured on confirmed prices since #527)
        "The book's end rule and the P&L use confirmed closing prices. Live prices on screen are from one exchange and are for watching only."] };
    })(),
    { h: "7. When something is off, it stops buying", s: "If its books and the broker disagree, new buys stop.", p: [
      `If its books and the broker disagree, its clock and the broker's differ, the paper account holds something ${NAME} did not place, or a limit is hit, ${NAME} stops new buys. It keeps selling by its rule${keepsStops(f)}. A halt shows as a red line on every page.`,
      `${FAILSAFE_TEXT}${f.byDesign.length ? ` ${FAILSAFE_NONE}` : ""}` ] },
  ];
}

/** Each step's hue and icon. */
export const LOOK: ["blue" | "cyan" | "violet" | "amber" | "green", "cal" | "trend" | "gauge" | "eye" | "clock" | "list" | "safety"][] = [["blue", "cal"], ["cyan", "trend"], ["violet", "gauge"], ["amber", "eye"], ["cyan", "clock"], ["violet", "list"], ["green", "safety"]];
/** The words the app uses (content_guide.md). */
export const WORDS: [string, string][] = [
  ["Below peak", "how far the pot is under its highest close."],
  ["Idea tested", "one rule tested; each one raises the pass mark."],
  ["Side run", "a second profile, simulated each evening, never sent to Alpaca."],
  ["Profile", `how much you choose: ${NAME} default, Guided, Flexible or Custom.`],
];

export const HELP_LEAD = `How ${NAME} decides`;
export const HELP_FOOT = `Paper trading only: simulated money, a paper account at the broker. ${TEST_PHASE.text}`;
