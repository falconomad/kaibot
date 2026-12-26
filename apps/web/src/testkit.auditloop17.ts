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
];
