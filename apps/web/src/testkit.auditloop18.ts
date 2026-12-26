// Audit loop, round 18: rows the engine itself wrote (testkit.auditloop18.rows.json: the book engine on the simulated venue, once with
// the engine of main and once with Monday's; made by the scripts in the audit loop's round18/app_proofs), with what kb_health and
// kb_book (0129) answer over them. Read by both apps' tests (auditloop18) and by tests/test_audit_loop_18_0129_sql.py.
import type { Engine } from "./testkit.auditloop16";
import type { Raw17 } from "./testkit.auditloop17";
import ROWS from "./testkit.auditloop18.rows.json";

export const raw18 = (name: string, engine: Engine) => (ROWS as unknown as Record<string, Record<Engine, Raw17>>)[name][engine];
/** The same answer from a database without 0129: kb_book says nothing of the difference. `difference`: another answer in its place. */
export function without(r: Raw17, difference?: unknown): Raw17 {
  const b = JSON.parse(JSON.stringify(r.kb_book)) as { reconciled: { difference?: unknown } };
  if (difference === undefined) delete b.reconciled.difference; else b.reconciled.difference = difference;
  return { ...r, kb_book: b };
}
/** R18-APP-1: a cash difference accepted on 16 Dec that never heals: the accept is no longer among kb_health's 80 newest events. */
export const LONG: [string, string][] = [["the evening, five weeks after the accept", "accepted-long"], ["the day after", "accepted-long-day"]];
export const TOOK = /^warn Books differ from the broker by what you accepted( \(\d times\))?$/, OPEN = /^red Books differ from the broker( \(\d times\))?$/;
