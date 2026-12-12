// The rule-card builder (decision 25, accepted by the owner on 12 Dec 2026; epic #1337, stories #1341 #1342 #1343).
// Screens R3 to R8 of the UI audit (audit5 section 6.7): pure model, no React, no network; unit-tested in rules.test.ts.
//
// What a rule is: five fields from a fixed grammar (decision 25 section 2 point 1) and one "Why should this work?" line
// (the hypothesis of the written test plan). There is NO field for price, size, stop or exit: those come from the
// level and risk/gate.py, as for the rule that trades today. Nothing here estimates a return or a trade count: a draft
// costs nothing and shows nothing (audit5 6.7, R4). Every figure on a result screen comes from the server's answer;
// where it has none, the screen says "not available yet".
import { NAME } from "../brand/brand";
import type { Level } from "./api";
import { levelLimits, pct1 } from "./rule";
import { dateWord } from "./fmt";

export const NOT_YET = "not available yet";
/** The owner's budget (decision 25 section 6, 12 Dec 2026): three frozen-and-submitted tests a calendar month. The
 *  server enforces it; this number is only the fallback for words while the server has not answered. */
export const BUDGET_PER_MONTH = 3;
/** The engine side (the runner) starts after the release of Wed 16 Dec 2026 (decision 25, status line). */
export const RUNNER_FROM = "2026-12-16";

// ---------------------------------------------------------------- the grammar

export type SignalId = "trend_12_1" | "above_200d" | "near_52w_high" | "calm";
export type Cadence = "weekly" | "monthly";
export type MarketFilter = "none" | "index_trend";
/** 1 = Monday ... 5 = Friday (the day whose close the decision follows). */
export type Weekday = 1 | 2 | 3 | 4 | 5;

export interface RuleFields {
  /** 1 Picks from: the S&P 500, or one of my lists (every ticker must pass the ticker check). */
  universe: "sp500" | "list";
  list: string | null;
  /** 2 Looks for: one or two from the fixed menu, in order (rank by the first, keep only those that pass the second). */
  signals: SignalId[];
  /** 3 Holds: buy from the top N; keep a stock until it falls below rank M (M >= N). */
  enterN: number;
  stayM: number;
  /** 4 Decides: weekly on a day, or monthly (first session of the month). */
  cadence: Cadence;
  weekday: Weekday;
  /** 5 Stays out when: never, or the S&P 500 is below its long (200-day) average. */
  filter: MarketFilter;
}

export const SIGNALS: { id: SignalId; title: string; sentence: string; short: string }[] = [
  { id: "trend_12_1", title: "Strongest 12-month trend", short: "the strongest 12-month trend (skipping the last month)",
    sentence: "Stocks that rose the most over the past year, not counting the last month." },
  { id: "above_200d", title: "Furthest above its 200-day average", short: "the furthest above their 200-day average",
    sentence: "Stocks trading furthest above their average price of the last 200 trading days." },
  { id: "near_52w_high", title: "Nearest its 52-week high", short: "the nearest to their 52-week high",
    sentence: "Stocks closest to their highest price of the past year." },
  { id: "calm", title: "Calmest", short: "the calmest (the smallest daily swings)",
    sentence: "Stocks with the smallest daily ups and downs over the past year." },
];
export const signalOf = (id: SignalId) => SIGNALS.find((s) => s.id === id)!;

export const ENTER_MIN = 10;
export const ENTER_MAX = 50;
export const STAY_MAX = 150;
/** A list needs at least this many accepted names to be a rule's universe (audit5 6.7, R4 field 1). */
export const LIST_MIN = 20;
export const WHY_MAX = 280;
export const NAME_MAX = 60;
export const WEEKDAYS: { day: Weekday; short: string; long: string }[] = [
  { day: 1, short: "Mon", long: "Monday" }, { day: 2, short: "Tue", long: "Tuesday" }, { day: 3, short: "Wed", long: "Wednesday" },
  { day: 4, short: "Thu", long: "Thursday" }, { day: 5, short: "Fri", long: "Friday" },
];

/** A new rule's starting values (audit5 6.7 R4 "Default"): S&P 500, no signal chosen yet, 30 / 54, weekly, no filter.
 *  Tuesday is the day the rule that trades today decides on. */
