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
import { plainLineWords } from "./plainLine";

export const NOT_YET = "not available yet";
/** The owner's budget (decision 25 section 6, 12 Dec 2026): three frozen-and-submitted tests a calendar month. The
 *  server enforces it; this number is only the fallback for words while the server has not answered. */
export const BUDGET_PER_MONTH = 3;
/** W6-28 / B7-5 (#1599, #1622): the test runner (ops/runner/queue.yaml, rule-tests-<weekday>) takes the queued tests
 *  once each weekday, at most this many a day, on the first run of the day of the machine that runs it. */
export const TESTS_PER_DAY = 3;

// ---------------------------------------------------------------- the grammar

/** A signal's key on the storage's fixed menu (kb_rules().menu.signals, migration 0073). */
export type SignalId = string;
export type Cadence = "weekly" | "monthly";
export type MarketFilter = "none" | "index_trend";
/** 1 = Monday ... 5 = Friday (the day whose close the decision follows). */
export type Weekday = 1 | 2 | 3 | 4 | 5;

export interface RuleFields {
  /** 1 Picks from: the S&P 500, or one of my lists (every ticker must pass the ticker check). */
  universe: "sp500" | "list";
  list: string | null;
  /** the list's id in the storage (kb_rules().lists), when known */
  listId: number | null;
  /** 2 Looks for: one or two from the fixed menu. With two, each stock gets one rank per signal and the two ranks count
   *  equally (strategies/user_rule.py: the mean of the two percentile ranks; a stock needs both; 0073's read-back says
   *  the same). The order does not change the result. */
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

export interface SignalOpt { id: SignalId; title: string; sentence: string; short: string }
/** The menu as migration 0073 serves it (kb_rules().menu.signals); the server's labels and texts win when it answers.
 *  These words are the fallback while the storage is not there, and the short form for the read-back. */
export const SIGNALS: SignalOpt[] = [
  { id: "trend_90", title: "Steady 90-day rise", short: "the strongest and steadiest rise over the last 90 trading days",
    sentence: "Stocks with the strongest, steadiest rise over the last 90 trading days (the rule that trades today)." },
  { id: "mom_12_1", title: "Strongest 12-month trend", short: "the strongest 12-month trend (skipping the last month)",
    sentence: "Stocks that rose the most over the past year, not counting the last month." },
  { id: "mom_6_1", title: "Strongest 6-month trend", short: "the strongest 6-month trend (skipping the last month)",
    sentence: "Stocks that rose the most over the past six months, not counting the last month." },
  { id: "near_high", title: "Nearest its 52-week high", short: "the nearest to their 52-week high",
    sentence: "Stocks closest to their highest price of the past year." },
  { id: "above_avg_100", title: "Furthest above its 100-day average", short: "the furthest above their 100-day average",
    sentence: "Stocks trading furthest above their average price of the last 100 trading days." },
  { id: "calm", title: "Calmest", short: "the calmest (the smallest daily swings)",
    sentence: "Stocks with the smallest daily ups and downs." },
];
/** The menu to show: the server's when it sent one (its label and text), else the fallback above. */
export function menuFrom(raw: unknown): SignalOpt[] {
  const list = Array.isArray(raw) ? raw : [];
  const out = list.flatMap((x): SignalOpt[] => {
    const o = (x ?? {}) as Record<string, unknown>;
    const id = typeof o.key === "string" ? o.key : null;
    if (!id) return [];
    const known = SIGNALS.find((k) => k.id === id);
    const title = typeof o.label === "string" && o.label ? o.label : known?.title ?? id;
    return [{ id, title, sentence: typeof o.text === "string" && o.text ? o.text : known?.sentence ?? "", short: known?.short ?? `the ${title.toLowerCase()}` }];
  });
  return out.length ? out : SIGNALS;
}
let menu: SignalOpt[] = SIGNALS;
/** The server's menu, once kb_rules() answered (the builder sets it before it draws). */
export const setMenu = (m: SignalOpt[]) => { menu = m.length ? m : SIGNALS; };
export const currentMenu = () => menu;
export const signalOf = (id: SignalId): SignalOpt => menu.find((s) => s.id === id) ?? SIGNALS.find((s) => s.id === id) ?? { id, title: id, sentence: "", short: id };

/** Holds, as kb_rules().menu.holds serves them (migration 0073): buy from the top 5 to 30, keep until rank <= 100. */
export const ENTER_MIN = 5;
export const ENTER_MAX = 30;
export const STAY_MAX = 100;
/** B7-4 (#1621): the one rule for a list, the server's (0073 rule_blockers: `cardinality(syms) < hold_top` gives
 *  list_too_small): a list needs at least as many stocks as the rule holds. A rule holds at least ENTER_MIN, so this is
 *  the smallest list any rule can use. (The old on-screen floor of 20 was not the server's rule and is gone.) */
export const LIST_MIN = 5;
/** The most stocks a rule can hold from a list of `size` (null: no list, the menu's maximum). */
export const holdsMax = (size: number | null): number => (size === null ? ENTER_MAX : Math.max(ENTER_MIN, Math.min(ENTER_MAX, size)));
/** A list's fit for a rule, said where the list is chosen and in Stock lists. */
export function listFit(size: number): string {
  if (size < LIST_MIN) return `too small for a rule: a rule holds at least ${LIST_MIN} stocks, so its list needs ${LIST_MIN} or more`;
  return `a rule from it can hold up to ${Math.min(size, ENTER_MAX)}`;
}
/** The rule as it may be with this list: "Buys from the top" brought down to the list's size (never below ENTER_MIN). */
export function fitToList(f: RuleFields, size: number | null): RuleFields {
  if (size === null || size < ENTER_MIN || f.enterN <= size) return f;
  return withEnter(f, size);
}
export const WHY_MAX = 280;
/** 0073: `name text check (length(name) between 1 and 40)`; a longer name was refused by the server on save. */
export const NAME_MAX = 40;
export const WEEKDAYS: { day: Weekday; short: string; long: string }[] = [
  { day: 1, short: "Mon", long: "Monday" }, { day: 2, short: "Tue", long: "Tuesday" }, { day: 3, short: "Wed", long: "Wednesday" },
  { day: 4, short: "Thu", long: "Thursday" }, { day: 5, short: "Fri", long: "Friday" },
];

/** A new rule's starting values (audit5 6.7 R4 "Default"): S&P 500, no signal chosen yet, 30 / 60, weekly, no filter.
 *  Tuesday is the day the rule that trades today decides on. B7-9 (#1626): the sell line starts at twice the buy line
 *  (KEEP_FACTOR), which the screen says, instead of an unexplained 54. */
export const KEEP_FACTOR = 2;
export const DEFAULT_FIELDS: RuleFields = { universe: "sp500", list: null, listId: null, signals: [], enterN: 30, stayM: 60, cadence: "weekly", weekday: 2, filter: "none" };

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, Math.round(v)));

