// The Rules area as rows (clean-up of 22 Dec 2026, cleanup.md section 4): which icon and tone a rule, an example, a mark or a
// step takes, its title and its one second line. Pure; the web and the phones draw the same rows. The tone never stands
// alone: the words beside it say the same. Every shortened line keeps its full text in the sheet or the page it opens.
import { dateWord } from "./fmt";
import { retesting, type Experiment } from "./experiment";
import { experimentView } from "./experimentwords";
import { markRows, markWord } from "./ruleMarks";
import { NOT_YET } from "./rule";
import { stageOf, track, type StageMark } from "./ruletrack";
import type { Template } from "./ruleTemplates";
import { expectedBy, experimentLine, tiles, verdict, waitsLate, type RuleState, type StoredRule } from "./rules";

export type ViewTone = "green" | "red" | "amber" | "blue" | "cyan" | "violet" | "grey";
export type ViewIcon = "trend" | "cal" | "shield" | "up" | "target" | "clock" | "cross" | "check" | "warn" | "pen" | "flask" | "box" | "lock" | "minus" | "globe" | "sell" | "pause" | "doc" | "info" | "eye" | "spark";
/** Paths on a 24 box (the approved drawing's set). */
export const VIEW_ICON: Record<ViewIcon, string> = {
  trend: "M3 17 L9 11 L13 15 L21 7 M15 7 H21 V13", cal: "M4 6 H20 V20 H4 Z M4 10.5 H20 M8.5 3 V7 M15.5 3 V7", shield: "M12 3 L20 6 V12 C20 16.5 16.5 20 12 21 C7.5 20 4 16.5 4 12 V6 Z",
  up: "M12 19 V6 M6.5 11.5 L12 6 L17.5 11.5", target: "M12 3 A9 9 0 1 0 12 21 A9 9 0 1 0 12 3 M12 8 A4 4 0 1 0 12 16 A4 4 0 1 0 12 8 M12 12 H12.01", clock: "M12 3 A9 9 0 1 0 12 21 A9 9 0 1 0 12 3 M12 7 V12 L15.5 14",
  cross: "M6 6 L18 18 M18 6 L6 18", check: "M5 12 L10 17 L19 7", warn: "M12 4 L21 20 H3 Z M12 10 V14.5 M12 17.2 H12.01", pen: "M4 20 L5 16 L16 5 L19 8 L8 19 Z M14 7 L17 10",
  flask: "M9 3 H15 M10 3 V9 L5 19 A1.5 1.5 0 0 0 6.3 21 H17.7 A1.5 1.5 0 0 0 19 19 L14 9 V3", box: "M4 4 H20 V9 H4 Z M5.5 9 V20 H18.5 V9 M10 13 H14", lock: "M6 11 H18 V20 H6 Z M8.5 11 V8 A3.5 3.5 0 0 1 15.5 8 V11",
  minus: "M6 12 H18", globe: "M12 3 A9 9 0 1 0 12 21 A9 9 0 1 0 12 3 M3 12 H21 M12 3 C15 6 15 18 12 21 C9 18 9 6 12 3", sell: "M12 17 V5 M7 9.5 L12 4.5 L17 9.5 M5 20.5 H19", pause: "M9 6 V18 M15 6 V18",
  doc: "M6 3 H14 L19 8 V21 H6 Z M14 3 V8 H19 M9.5 13 H15 M9.5 17 H15", info: "M12 3 A9 9 0 1 0 12 21 A9 9 0 1 0 12 3 M12 11 V16 M12 8 H12.01", eye: "M2.5 12 C6 5.5 18 5.5 21.5 12 C18 18.5 6 18.5 2.5 12 Z M12 9.5 A2.5 2.5 0 1 0 12 14.5 A2.5 2.5 0 1 0 12 9.5",
  spark: "M12 3 L13.8 9.2 L20 11 L13.8 12.8 L12 19 L10.2 12.8 L4 11 L10.2 9.2 Z",
};
export interface ViewRow { icon: ViewIcon; tone: ViewTone; title: string; sub: string }

// ---------------------------------------------------------------- the list

