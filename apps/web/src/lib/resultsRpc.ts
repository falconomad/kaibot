// #1363 / #1291 / #1290 (migration 0078): the Results page's tracking report and monthly statement. Kept out of
// lib/api.ts on purpose, as lib/rulesRpc.ts is (#1437): only the lazily loaded Results and Rule pages import this, so it
// is not in the first load (size budget, #297). Each answer is null while its function is not in the database.
import { optionalRpc as call } from "./api";

export const resultsRpc = {
  /** Live against the replay, from the weekly tracking report. */
  tracking: async (run: number) => call("kb_tracking", { p_run: run, p_rule: null }),
  /** The month's statement and its fills ("YYYY-MM-01"; null: this month). */
  statement: async (run: number, month: string | null) => call("kb_statement", { p_run: run, p_month: month }),
};