/** Keep a field set inside the grammar: N in 5..30, M in N..100 (0073), at most two distinct known signals, a list only with
 *  a name. Applied to everything read from the server or the device, so a stored oddity can never reach the screen. */
export function normalise(f: Partial<RuleFields> | null | undefined): RuleFields {
  const x = { ...DEFAULT_FIELDS, ...(f ?? {}) };
  const known = (id: unknown) => typeof id === "string" && (menu.some((k) => k.id === id) || SIGNALS.some((k) => k.id === id));
  const signals = [...new Set((Array.isArray(x.signals) ? x.signals : []).filter(known))].slice(0, 2) as SignalId[];
  const enterN = clamp(Number(x.enterN) || DEFAULT_FIELDS.enterN, ENTER_MIN, ENTER_MAX);
  const stayM = clamp(Number(x.stayM) || DEFAULT_FIELDS.stayM, enterN, STAY_MAX);
  const weekday = ([1, 2, 3, 4, 5] as const).includes(Number(x.weekday) as Weekday) ? (Number(x.weekday) as Weekday) : 2;
  const universe = x.universe === "list" ? "list" : "sp500";
  const listId = universe === "list" && Number.isFinite(Number(x.listId)) && x.listId !== null ? Number(x.listId) : null;
  return { universe, list: universe === "list" && typeof x.list === "string" && x.list ? x.list : null, listId, signals, enterN, stayM,
    cadence: x.cadence === "monthly" ? "monthly" : "weekly", weekday, filter: x.filter === "index_trend" ? "index_trend" : "none" };
}

/** The menu allows one or two signals. */
export const SIGNALS_MAX = 2;
/** Toggle a signal. B7-7 (#1624): with two chosen, a third tap changes nothing (the screen says "Two at most: remove
 *  one first"); it never swaps one out silently. */
export function toggleSignal(have: SignalId[], id: SignalId): SignalId[] {
  if (have.includes(id)) return have.filter((s) => s !== id);
  return have.length < SIGNALS_MAX ? [...have, id] : have;
}
/** How two signals combine, in words (the server's read-back says the same: "the two ranks count equally"). */
export const TWO_SIGNALS = "With two, each stock gets a rank for each and the two ranks count equally, so the order does not matter. A stock needs a value for both.";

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
    : b ? `${a.short}, and ${b.short} (each stock gets one rank per signal; the two ranks count equally)` : a.short;
  const holds = holdsWords(f);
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

/** B7-9 (#1626): Holds in plain words, the same in the read-back and under the field. */
export const holdsWords = (f: RuleFields) =>
  `up to ${f.enterN} stocks: it buys from the ${f.enterN} best-ranked. It keeps a stock it holds while the stock stays in the top ${f.stayM}, and sells it once it drops below`;

/** C7-3 (#1612): the lock sheet's sentence in parts; `step` is the builder's step (0 Picks from ... 4 Stays out when)
 *  a phrase belongs to, null for the words between. Joined, the parts are exactly `sentence(f)`. */