const EXAMPLE_LOOK: Record<string, [ViewIcon, ViewTone]> = { live: ["trend", "violet"], leaders_monthly: ["cal", "cyan"], calm_filter: ["shield", "green"], near_highs: ["up", "amber"], six_month: ["target", "blue"] };
/** "Weekly · 30 stocks · market filter": read from the example's own fields. */
export function exampleRow(x: Template): ViewRow {
  const [icon, tone] = EXAMPLE_LOOK[x.id] ?? ["trend", "blue"];
  return { icon, tone, title: x.title, sub: `${x.fields.cadence === "weekly" ? "Weekly" : "Monthly"} · ${x.fields.enterN} stocks · ${x.fields.filter === "none" ? "no market filter" : "market filter"}` };
}

/** One of the owner's rules. The queue and what a draft costs are said in full on the rule's own page. */
export function ruleRow(r: StoredRule, now = Date.now()): ViewRow {
  const idea = r.ideaNo ? ` · idea ${r.ideaNo} of yours` : "", on = r.result?.testedOn ?? r.testedOn ?? null, day = on ? ` (${dateWord(on)})` : "";
  const row = (icon: ViewIcon, tone: ViewTone, sub: string): ViewRow => ({ icon, tone, title: r.name, sub });
  if (r.experiment && r.state !== "retired" && (r.experiment.state === "requested" || r.experiment.state === "running")) return row("flask", "violet", experimentLine(r.experiment));
  switch (r.state) {
    case "draft": return row("pen", "blue", r.local ? "Saved on this device only · free until tested" : "Not locked yet · free until tested");
    case "queued": { const by = expectedBy(r.frozenAt); return row("clock", "cyan", waitsLate(r, now) ? "Waiting for its test, later than expected" : by ? `Waiting for its test, by ${dateWord(by)}` : "Waiting for its test"); }
    case "testing": return row("clock", "cyan", "Being tested now");
    case "tested": return row("info", "grey", r.hasResult ? `Tested · open to see the result${idea}` : `Tested · the result is ${NOT_YET}`);
    case "could_not_run": return row("warn", "amber", `The test could not run${idea}`);
    case "did_not_pass": return row("cross", "red", `Did not pass${day}${r.exploratoryOnly && r.fields.universe === "list" ? " · exploratory only" : ""}${idea}`);
    case "passed": return row("check", "green", `Passed on its own${day}${idea}`);
    case "experiment": return row("flask", "violet", `Paper experiment${r.experimentEnds ? ` until ${dateWord(r.experimentEnds)}` : ""}${idea}`);
    case "retired": return row("box", "grey", `Retired${idea}`);
  }
}

export interface PathMark { icon: ViewIcon; tone: ViewTone; title: string; note?: string; /** for a screen reader */ said?: string }

// ---------------------------------------------------------------- one rule

const STOPS = ["Draft", "Tested", "Result", "On paper"] as const;
const SAID: Record<StageMark, string> = { done: "done", now: "here now", next: "later", closed: "not reachable" };
/** The same way on a rule's page: what is behind it, where it stands, and what it cannot reach. */
export function pathOf(state: RuleState): PathMark[] {
  const at = stageOf(state), bad = state === "did_not_pass", good = state === "passed" || state === "experiment";
  return track(state).map((s, i): PathMark => {
    const [icon, tone]: [ViewIcon, ViewTone] = s.mark === "done" ? ["check", "blue"]
      : s.mark === "now" ? (bad ? ["cross", "red"] : good ? ["check", "green"] : state === "could_not_run" ? ["warn", "amber"] : ["clock", "cyan"]) : ["lock", "grey"];
    return { icon, tone, title: STOPS[i], said: `${STOPS[i]}: ${i === at ? SAID.now : SAID[s.mark]}` };
  });
}

export interface VerdictView { icon: ViewIcon; tone: ViewTone; title: string; line: string; /** how much of the ring is filled: the marks met; null: no marks to count */ share: number | null; /** the bar's height, or how long it has waited */ info: string | null }
/** The card at the head of a rule's page. The words are `verdict()`'s own; the title loses its full stop, and the day of a
 *  waiting rule's test moves into the line. */
