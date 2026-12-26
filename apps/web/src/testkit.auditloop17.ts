// Audit loop, round 17: rows the engine itself wrote (testkit.auditloop17.rows.json: the book engine on the simulated venue, once with
// the engine of main and once with the one being fixed; made by the scripts in the audit loop's round17), with what kb_health and kb_book
// answer over them. Read by both apps' tests (auditloop17).
import ROWS from "./testkit.auditloop17.rows.json";
import type { Engine, Raw } from "./testkit.auditloop16";

export type Raw17 = Raw & { status: "running" | "paused"; end_reason: string | null; amount: number; started_on: string };
export const raw17 = (name: string, engine: Engine) => (ROWS as unknown as Record<string, Record<Engine, Raw17>>)[name][engine];
export const ENGINES = ["main", "fix"] as const;
export const both = <T extends readonly unknown[]>(rows: readonly T[]) => rows.flatMap((c) => ENGINES.map((e) => [...c, e] as const));
/** The run as the database has it (kb_overview's `run`). */
export const runOf = (r: Raw17) => ({ id: r.run, amount_usd: r.amount, status: r.status, end_reason: r.end_reason, started_on: r.started_on });

/** R17-APP-1: [what, rows, the books and the broker are said to disagree] */
export const BOOKS: [string, string, boolean][] = [
  ["the paper account applied the split this morning and the check-in agrees again", "split-fixed", false],
  ["the owner accepted the difference: the evening after, the close finds it again", "fee-night", false],
  ["the owner accepted the difference: the next day", "fee-day", false],
  ["accepted, and at the close more is missing", "fee-and-more", true],
  ["accepted and healed the same day, two clean closes, and the same amount is missing again", "healed-night", true],
  ["accepted, and $2 more is missing since: within the engine's tolerance of $5", "drift-night", false],
  ["accepted at the Mac's command line: the engine writes and reports the same as after a difference that healed and came back", "cli-night", true],
];

/** R17-APP-3: [what, rows, the state line, the owner is needed] */
const THREE = "paused after three daily stops · resume when ready";
export const PAUSED: [string, string, string, boolean][] = [
  ["the day kaibo paused after three daily stops", "three-same", THREE, true],
  ["the day after", "three-day", THREE, true],
  ["resumed, and paused by the owner a day later", "three-owner", "paused by you", false],
  ["paused by the owner while kaibo's own pause stood", "three-pause-again", "paused by you", false],
  ["resumed the day after", "three-resumed", "nothing blocks new buys", false],
];

/** R17-APP-2: [what, rows, the state line] */
export const RETIRED: [string, string, string][] = [
  ["a new run started after the rule was retired", "retired-new", "the rule is retired · no new buys until you switch it back on"],
  ["a second new run", "retired-later", "the rule is retired · no new buys until you switch it back on"],
  ["the run whose book fell to its end line", "retired-old", "the book reached its end · no new buys in this run"],
];
export const reenableOf = (r: Raw17) => (r.beat.detail as { multi_day: { rules: Record<string, { reenable: string }> } }).multi_day.rules.trend_momentum.reenable;

/** R17-APP-4: [what, rows, "Since you last looked" says this of the books, and never that] */
export const SPLIT = "KO: a split is not applied in the paper account · no buys of KO, other buys go on";
export const CLOSES: [string, string, string, RegExp][] = [
  ["a split the paper account has not applied, three evenings on", "split-night", `warn ${SPLIT} (4 times)`, /Books differ from the broker/],
  ["the morning after", "split-morning", `warn ${SPLIT} (4 times)`, /Books differ from the broker/],
  ["a difference the owner accepted is there again at the close", "fee-night", "warn Books differ from the broker by what you accepted", /^red Books differ from the broker$/],
  ["accepted, and at the close more is missing", "fee-and-more", "red Books differ from the broker", /accepted/],
  ["accepted and healed, two clean closes, and the same amount is missing again", "healed-night", "red Books differ from the broker", /accepted/],
  ["accepted, and $2 more is missing since, three evenings on", "drift-night", "warn Books differ from the broker by what you accepted (3 times)", /^red Books differ/],
  ["shares accepted, and $3 of cash is missing beside them", "small-gap", "warn Books differ from the broker by what you accepted", /^red Books differ/],
];
/** The lines of the books, from the engine's own events of the last days. */
export const bookLines = (lines: { tone: string; text: string }[]) => lines.map((l) => `${l.tone} ${l.text}`);