export interface SentencePart { text: string; step: 0 | 1 | 2 | 3 | 4 | null }
export function sentenceParts(f: RuleFields): SentencePart[] {
  const when = f.cadence === "weekly" ? `Each week after ${WEEKDAYS[f.weekday - 1].long}'s close` : "Each month after its first session";
  const from = f.universe === "sp500" ? "from the S&P 500" : f.list ? `from your list “${f.list}”` : "from one of your lists";
  const [a, b] = f.signals.map(signalOf);
  // B7-7 (#1624): two signals are counted equally, never "the first, then also the second"
  const what = a ? `with ${a.short}${b ? ` and ${b.short}, the two counted equally` : ""}` : "";
  const filter = f.filter === "none" ? "No market filter." : "It buys nothing new while the S&P 500 is below its 200-day average.";
  const parts: SentencePart[] = [
    { text: when, step: 3 }, { text: ", ", step: null }, { text: from, step: 0 }, { text: ", hold ", step: null },
    { text: `the ${f.enterN} stocks`, step: 2 },
  ];
  if (what) parts.push({ text: " ", step: null }, { text: what, step: 1 });
  parts.push({ text: "; ", step: null }, { text: `keep each while it stays in the top ${f.stayM}`, step: 2 }, { text: ". ", step: null },
    { text: filter, step: 4 });
  return parts;
}

/** One sentence for the lock sheet (R5): "Each week after Tuesday's close, from the S&P 500, hold ...". */
export function sentence(f: RuleFields): string {
  return sentenceParts(f).map((p) => p.text).join("");
}

/** A name for a rule nobody named: "12-month trend, weekly". The owner can type her own. */
export function autoName(f: RuleFields): string {
  const a = f.signals[0] ? signalOf(f.signals[0]).title.replace(/^Strongest /, "").replace(/ its /, " ") : "New rule";
  return `${a.charAt(0).toUpperCase()}${a.slice(1)}, ${f.cadence}`;
}

/** A name the storage takes: trimmed, at most NAME_MAX characters, never empty (the automatic name then). */
export function fitName(name: string, f: RuleFields): string {
  const n = name.trim() || autoName(f);
  return n.length <= NAME_MAX ? n : `${n.slice(0, NAME_MAX - 1).trimEnd()}…`;
}