export function verdictView(r: StoredRule, now = Date.now()): VerdictView {
  const v = verdict(r, now), res = r.result, marks = markRows(r), by = r.state === "queued" ? expectedBy(r.frozenAt) : null;
  const look: Record<RuleState, [ViewIcon, ViewTone]> = { draft: ["pen", "blue"], queued: ["clock", "cyan"], testing: ["clock", "cyan"], tested: ["info", "grey"], could_not_run: ["warn", "amber"], did_not_pass: ["cross", "red"],
    passed: ["check", "green"], experiment: ["check", "green"], retired: ["box", "grey"] };
  const [icon, tone] = look[r.state];
  return { icon, tone, title: r.state === "queued" ? "Waiting for its test" : v.head.replace(/\.$/, ""), line: r.state === "queued" ? (waitsLate(r, now) ? "Later than expected: the test has not run yet." : by ? `Expected by ${dateWord(by)}.` : `The day is ${NOT_YET}.`) : v.body,
    share: marks.length && r.state !== "queued" && r.state !== "testing" ? marks.filter((m) => m.met).length / marks.length : null,
    info: res?.ideaProgramme && r.ideaNo ? `${res.passMark ? `It had to clear ${res.passMark}: ` : ""}idea ${res.ideaProgramme} tested so far. The more ideas, the higher the bar.` : null };
}

/** The five marks: met green, not met red, not judged grey (never green). */
export const markView = (met: boolean | null): { icon: ViewIcon; tone: ViewTone; word: string } =>
  ({ word: markWord(met), ...(met === null ? { icon: "minus" as const, tone: "grey" as const } : met ? { icon: "check" as const, tone: "green" as const } : { icon: "cross" as const, tone: "red" as const }) });

export interface FigureView { label: string; value: string; note: string; tone: ViewTone }
/** The test in four figures: `tiles()`'s own values, with shorter labels. */
export function figures(r: StoredRule): FigureView[] {
  const [a, b, c, d] = tiles(r.result);
  return [{ ...a, tone: "blue" }, { ...b, tone: "violet" }, { ...c, value: c.value === "yes" ? "Yes" : c.value === "unlikely" ? "Unlikely" : c.value, note: c.note.replace(/^the range: /, ""), tone: c.value === "yes" ? "red" : c.value === "unlikely" ? "green" : "grey" },
    { ...d, label: "Smallest edge it can see", value: d.value.replace(/^above /, ""), note: d.note.replace(/^only an edge this big; /, ""), tone: "cyan" }];
}

// ---------------------------------------------------------------- the current rule

const IN_PROGRESS = ["scheduled", "running", "paused"];
/** What a run does with its rule now, over the rule's name. `bookEnded`: the run goes on, but the rule reached its own end line. */
export const runWord = (run: { kind: string; status: string }, bookEnded = false, /** no rule of the run trades any more (R17-APP-2) */ retired = false): "Running on paper" | "Retired" | "Ended" | "Replay" =>
  run.kind !== "paper" ? "Replay" : bookEnded || !IN_PROGRESS.includes(run.status) ? "Ended" : retired ? "Retired" : "Running on paper";
type Followed = { profile: { kind: string; name: string } | null } | null | undefined;
/** The card "Current rule" of the Rules page: the owner's own rule that a run plays now (`live`), else the rule of the run on the
 *  screen, as the page the card opens says it. `followed`: that run's profile, as read. `name` null: not known. */
export function currentRule(run: { id: number; kind: string; status: string }, live: { name: string; active_run_id: number | null } | undefined, followed: Followed, bookEnded: boolean, /** the same of the run that plays `live` */ liveEnded = false, retired = false) {
  const paper = run.kind === "paper", p = paper ? followed?.profile : null, own = live ?? (p?.kind === "custom" ? p : null);
  return { word: live && live.active_run_id !== run.id ? (liveEnded ? "Ended" : "Running on paper") : runWord(run, bookEnded, retired), own: !!own, name: own ? own.name : paper && followed === undefined ? null : "Trend momentum" };
}
/** What a saved rule of the owner's own does now, in the list and on its own page. Whether it ran before is not known here, so
 *  never "not started" (R4-APP-5). */
