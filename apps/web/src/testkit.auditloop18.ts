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

/** R18-APP-2: the run whose book fell to its end line: [what, the rows, the rule is retired still]. After a restart the
 *  engine's check-in says only that the book ended; before it, it has the book's line too. */
export const OVER: [string, string, boolean][] = [
  ["the owner switched the rule back on and started kaibo again", "reenabled", false], ["eight days after that", "reenabled-later", false],
  ["kaibo was started again without it", "restarted", true]];
export const PASSED = (retired: boolean) => `The pot passed its end line (21% below its peak): kaibo buys ${retired ? "nothing more in this run" : "again only in a new run"}`;
export const THEN = "Then start a new paper run: this one buys nothing more.";
/** main's engine paused these runs once more; the words of a running one are asked */
export const going = (r: Raw17): Raw17 => ({ ...r, status: "running", beat: { ...r.beat, detail: { ...r.beat.detail, entry_block: null, entry_block_why: null, trading_state: "active" } } });
/** R18-APP-3: what the row and the sheet say from the close that found a difference until the engine compares again */
export const CLOSE_ROW = "1 difference at the last close · compared again at the next session start";
export const CLOSE_SHEET = ["At the last close kaibo's books and the broker differed.", "kaibo compares them again at the next session start and stops new buys if they still differ.", "$40.00 less at the broker", "16:00 ET"];