export const DEFAULT_FIELDS: RuleFields = { universe: "sp500", list: null, signals: [], enterN: 30, stayM: 54, cadence: "weekly", weekday: 2, filter: "none" };

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, Math.round(v)));

/** Keep a field set inside the grammar: N in 10..50, M in N..150, at most two distinct known signals, a list only with
 *  a name. Applied to everything read from the server or the device, so a stored oddity can never reach the screen. */
export function normalise(f: Partial<RuleFields> | null | undefined): RuleFields {
  const x = { ...DEFAULT_FIELDS, ...(f ?? {}) };
  const signals = [...new Set((Array.isArray(x.signals) ? x.signals : []).filter((s): s is SignalId => SIGNALS.some((k) => k.id === s)))].slice(0, 2);
  const enterN = clamp(Number(x.enterN) || DEFAULT_FIELDS.enterN, ENTER_MIN, ENTER_MAX);
  const stayM = clamp(Number(x.stayM) || DEFAULT_FIELDS.stayM, enterN, STAY_MAX);
  const weekday = ([1, 2, 3, 4, 5] as const).includes(Number(x.weekday) as Weekday) ? (Number(x.weekday) as Weekday) : 2;
  const universe = x.universe === "list" ? "list" : "sp500";
  return { universe, list: universe === "list" && typeof x.list === "string" && x.list ? x.list : null, signals, enterN, stayM,
    cadence: x.cadence === "monthly" ? "monthly" : "weekly", weekday, filter: x.filter === "index_trend" ? "index_trend" : "none" };
}

/** Toggle a signal: a third choice replaces the second (the menu allows one or two). */
export function toggleSignal(have: SignalId[], id: SignalId): SignalId[] {
  if (have.includes(id)) return have.filter((s) => s !== id);
  return have.length < 2 ? [...have, id] : [have[0], id];
}

/** N changed: M follows so that M >= N always holds. */
export const withEnter = (f: RuleFields, n: number): RuleFields => {
  const enterN = clamp(n, ENTER_MIN, ENTER_MAX);
  return { ...f, enterN, stayM: Math.max(f.stayM, enterN) };
};
export const withStay = (f: RuleFields, m: number): RuleFields => ({ ...f, stayM: clamp(m, f.enterN, STAY_MAX) });

// ---------------------------------------------------------------- the rule in words (R1's five lines)

export interface ListInfo { name: string; accepted: number; refused: string[]; checking: number }

const dayAfter = (d: Weekday) => (d === 5 ? "Monday" : WEEKDAYS[d].long);
const join = (xs: string[]) => (xs.length < 2 ? xs.join("") : `${xs.slice(0, -1).join(", ")} and ${xs.at(-1)}`);

/** "Your rule in words": the same five labels as the Rule page's card, so a frozen rule reads like the live one. */
export function readBack(f: RuleFields, list?: ListInfo | null): { label: string; text: string }[] {
  const picks = f.universe === "sp500"
    ? `the S&P 500 stocks that pass ${NAME}'s safety filters (at least $5, enough trading every day)`
    : f.list ? `the ${list ? `${list.accepted} accepted stocks` : "stocks"} of your list “${f.list}”, after ${NAME}'s safety filters`
    : "one of your lists (none chosen yet)";
  const [a, b] = f.signals.map(signalOf);
  const looks = !a ? "not chosen yet: pick one or two from the menu"
    : b ? `${a.short}; it keeps only stocks that are also ${b.short}` : a.short;
  const holds = `up to ${f.enterN} stocks, bought from the top ${f.enterN} of the list. It keeps a stock until it falls below rank ${f.stayM}`;
  const decides = f.cadence === "weekly"
    ? `once a week, after ${WEEKDAYS[f.weekday - 1].long}'s close. Orders go out near the close of the next session (${dayAfter(f.weekday)})`
    : "once a month, after the close of the month's first session. Orders go out near the close of the next session";
  const out = f.filter === "none" ? "never: it always picks, whatever the market does"
    : "the S&P 500 is below its 200-day average: then it buys nothing new and keeps what it holds";
  return [
    { label: "Picks from", text: picks }, { label: "Looks for", text: looks }, { label: "Holds", text: holds },
    { label: "Decides", text: decides }, { label: "Stays out when", text: out },
  ];
}