export const ownRuleNow = (main: boolean, side: boolean | null | undefined /* null: the side runs could not be read; undefined: on its way */, /** the main run reached its end line */ over = false) => (main ? (over ? "Ended at its end line" : "Running on paper") : side ? "On paper beside the main run" : side === null ? "Not the main run (the side runs could not be read)" : side === undefined ? "Not the main run (reading the side runs…)" : "Not running");
/** Under the name of a replay's rule, in place of what is said of the paper experiment. */
export const REPLAY_TAG = "On past data, not paper trading";
/** What the page of the running rule says of it. */
export interface RuleFacts { name: string; holds: string; decides: string; rows: (Omit<ViewRow, "icon"> & { /** a drawn path */ icon: string })[] }
/** Trend momentum in five rows: the facts of its pre-registration (docs/prereg/trend_momentum.md). `orderClock`: when orders go out,
 *  on the owner's clock and New York's. `filterOff`: a Flexible run without the market filter. */
export function currentRuleRows(orderClock: string, filterOff = false): ViewRow[] {
  return [
    { icon: "globe", tone: "blue", title: "Picks from", sub: "S&P 500 stocks of $5 or more that trade at least $50 million a day on average" },
    { icon: "trend", tone: "violet", title: "Looks for", sub: "The strongest, steadiest rises over the last 90 trading days; it buys from the top fifth" },
    { icon: "sell", tone: "amber", title: "Sells when", sub: "A stock leaves the top fifth, closes below its 100-day average, or has moved more than 15% in one day within those 90 days" },
    { icon: "cal", tone: "cyan", title: "Decides", sub: `After Tuesday's close; orders go out on Wednesday near the close: ${orderClock}` },
    filterOff ? { icon: "pause", tone: "amber", title: "Market filter", sub: "Off in this run: it buys whatever the market does" } : { icon: "pause", tone: "red", title: "Stays out when", sub: "SPY is below its 200-day average: buys nothing new, keeps what it holds" },
  ];
}
/** The three facts under its name; the level comes from the run. */
export const CURRENT_FACTS = { holds: "Up to 30", decides: "Weekly" } as const;
export const standardRule = (orderClock: string, filterOff: boolean): RuleFacts => ({ name: "Trend momentum", ...CURRENT_FACTS, rows: currentRuleRows(orderClock, filterOff).map((r) => ({ ...r, icon: VIEW_ICON[r.icon] })) });
/** A Custom run's rule: what stands in place of the standard rule's label and evidence. */
export const OWN_RULE = { tag: "Your own rule · paper only", page: "Its own page", pageSub: "Its test on past prices, its versions, and editing it", note: (ended: boolean) => `These are its newest saved settings.${ended ? "" : " A change you save applies from the next session."}`, why: (ended: boolean) => (ended ? "Why it ran anyway" : "Why it runs anyway") } as const;
/** The ten-year test as a row; the whole verdict is in the sheet it opens. Nothing known is never green. */
export function tenYearRow(exp: Experiment | null, filterOff = false, /** lib/safetychecks.ts busyBeat */ busy: string | null = null): ViewRow {
  const row = (icon: ViewIcon, tone: ViewTone, title: string, sub: string): ViewRow => ({ icon, tone, title, sub: filterOff && exp ? `${sub}. Tested with the market filter on; this run has it off` : sub });
  if (!exp && busy) return row("info", "grey", "Ten-year test: not reported in this minute", `The engine sends it again after this (now ${busy})`);
  if (!exp) return row("info", "grey", `Ten-year test: ${NOT_YET}`, "The engine sends it while it runs");
  if (exp.evidence !== "failed_gate_b") return row("info", "grey", "Ten-year test", experimentView(exp).text);
  return retesting(exp) ? row("clock", "amber", "Ten-year test: being re-run", "Until a new result is in, it counts as not passed")
    : row("cross", "red", "Ten-year test: did not pass", "After costs it did not reach the pass mark");
}