/** "Copy as a new rule": the copy's name, inside NAME_MAX ("Quality dip (copy)"). */
export function copyName(name: string): string {
  const tail = " (copy)";
  const base = name.length + tail.length <= NAME_MAX ? name : `${name.slice(0, NAME_MAX - tail.length - 1).trimEnd()}…`;
  return `${base}${tail}`;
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

/** Why "Lock and test" cannot be used now, in words, or null. Order: the rule itself, then the list, then the budget,
 *  then the storage. */
export function freezeBlocker(f: RuleFields, why: string, list: ListInfo | null, budget: Budget | null, storage: boolean, name = ""): string | null {
  if (!f.signals.length) return "Choose what the rule looks for first.";
  if (f.universe === "list") {
    if (!f.list) return "Choose one of your lists first.";
    if (!list) return "Checking your list…";
    if (list.checking) return `Checking ${list.checking} ticker${list.checking === 1 ? "" : "s"} of “${list.name}”…`;
    if (list.refused.length) return `“${list.name}” has a refused ticker (${join(list.refused.slice(0, 3))}${list.refused.length > 3 ? " and more" : ""}). Remove it in My lists first.`;
    if (list.accepted < LIST_MIN) return `“${list.name}” has ${list.accepted} accepted stock${list.accepted === 1 ? "" : "s"}. A rule holds at least ${LIST_MIN}, so its list needs at least ${LIST_MIN}. Add stocks in My lists.`;
    if (list.accepted < f.enterN) return `“${list.name}” has ${list.accepted} accepted stocks and the rule holds ${f.enterN}. A list needs at least as many stocks as the rule holds: hold ${list.accepted} or fewer, or add stocks.`;
  }
  if (!why.trim()) return "Write one line on why this should work.";
  // X7-1 (#1671): said before a test is spent; the server (0096) refuses the same
  const plain = plainLineWords("“Why should this work?”", why) ?? plainLineWords("The name", name);
  if (plain) return plain;
  if (!storage) return "Locking needs the rule storage, which is not ready yet. Your draft is kept.";
  if (budget && budget.left <= 0) return `No tests left this month. Next test available on ${budget.resetsOn ? dateWord(budget.resetsOn) : "the 1st"}.`;
  return null;
}

/** The first day of the next calendar month, as YYYY-MM-DD (when the budget comes back). */
export function nextMonth(now: Date): string {
  const y = now.getUTCFullYear(), m = now.getUTCMonth();
  return new Date(Date.UTC(m === 11 ? y + 1 : y, (m + 1) % 12, 1)).toISOString().slice(0, 10);
}

/** C7-12 (#1676): the line always says when the count starts again ("· new count on Fri 1 Jan"). */
export const budgetLine = (b: Budget | null) =>
  b ? `Tests left this month: ${b.left} of ${b.limit} · new count on ${b.resetsOn ? dateWord(b.resetsOn) : "the 1st"}`
    : `Tests left this month: ${NOT_YET} (${BUDGET_PER_MONTH} a month)`;

/** C7-13 (#1676): the rules that pick from a list, in words ("Used by: 12-month leaders (draft)"), retired ones left
 *  out; null when none. A frozen rule keeps its own copy of the list, so it is named as frozen. */
export function usedByLine(rules: StoredRule[], list: string): string | null {
  const users = rules.filter((r) => r.state !== "retired" && r.fields.universe === "list" && r.fields.list === list);
  if (!users.length) return null;
  const word = (r: StoredRule) => (r.state === "draft" ? "draft" : r.state === "experiment" ? "on paper" : "frozen, keeps its own copy");
  const shown = users.slice(0, 3).map((r) => `${r.name} (${word(r)})`);
  return `Used by: ${shown.join(", ")}${users.length > 3 ? ` and ${users.length - 3} more` : ""}`;
}
export const BUDGET_WHY = [
  "Every test of an idea makes a lucky result more likely, so every test raises the pass mark for all your ideas.",
  `A small number a month keeps the pass mark meaningful. Drafts are free; only "Lock and run the test" uses one.`,
];

// ---------------------------------------------------------------- stored rules and their results

/** The screens' states. The storage (0073) has draft | frozen | testing | tested | retired plus the test request's
 *  queued | running | done | could_not_run; ruleFrom maps them. "tested" without a result in the gate's language (#1392)
 *  stays "tested": no verdict is guessed. */
export type RuleState = "draft" | "queued" | "testing" | "could_not_run" | "tested" | "did_not_pass" | "passed" | "experiment" | "retired";

export interface Tile { label: string; value: string; note: string }
/** The runner's answer in the gate's language (#1392 section 3; not final): read defensively, shown only as sent. */
export interface Result {
  verdict: "passed" | "did_not_pass" | null;
  sentence: string | null;
  testedOn: string | null;
  /** after costs, against the same amount in SPY at the rule's own invested share, % a year */
  afterCosts: number | null;
  doubleCosts: number | null;
  luckLo: number | null; luckHi: number | null;
  /** the smallest edge this test could have seen, % a year, and what the rule shows */
  detectable: number | null; shows: number | null;
  deepestFall: number | null; spyDeepestFall: number | null; investedAvg: number | null; tradesWeek: number | null;
  keptUnseenFrom: string | null; finalCheckUsed: boolean;
  ideaProgramme: number | null; passMark: string | null;
  missing: string | null;
  series: { d: string; rule: number; spy: number }[];
  /** #1702 (verdict rules 2): a hand-picked list is exploratory only; why the rule cannot pass, each in words */
  exploratoryOnly: boolean | null;
  cannotPassBecause: string[];
}
export interface StoredRule {
  id: string; name: string; state: RuleState; fields: RuleFields; why: string;
  createdAt: string | null; updatedAt: string | null; frozenAt: string | null;
  /** this rule's number among the owner's tested ideas (frozen rules only) */
  ideaNo: number | null;
  experimentEnds: string | null;
  result: Result | null;
  /** the server's own read-back (same five labels), the plan's hash to freeze with, what blocks a freeze */
  readback: { label: string; text: string }[] | null;
  planSha: string | null;
  blockedBy: string[];
  canFreeze: boolean | null;
  planText: string | null; preregText: string | null; resultNote: string | null;
  /** true when the rule lives only on this device (the storage was not there when it was saved) */
  local?: boolean;
  /** 0087 (#1583): the day of the verdict when the list carries it without the whole result */
  testedOn?: string | null;
  /** 0087: the test's result has more to show (kb_rules says so without sending it) */
  hasResult?: boolean;
  /** 0087 (#1702): a hand-picked list is exploratory only and can never pass; the reasons it cannot pass, in words */
  exploratoryOnly?: boolean;
  cannotPassBecause?: string[];
  /** 0087: whether the server would start it as a paper experiment, and its reason when not */
  mayExperiment?: boolean | null;
  whyNotExperiment?: string | null;
  /** 0087 (#1582): the paper-experiment request, if any. Nothing in the engine runs one yet (runs_on_paper false). */
  experiment?: ExperimentRequest | null;
}

export interface ExperimentRequest {
  state: "requested" | "running" | "ended" | "stopped";
  endsOn: string | null; confirmFirst: number | null; requestedAt: string | null;
  /** the server's word on whether anything runs it: false until the engine side exists */
  runsOnPaper: boolean;
}
/** The experiment request as 0087's rule_experiment_view sends it (null for anything else). */
export function experimentFrom(raw: unknown): ExperimentRequest | null {
  const o = obj(raw);
  if (!o) return null;
  const st = String(o.state ?? "");
  if (!["requested", "running", "ended", "stopped"].includes(st)) return null;
  return { state: st as ExperimentRequest["state"], endsOn: str(o.ends_on), confirmFirst: numOr(o.confirm_first), requestedAt: str(o.requested_at),
    runsOnPaper: o.runs_on_paper === true };
}
/** "each reason in words" (#1702): strings, or objects with a text; anything else is dropped. */
function reasonsFrom(raw: unknown): string[] {
  return (Array.isArray(raw) ? raw : []).flatMap((x) => {
    if (typeof x === "string" && x.trim()) return [x.trim()];
    const q = obj(x);
    const t = q ? str(q.text) ?? str(q.message) ?? str(q.reason) : null;
    return t ? [t] : [];
  });
}

const str = (v: unknown) => (typeof v === "string" && v ? v : null);
const numOr = (v: unknown) => { const n = v === null || v === undefined || v === "" ? NaN : Number(v); return Number.isFinite(n) ? n : null; };
const obj = (v: unknown) => (v && typeof v === "object" && !Array.isArray(v) ? v as Record<string, unknown> : null);
const STATES: RuleState[] = ["draft", "queued", "testing", "could_not_run", "tested", "did_not_pass", "passed", "experiment", "retired"];
const DAYS = ["mon", "tue", "wed", "thu", "fri"];

/** Fields as the storage sends them (0073: universe {kind, list_id, list_name}, holds {top, keep_until_rank},
 *  cadence {every, day}, filter, why) or as this device stores them (flat). */
export function fieldsFrom(raw: unknown): RuleFields {
  const o = obj(raw) ?? {};
  const u = obj(o.universe);
  const h = obj(o.holds);
  const c = obj(o.cadence);
  const day = c && typeof c.day === "string" ? DAYS.indexOf(c.day) + 1 : numOr(o.weekday);
  return normalise({
    universe: (u ? u.kind : o.universe) === "list" ? "list" : "sp500",
    list: str(u?.list_name) ?? str(o.list) ?? str(o.list_name), listId: numOr(u?.list_id ?? o.listId),
    signals: (Array.isArray(o.signals) ? o.signals : []) as SignalId[],
    enterN: numOr(h?.top ?? o.enterN ?? o.enter_n) ?? undefined, stayM: numOr(h?.keep_until_rank ?? o.stayM ?? o.stay_m) ?? undefined,
    cadence: (c ? (c.every === "month" ? "monthly" : "weekly") : o.cadence) as Cadence, weekday: (day && day > 0 ? day : 2) as Weekday,
    filter: (o.filter ?? o.market_filter) === "index_trend" ? "index_trend" : "none",
  });
}

/** kb_rule_save's p_rule (0073: exactly these keys; nothing about size, stops, exits or prices). */
export function toWire(name: string, f: RuleFields, why: string): Record<string, unknown> {
  return {
    name: fitName(name, f), universe: f.universe === "list" ? { kind: "list", list_id: f.listId } : { kind: "sp500" },
    signals: f.signals, holds: { top: f.enterN, keep_until_rank: f.stayM },
    cadence: f.cadence === "weekly" ? { every: "week", day: DAYS[f.weekday - 1] } : { every: "month" },
    filter: f.filter, why: why.replace(/\s+/g, " ").trim() || null,
  };
}

export function resultFrom(raw: unknown): Result | null {
  const o = obj(raw);
  if (!o) return null;
  const chart = Array.isArray(o.chart) ? o.chart : Array.isArray(o.series) ? o.series : [];
  const series = chart.flatMap((p) => {
    const q = obj(p) ?? {}; const rule = numOr(q.rule), spy = numOr(q.spy_same_exposure ?? q.spy), d = str(q.date) ?? str(q.d);
    return d && rule !== null && spy !== null ? [{ d, rule, spy }] : [];
  });
  const luck = Array.isArray(o.luck_range) ? { lo: o.luck_range[0], hi: o.luck_range[1] } : obj(o.luck_range) ?? { lo: o.luck_lo, hi: o.luck_hi };
  const power = obj(o.power_line);
  const hold = obj(o.holdout);
  return {
    verdict: o.verdict === "passed" || o.verdict === "did_not_pass" ? o.verdict : null, sentence: str(o.sentence),
    testedOn: str(o.tested_on), afterCosts: numOr(o.after_costs_vs_spy ?? o.after_costs), doubleCosts: numOr(o.doubled_costs_vs_spy ?? o.double_costs),
    luckLo: numOr(luck.lo), luckHi: numOr(luck.hi), detectable: numOr(power?.could_detect_pts ?? o.detectable), shows: numOr(power?.shows_pts),
    deepestFall: numOr(o.deepest_fall), spyDeepestFall: numOr(o.spy_deepest_fall), investedAvg: numOr(o.exposure_pct ?? o.invested_avg),
    tradesWeek: numOr(o.trades_week), keptUnseenFrom: str(hold?.kept_unseen_from) ?? str(o.kept_unseen_from),
    finalCheckUsed: (hold?.final_check_used ?? o.final_check_used) === true,
    ideaProgramme: numOr(o.idea_no_programme), passMark: o.pass_mark_now === null || o.pass_mark_now === undefined ? null : String(o.pass_mark_now),
    missing: str(o.missing), series,
    exploratoryOnly: typeof o.exploratory_only === "boolean" ? o.exploratory_only : null,
    cannotPassBecause: reasonsFrom(o.cannot_pass_because),
  };
}

/** What a server's blocked_by code means, in words (the server is the authority; the builder also checks itself). */
export function blockWords(b: unknown): string | null {
  const o = obj(b);
  switch (o?.code) {
    case "why_missing": return "Write one line on why this should work.";
    case "list_missing": return "Choose one of your lists first.";
    case "list_too_small": return `The list has ${numOr(o.size) ?? "too few"} stocks; it needs at least as many as the rule holds (${numOr(o.holds) ?? "top N"}).`;
    case "tickers_not_accepted": return `Not accepted by the ticker check: ${(Array.isArray(o.symbols) ? o.symbols : []).join(", ")}. Remove them in My lists first.`;
    case "budget_used_up": return `No tests left this month. Next test available on ${str(o.resets_on) ? dateWord(String(o.resets_on)) : "the 1st"}.`;
    case "not_draft": return "This rule is locked. A changed rule is a new rule and a new test.";
    default: return null;
  }
}

/** One rule: the storage's Rule object (0073), kb_rule_result's {rule, plan_text, prereg_text, request, result,
 *  result_note}, or this device's flat draft. */
export function ruleFrom(raw: unknown): StoredRule | null {
  const top = obj(raw);
  if (!top) return null;
  const o = obj(top.rule) ?? top;
  const id = o.id === null || o.id === undefined ? null : String(o.id);
  if (!id) return null;
  const fobj = obj(o.fields);
  const fields = fieldsFrom(fobj ?? o);
  const test = obj(o.test) ?? obj(top.request);
  const parsed = resultFrom(top.result ?? o.result);
  // the day it was tested is the request's finish, never the end of the price window
  const result = parsed && !parsed.testedOn ? { ...parsed, testedOn: str(test?.finished_at) } : parsed;
  const t = String(test?.state ?? "");
  const st = String(o.state ?? "");
  // 0087 (#1583): kb_rules carries the verdict in `test` without the whole result
  const listVerdict = test?.verdict === "passed" || test?.verdict === "did_not_pass" ? test.verdict : null;
  const state: RuleState = st === "frozen" ? (t === "running" ? "testing" : t === "could_not_run" ? "could_not_run" : "queued")
    : st === "testing" ? "testing"
    : st === "tested" ? (result?.verdict ?? listVerdict ?? (t === "could_not_run" ? "could_not_run" : "tested"))
    : STATES.includes(st as RuleState) ? (st as RuleState) : "draft";
  const rb = Array.isArray(o.readback) ? o.readback.flatMap((l) => {
    const q = obj(l); return q && str(q.label) && str(q.text) ? [{ label: String(q.label), text: String(q.text) }] : [];
  }) : [];
  return {
    id, name: str(o.name) ?? autoName(fields), state, fields, why: str(fobj?.why) ?? str(o.why) ?? str(o.hypothesis) ?? "",
    createdAt: str(o.created_at), updatedAt: str(o.updated_at), frozenAt: str(o.frozen_at), ideaNo: numOr(o.idea_no ?? test?.idea_no),
    experimentEnds: str(o.experiment_ends), result,
    readback: rb.length ? rb : null, planSha: str(o.plan_sha256),
    blockedBy: (Array.isArray(o.blocked_by) ? o.blocked_by : []).flatMap((b) => { const w = blockWords(b); return w ? [w] : []; }),
    canFreeze: typeof o.can_freeze === "boolean" ? o.can_freeze : null,
    planText: str(top.plan_text) ?? str(o.plan_text), preregText: str(top.prereg_text), resultNote: str(top.result_note),
    local: o.local === true,
    testedOn: result?.testedOn ?? str(test?.tested_on) ?? (listVerdict ? str(test?.finished_at) : null),
    hasResult: test?.has_result === true || result !== null,
    exploratoryOnly: (result?.exploratoryOnly ?? (typeof test?.exploratory_only === "boolean" ? test.exploratory_only : null)) ?? fields.universe === "list",
    cannotPassBecause: result?.cannotPassBecause.length ? result.cannotPassBecause : reasonsFrom(test?.cannot_pass_because),
    mayExperiment: typeof test?.may_experiment === "boolean" ? test.may_experiment : null,
    whyNotExperiment: str(test?.why_not_experiment),
    experiment: experimentFrom(o.experiment ?? top.experiment),
  };
}

export function budgetFrom(raw: unknown): Budget | null {
  const o = obj(raw);
  if (!o) return null;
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

/** B7-12 (#1629): a draft discarded from the builder (retired before it was ever locked) leaves the library. */
export const discarded = (r: StoredRule) => r.state === "retired" && !r.frozenAt && !r.ideaNo;

/** The library's group of a rule: one with a paper-experiment request (requested or running) is listed under Paper
 *  experiments, whatever its test state (0087, #1582). */
export function groupOfRule(r: StoredRule): Group {
  if (r.state !== "retired" && (r.experiment?.state === "requested" || r.experiment?.state === "running")) return "experiments";
  return groupOf(r.state);
}

/** The words for a paper-experiment request (#1582): until the engine side exists, nothing runs it. */
export function experimentLine(e: ExperimentRequest): string {
  switch (e.state) {
    case "requested": return e.runsOnPaper ? "Paper experiment requested" : "Paper experiment requested · nothing runs it yet";
    case "running": return `Paper experiment${e.endsOn ? ` until ${dateWord(e.endsOn)}` : ""}`;
    case "stopped": return "Paper experiment cancelled · nothing ran";
    case "ended": return "Paper experiment ended";
  }
}

/** The one line under a rule's name in the library, in words. */
export function stateLine(r: StoredRule): string {
  const idea = r.ideaNo ? ` · idea ${r.ideaNo} of yours` : "";
  if (r.experiment && r.state !== "retired" && (r.experiment.state === "requested" || r.experiment.state === "running")) return `${experimentLine(r.experiment)}${idea}`;
  const on = r.result?.testedOn ?? r.testedOn ?? null;
  const explo = r.exploratoryOnly && r.fields.universe === "list" ? " · exploratory only" : "";
  switch (r.state) {
    case "draft": return r.local ? "Draft · saved on this device only · costs nothing until tested" : "Draft · not locked yet · costs nothing until tested";
    case "queued": return `Locked · ${queuedWords(r.frozenAt)}${idea}`;
    case "testing": return `Locked · being tested now${idea}`;
    case "tested": return r.hasResult ? `Tested · open to see the result${idea}` : `Tested · the result is ${NOT_YET}${idea}`;
    case "could_not_run": return `Locked · the test could not run${idea}`;
    case "did_not_pass": return `Did not pass${on ? ` (${dateWord(on)})` : ""}${explo}${idea}`;
    case "passed": return `Passed on its own${on ? ` (${dateWord(on)})` : ""}${idea}`;
    case "experiment": return `Paper experiment${r.experimentEnds ? ` until ${dateWord(r.experimentEnds)}` : ""}${idea}`;
    case "retired": return `Retired${idea}`;
  }
}

/** B7-5 (#1622): the weekday a queued test is expected by: the next weekday after the day it was locked (the runner takes
 *  the queue once each weekday; a test locked after that day's run waits for the next one). New York dates. Null when
 *  the lock time is not known. */
export function expectedBy(lockedAt: string | null): string | null {
  if (!lockedAt) return null;
  const t = new Date(lockedAt);
  if (Number.isNaN(t.getTime())) return null;
  const d = new Date(`${nyDay(t)}T12:00:00Z`);
  do d.setUTCDate(d.getUTCDate() + 1); while (d.getUTCDay() === 0 || d.getUTCDay() === 6);
  return d.toISOString().slice(0, 10);
}
/** A time's date in New York (YYYY-MM-DD). */
export const nyDay = (t: Date) => new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit" }).format(t);

export const queuedWords = (lockedAt: string | null = null) => {
  const by = expectedBy(lockedAt);
  return by ? `waiting for its test, expected by ${dateWord(by)}` : "waiting for its test";
};
/** W6-28: the server's own status line (kb_rule_result.result_note), as a sentence; null when it sent none. */
export const noteLine = (note: string | null | undefined): string | null => {
  const n = (note ?? "").trim();
  return n ? `${n.charAt(0).toUpperCase()}${n.slice(1)}${/[.!?]$/.test(n) ? "" : "."}` : null;
};

// ---------------------------------------------------------------- the result (R6)

const pp = (v: number) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(1)}%`;

/** The verdict sentence first, in words (audit5 6.7 R6). */
export function verdict(r: StoredRule): { head: string; body: string } {
  const res = r.result;
  switch (r.state) {
    // W6-35: a draft is not "locked"; drafts open in the builder, so this is only a safe default
    case "draft": return { head: "Draft.", body: "Not locked yet: nothing is tested until you lock it." };
    case "queued": {
      // B7-5 / W6-28 (#1622, #1599): when, from the lock day and the runner's weekday run; no fixed date; no promise of
      // a notification (nothing sends one for a finished test yet)
      const by = expectedBy(r.frozenAt);
      return { head: by ? `Waiting for its test: expected by ${dateWord(by)}.` : "Waiting for its test.",
        body: `The rule is locked and its written test plan is kept. ${NAME} tests the waiting rules once each weekday, up to ${TESTS_PER_DAY} a day, on ten years of past prices. This page checks again every minute while you have it open.` };
    }
    case "testing": return { head: "Being tested now.", body: "Testing on ten years of past prices. This page checks again every minute while you have it open." };
    case "tested": return { head: "Tested.", body: `The result in words is ${NOT_YET}.` };
    case "could_not_run":
      // W6-26 (#1599): the month's count is of locked rules, whatever the outcome; say so (backend-quant may change it)
      return { head: "The test could not run.", body: `${res?.missing ? `Missing: ${res.missing}.` : `What was missing is ${NOT_YET}.`} This used one of your tests for the month; it is not given back.` };
    case "did_not_pass": {
      const ahead = res?.afterCosts !== null && res?.afterCosts !== undefined && res.afterCosts > 0;
      return { head: "Did not pass.", body: res?.sentence ?? (ahead ? "After costs it was ahead of the same amount in SPY, but not by more than luck would explain."
        : "After costs it did not beat the same amount in SPY.") };
    }
    case "passed": case "experiment":
      return { head: "Passed the first test.", body: res?.sentence ?? "On its own, after costs, it beat the same amount in SPY by more than luck would explain. It can run on paper inside a book that also passes." };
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
    ? { value: `above ${Math.abs(res.detectable).toFixed(1)}% a year`, note: (res.shows ?? res.afterCosts) !== null ? `only an edge this big; yours shows ${Math.abs((res.shows ?? res.afterCosts)!).toFixed(1)}` : NOT_YET }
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
export const mayExperiment = (r: StoredRule) => r.state === "passed" && r.mayExperiment !== false && !r.experiment;
/** 0087's reasons a passed rule cannot start (kaibot.rule_passed_refusal), in words. */
export function whyNoExperiment(r: StoredRule): string {
  if (r.experiment) return r.experiment.state === "stopped" ? "Its paper experiment was cancelled; a rule has one request only. Copy it as a new rule to try again."
    : "It already has a paper-experiment request.";
  switch (r.whyNotExperiment) {
    case "hand_picked": return "A rule on a hand-picked list is exploratory only: it cannot run as a paper experiment.";
    case "earlier_rules": return "It passed under the earlier, looser test, so it cannot run as a paper experiment. Copy it as a new rule to test it again.";
    default: return "Only a rule that passed its own test can run as a paper experiment.";
  }
}
/** A locked rule cannot be edited: a changed rule is a new rule and a new test. */
export const editable = (r: StoredRule) => r.state === "draft";

// ---------------------------------------------------------------- R7 and R8

/** The longest paper experiment (R7 "at most N months"): six months, then the owner reviews it. */
export const EXPERIMENT_MAX_MONTHS = 6;
export const CONFIRM_FIRST = 4;

/** R7 (#1474, migration 0083): kb_rule_start_experiment's refusals as one plain sentence each, so no raw error ever
 *  reaches the owner. KB412 carries the reason in its hint (rule_passed_refusal); 22023 names the argument in its
 *  message. Anything unknown (a lost connection, a server fault) is the same calm sentence. */
const NOT_PASSED: Record<string, string> = {
  draft: "This rule is still a draft. Lock it and let its test run first.",
  queued: "This rule's test hasn't run yet, so it can't run as a paper experiment.",
  testing: "This rule's test is still running, so it can't run as a paper experiment yet.",
  could_not_run: "This rule's test couldn't run, so it can't run as a paper experiment.",
  no_result: "This rule's test has no result yet, so it can't run as a paper experiment.",
  did_not_pass: "This rule didn't pass its test, so it can't run as a paper experiment.",
  hand_picked: "A rule on a hand-picked list is exploratory only, so it can't run as a paper experiment.",
  earlier_rules: "This rule passed under the earlier, looser test, so it can't run as a paper experiment. Copy it as a new rule to test it again.",
  retired: "This rule is retired, so it can't run as a paper experiment.",
};
export function experimentRefusal(e: unknown): string {
  const x = (e && typeof e === "object" ? e : {}) as { code?: unknown; hint?: unknown; message?: unknown };
  const code = String(x.code ?? "");
  const msg = String(x.message ?? "");
  switch (code) {
    case "KB412": return NOT_PASSED[String(x.hint ?? "")] ?? "Only a rule that passed its own test can run as a paper experiment.";
    case "22023":
      if (msg.startsWith("p_ends_on")) return "Choose an end date after today and at most a year ahead.";
      if (msg.startsWith("p_confirm_first")) return "The weeks you confirm first must be between 1 and 52.";
      if (msg.startsWith("p_idem")) return "This request didn't go through. Reload the page and try again.";
      return "Something in the form wasn't accepted. Check the end date and try again.";
    case "55000": return "This rule already has a paper experiment.";
    case "P0002": return "This rule isn't saved under your account, so nothing was started.";
    case "42501": return "Only the owner can start a paper experiment. Sign in again and retry.";
    default: return "Nothing was started. Check your connection and try again.";
  }
}

/** The Monday after `now` (an experiment starts with a new week), YYYY-MM-DD. */
export function nextMonday(now: Date): string {
  const d = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate()));
  const add = ((8 - d.getUTCDay()) % 7) || 7;
  d.setUTCDate(d.getUTCDate() + add);
  return d.toISOString().slice(0, 10);
}
/** W6-35: n months later, kept inside the target month (31 Aug + 6 months = 28 Feb, never 3 Mar). */
export function addMonths(iso: string, n: number): string {
  const d = new Date(`${iso}T00:00:00Z`);
  const day = d.getUTCDate();
  d.setUTCDate(1);
  d.setUTCMonth(d.getUTCMonth() + n);
  const last = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 0)).getUTCDate();
  d.setUTCDate(Math.min(day, last));
  return d.toISOString().slice(0, 10);
}

export interface OrderLine { side: "buy" | "sell"; symbol: string; shares: number; reason: string; sharePct: number | null }
export interface OrderList { week: string; deadline: string | null; left: number | null; orders: OrderLine[]; answer: "approve" | "skip" | null }

export function ordersFrom(raw: unknown): OrderList | null {
  if (!raw || typeof raw !== "object") return null;
  const o = raw as Record<string, unknown>;
  const week = str(o.week);
  if (!week) return null;
  // W6-35: a side that is not plainly buy or sell hides the whole list (a sale must never be shown as a buy)
  let odd = false;
  const orders = (Array.isArray(o.orders) ? o.orders : []).flatMap((x): OrderLine[] => {
    const q = (x ?? {}) as Record<string, unknown>;
    const symbol = str(q.symbol), shares = numOr(q.shares ?? q.qty);
    if (!symbol || shares === null || shares <= 0) return [];
    const side = typeof q.side === "string" ? q.side.trim().toLowerCase() : "";
    if (side !== "buy" && side !== "sell") { odd = true; return []; }
    return [{ side, symbol: symbol.toUpperCase(), shares, reason: str(q.reason) ?? "", sharePct: numOr(q.share_pct) }];
  });
  if (odd) return null;
  return { week, deadline: str(o.deadline), left: numOr(o.confirmations_left), orders,
    answer: o.answer === "approve" || o.answer === "skip" ? o.answer : null };
}