/** One sentence for the freeze sheet (R5): "Each week after Tuesday's close, from the S&P 500, hold ...". */
export function sentence(f: RuleFields): string {
  const when = f.cadence === "weekly" ? `Each week after ${WEEKDAYS[f.weekday - 1].long}'s close` : "Each month after its first session";
  const from = f.universe === "sp500" ? "from the S&P 500" : f.list ? `from your list “${f.list}”` : "from one of your lists";
  const [a, b] = f.signals.map(signalOf);
  const what = a ? ` with ${a.short.replace(/^the /, "the ")}` : "";
  const also = b ? ` that are also ${b.short}` : "";
  const filter = f.filter === "none" ? "No market filter." : "It buys nothing new while the S&P 500 is below its 200-day average.";
  return `${when}, ${from}, hold the ${f.enterN} stocks${what}${also}; keep each until it falls below rank ${f.stayM}. ${filter}`;
}

/** A name for a rule nobody named: "12-month trend, weekly". The owner can type her own. */
export function autoName(f: RuleFields): string {
  const a = f.signals[0] ? signalOf(f.signals[0]).title.replace(/^Strongest /, "").replace(/ its /, " ") : "New rule";
  return `${a.charAt(0).toUpperCase()}${a.slice(1)}, ${f.cadence}`;
}

/** The locked panel "kaibo sets these" (R4): each with its lock and one line of why. Values from the level. */
export function lockedRows(level: Level, endPct?: number | null): { label: string; value: string }[] {
  const l = levelLimits(level, endPct);
  return [
    { label: "How much of each stock", value: "from the level and each stock's daily swings" },
    { label: "Largest stock", value: `no stock above ${l.namePct}% of the pot` },
    { label: "Sector limit", value: `no sector above ${l.sectorPct}% of the pot` },
    { label: "Invested share", value: `up to ${l.capPct}% of the pot in stocks` },
    { label: "The stop line", value: `${NAME} ends a rule if the pot falls ${pct1(l.endPct)} below its peak` },
    { label: "Order type and time", value: "a market order near the close" },
  ];
}
export const LOCKED_WHY = `Why: these keep every rule inside the same limits, so a test judges the idea and not the size. They come from your level and ${NAME}'s safety checks.`;

// ---------------------------------------------------------------- what blocks a freeze

export interface Budget { limit: number; used: number; left: number; resetsOn: string | null }

/** Why "Freeze and test" cannot be used now, in words, or null. Order: the rule itself, then the list, then the budget,
 *  then the storage. */
export function freezeBlocker(f: RuleFields, why: string, list: ListInfo | null, budget: Budget | null, storage: boolean): string | null {
  if (!f.signals.length) return "Choose what the rule looks for first.";
  if (f.universe === "list") {
    if (!f.list) return "Choose one of your lists first.";
    if (!list) return "Checking your list…";
    if (list.checking) return `Checking ${list.checking} ticker${list.checking === 1 ? "" : "s"} of “${list.name}”…`;
    if (list.refused.length) return `“${list.name}” has a refused ticker (${join(list.refused.slice(0, 3))}${list.refused.length > 3 ? " and more" : ""}). Remove it in My lists first.`;
    if (list.accepted < LIST_MIN) return `A list needs at least ${LIST_MIN} accepted stocks; “${list.name}” has ${list.accepted}.`;
  }
  if (!why.trim()) return "Write one line on why this should work.";
  if (!storage) return "Freezing needs the rule storage, which is not ready yet. Your draft is kept.";
  if (budget && budget.left <= 0) return `No tests left this month. Next test available on ${budget.resetsOn ? dateWord(budget.resetsOn) : "the 1st"}.`;
  return null;
}

/** The first day of the next calendar month, as YYYY-MM-DD (when the budget comes back). */
export function nextMonth(now: Date): string {
  const y = now.getUTCFullYear(), m = now.getUTCMonth();
  return new Date(Date.UTC(m === 11 ? y + 1 : y, (m + 1) % 12, 1)).toISOString().slice(0, 10);
}

export const budgetLine = (b: Budget | null) =>
  b ? `Tests left this month: ${b.left} of ${b.limit}` : `Tests left this month: ${NOT_YET} (${BUDGET_PER_MONTH} a month)`;
export const BUDGET_WHY = [
  "Every test of an idea makes a lucky result more likely, so every test raises the pass mark for all your ideas.",
  `A small number a month keeps the pass mark meaningful. Drafts are free; only "Freeze and run the test" uses one.`,
];

// ---------------------------------------------------------------- stored rules and their results

export type RuleState = "draft" | "queued" | "testing" | "could_not_run" | "did_not_pass" | "passed" | "experiment" | "retired";

export interface Tile { label: string; value: string; note: string }
export interface Result {
  testedOn: string | null;
  /** after costs, against the same amount in SPY at the rule's own invested share, % a year */
  afterCosts: number | null;
  doubleCosts: number | null;
  luckLo: number | null; luckHi: number | null;
  /** the smallest edge this test could have seen, % a year */
  detectable: number | null;
  deepestFall: number | null; spyDeepestFall: number | null; investedAvg: number | null; tradesWeek: number | null;
  keptUnseenMonths: number | null; finalCheckUsed: boolean;
  missing: string | null;
  series: { d: string; rule: number; spy: number }[];
}
export interface StoredRule {
  id: string; name: string; state: RuleState; fields: RuleFields; why: string;
  createdAt: string | null; updatedAt: string | null; frozenAt: string | null;
  /** this rule's number among the owner's tested ideas (frozen rules only) */
  ideaNo: number | null;
  experimentEnds: string | null;
  result: Result | null;
  /** true when the rule lives only on this device (the storage was not there when it was saved) */
  local?: boolean;
}

const str = (v: unknown) => (typeof v === "string" && v ? v : null);
const numOr = (v: unknown) => { const n = v === null || v === undefined || v === "" ? NaN : Number(v); return Number.isFinite(n) ? n : null; };
const STATES: RuleState[] = ["draft", "queued", "testing", "could_not_run", "did_not_pass", "passed", "experiment", "retired"];

/** Fields as the server may spell them (snake_case per the storage functions, #1341) or as this app stores them. */
export function fieldsFrom(raw: unknown): RuleFields {
  const o = (raw && typeof raw === "object" ? raw : {}) as Record<string, unknown>;
  return normalise({
    universe: (o.universe === "list" ? "list" : "sp500"), list: str(o.list) ?? str(o.list_name),
    signals: (Array.isArray(o.signals) ? o.signals : []) as SignalId[],
    enterN: numOr(o.enterN ?? o.enter_n) ?? undefined, stayM: numOr(o.stayM ?? o.stay_m) ?? undefined,
    cadence: o.cadence as Cadence, weekday: (numOr(o.weekday) ?? 2) as Weekday,
    filter: (o.filter ?? o.market_filter) === "index_trend" ? "index_trend" : "none",
  });
}

export function resultFrom(raw: unknown): Result | null {
  if (!raw || typeof raw !== "object") return null;
  const o = raw as Record<string, unknown>;
  const series = Array.isArray(o.series) ? o.series.flatMap((p) => {
    const q = p as Record<string, unknown>; const rule = numOr(q.rule), spy = numOr(q.spy), d = str(q.d) ?? str(q.session);
    return d && rule !== null && spy !== null ? [{ d, rule, spy }] : [];
  }) : [];
  return {
    testedOn: str(o.tested_on), afterCosts: numOr(o.after_costs), doubleCosts: numOr(o.double_costs),
    luckLo: numOr(o.luck_lo), luckHi: numOr(o.luck_hi), detectable: numOr(o.detectable),
    deepestFall: numOr(o.deepest_fall), spyDeepestFall: numOr(o.spy_deepest_fall), investedAvg: numOr(o.invested_avg),
    tradesWeek: numOr(o.trades_week), keptUnseenMonths: numOr(o.kept_unseen_months), finalCheckUsed: o.final_check_used === true,
    missing: str(o.missing), series,
  };
}

export function ruleFrom(raw: unknown): StoredRule | null {
  if (!raw || typeof raw !== "object") return null;
  const o = raw as Record<string, unknown>;
  const id = o.id === null || o.id === undefined ? null : String(o.id);
  if (!id) return null;
  const fields = fieldsFrom(o.fields ?? o);
  const state = STATES.includes(o.state as RuleState) ? (o.state as RuleState) : "draft";
  return { id, name: str(o.name) ?? autoName(fields), state, fields, why: str(o.why) ?? str(o.hypothesis) ?? "",
    createdAt: str(o.created_at), updatedAt: str(o.updated_at), frozenAt: str(o.frozen_at), ideaNo: numOr(o.idea_no),
    experimentEnds: str(o.experiment_ends), result: resultFrom(o.result), local: o.local === true };
}

export function budgetFrom(raw: unknown): Budget | null {
  if (!raw || typeof raw !== "object") return null;
  const o = raw as Record<string, unknown>;
  const limit = numOr(o.limit), used = numOr(o.used);
  if (limit === null || used === null) return null;
  return { limit, used, left: numOr(o.left) ?? Math.max(0, limit - used), resetsOn: str(o.resets_on) };
}

// ---------------------------------------------------------------- the library (R3)

export type Group = "live" | "experiments" | "tested" | "drafts" | "retired";
export const GROUPS: { id: Group; title: string }[] = [
  { id: "experiments", title: "Paper experiments" }, { id: "tested", title: "Tested" },
  { id: "drafts", title: "Drafts" }, { id: "retired", title: "Retired" },
];
export function groupOf(s: RuleState): Group {
  switch (s) {
    case "draft": return "drafts";
    case "experiment": return "experiments";
    case "retired": return "retired";
    default: return "tested";
  }
}

/** The one line under a rule's name in the library, in words. */
export function stateLine(r: StoredRule): string {
  const idea = r.ideaNo ? ` · idea ${r.ideaNo} of yours` : "";
  switch (r.state) {
    case "draft": return r.local ? "Draft · saved on this device only · costs nothing until tested" : "Draft · not frozen yet · costs nothing until tested";
    case "queued": return `Frozen · ${queuedWords()}${idea}`;
    case "testing": return `Frozen · being tested now${idea}`;
    case "could_not_run": return `Frozen · the test could not run${idea}`;
    case "did_not_pass": return `Did not pass${r.result?.testedOn ? ` (${dateWord(r.result.testedOn)})` : ""}${idea}`;
    case "passed": return `Passed on its own${r.result?.testedOn ? ` (${dateWord(r.result.testedOn)})` : ""}${idea}`;
    case "experiment": return `Paper experiment${r.experimentEnds ? ` until ${dateWord(r.experimentEnds)}` : ""}${idea}`;
    case "retired": return `Retired${idea}`;
  }
}

export const queuedWords = () => `queued: tests start after ${dateWord(RUNNER_FROM)}`;

// ---------------------------------------------------------------- the result (R6)

const pp = (v: number) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(1)}%`;

/** The verdict sentence first, in words (audit5 6.7 R6). */
export function verdict(r: StoredRule): { head: string; body: string } {
  const res = r.result;
  switch (r.state) {
    case "queued": case "draft":
      return { head: `Queued: tests start after ${dateWord(RUNNER_FROM)}.`,
        body: `The rule is frozen and its written test plan is kept. ${NAME} tests it on ten years of past prices once the test runner is switched on, and tells you when the result is in.` };
    case "testing": return { head: "Being tested now.", body: `Testing on ten years of prices. You can leave; ${NAME} will tell you.` };
    case "could_not_run":
      return { head: "The test could not run.", body: `${res?.missing ? `Missing: ${res.missing}. ` : ""}The test was not counted against your budget.` };
    case "did_not_pass": {
      const ahead = res?.afterCosts !== null && res?.afterCosts !== undefined && res.afterCosts > 0;
      return { head: "Did not pass.", body: ahead ? "After costs it was ahead of the same amount in SPY, but not by more than luck would explain."
        : "After costs it did not beat the same amount in SPY." };
    }
    case "passed": case "experiment":
      return { head: "Passed the first test.", body: "On its own, after costs, it beat the same amount in SPY by more than luck would explain. It can run on paper inside a book that also passes." };
    case "retired": return { head: "Retired.", body: res ? "Its test result is kept below." : "It was retired before a result came in." };
  }
}

/** The four tiles, never more (audit5 6.7 R6). A figure the result does not carry is "—" with "not available yet". */
export function tiles(res: Result | null): Tile[] {
  const v = (n: number | null | undefined, f: (x: number) => string) => (n === null || n === undefined ? "—" : f(n));
  const yr = (x: number) => `${pp(x)} a year`;
  const luck = res && res.luckLo !== null && res.luckHi !== null
    ? { value: res.luckLo <= 0 && res.luckHi >= 0 ? "yes" : "unlikely", note: `the range: ${pp(res.luckLo)} to ${pp(res.luckHi)} a year` }
    : { value: "—", note: NOT_YET };
  const edge = res?.detectable !== null && res?.detectable !== undefined
    ? { value: `above ${Math.abs(res.detectable).toFixed(1)}% a year`, note: res.afterCosts !== null ? `only an edge this big; yours shows ${Math.abs(res.afterCosts).toFixed(1)}` : NOT_YET }
    : { value: "—", note: NOT_YET };
  return [
    { label: "After costs", value: v(res?.afterCosts, yr), note: res?.afterCosts !== null && res?.afterCosts !== undefined ? "against the same amount in SPY" : NOT_YET },
    { label: "If costs were double", value: v(res?.doubleCosts, yr), note: res?.doubleCosts !== null && res?.doubleCosts !== undefined ? "against the same amount in SPY" : NOT_YET },
    { label: "Could it be luck?", ...luck },
    { label: "Could this test have seen an edge?", ...edge },
  ];
}

/** "Deepest fall 18% (SPY 24%) · invested on average 82% · about 6 trades a week": only the parts the result has. */
export function factsLine(res: Result | null): string | null {
  if (!res) return null;
  const parts: string[] = [];
  if (res.deepestFall !== null) parts.push(`Deepest fall ${pct1(Math.abs(res.deepestFall))}${res.spyDeepestFall !== null ? ` (SPY ${pct1(Math.abs(res.spyDeepestFall))})` : ""}`);
  if (res.investedAvg !== null) parts.push(`invested on average ${Math.round(res.investedAvg)}%`);
  if (res.tradesWeek !== null) parts.push(`about ${Math.round(res.tradesWeek)} trade${Math.round(res.tradesWeek) === 1 ? "" : "s"} a week`);
  return parts.length ? parts.join(" · ") : null;
}

/** Only a rule that passed its own test may start as a paper experiment (decision 25 status line, 12 Dec 2026: the
 *  stricter wording holds until the owner says otherwise). */
export const mayExperiment = (r: StoredRule) => r.state === "passed";
/** A frozen rule cannot be edited: a changed rule is a new rule and a new test. */
export const editable = (r: StoredRule) => r.state === "draft";

// ---------------------------------------------------------------- R7 and R8

/** The longest paper experiment (R7 "at most N months"): six months, then the owner reviews it. */
export const EXPERIMENT_MAX_MONTHS = 6;
export const CONFIRM_FIRST = 4;

/** The Monday after `now` (an experiment starts with a new week), YYYY-MM-DD. */
export function nextMonday(now: Date): string {
  const d = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate()));
  const add = ((8 - d.getUTCDay()) % 7) || 7;
  d.setUTCDate(d.getUTCDate() + add);
  return d.toISOString().slice(0, 10);
}
export function addMonths(iso: string, n: number): string {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCMonth(d.getUTCMonth() + n);
  return d.toISOString().slice(0, 10);
}

export interface OrderLine { side: "buy" | "sell"; symbol: string; shares: number; reason: string; sharePct: number | null }
export interface OrderList { week: string; deadline: string | null; left: number | null; orders: OrderLine[]; answer: "approve" | "skip" | null }

export function ordersFrom(raw: unknown): OrderList | null {
  if (!raw || typeof raw !== "object") return null;
  const o = raw as Record<string, unknown>;
  const week = str(o.week);
  if (!week) return null;
  const orders = (Array.isArray(o.orders) ? o.orders : []).flatMap((x): OrderLine[] => {
    const q = (x ?? {}) as Record<string, unknown>;
    const symbol = str(q.symbol), shares = numOr(q.shares ?? q.qty);
    if (!symbol || shares === null || shares <= 0) return [];
    return [{ side: q.side === "sell" ? "sell" : "buy", symbol: symbol.toUpperCase(), shares, reason: str(q.reason) ?? "", sharePct: numOr(q.share_pct) }];
  });
  return { week, deadline: str(o.deadline), left: numOr(o.confirmations_left), orders,
    answer: o.answer === "approve" || o.answer === "skip" ? o.answer : null };
}
