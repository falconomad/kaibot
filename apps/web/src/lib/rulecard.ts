// The live rule's card as data (kb_rule_card, migration 0071, applied 12 Dec 2026; shape in docs/ops/results_rpc.md and
// on #1353). Used by the Rule page's Evidence for "Ideas tested" (#1338 follow-up). Pure parsing; the call is
// optionalRpc, so an answer from a database without the function is null and the page keeps "not available yet".
// Only the Rule page imports this (lazy), so it stays out of the first load.
import { optionalRpc } from "./api";
import { NOT_YET } from "./rule";

export interface IdeasTested { count: number | null; configurations: number | null; reason: string | null }

const n = (v: unknown) => { const x = typeof v === "string" && v !== "" ? Number(v) : v; return typeof x === "number" && Number.isFinite(x) && x >= 0 ? x : null; };

export function ideasTestedFrom(raw: unknown): IdeasTested | null {
  const o = raw && typeof raw === "object" ? (raw as Record<string, unknown>).ideas_tested : null;
  if (!o || typeof o !== "object") return null;
  const r = o as Record<string, unknown>;
  return { count: n(r.count), configurations: n(r.configurations), reason: typeof r.reason === "string" && r.reason.trim() ? r.reason.trim() : null };
}

/** "This rule is 1 of 14 ideas tested in the programme (1,234 configurations)." or "not available yet" (with the
 *  server's reason when it gives one). Never a guessed number. */
export function ideasTestedLine(t: IdeasTested | null): string {
  if (!t || t.count === null) return t?.reason ? `${NOT_YET}: ${t.reason.replace(/\.$/, "")}` : NOT_YET;
  const conf = t.configurations !== null ? ` (${t.configurations.toLocaleString("en-US")} configuration${t.configurations === 1 ? "" : "s"})` : "";
  return `This rule is 1 of ${t.count.toLocaleString("en-US")} idea${t.count === 1 ? "" : "s"} tested in the programme${conf}`;
}

export const ruleCard = () => optionalRpc("kb_rule_card");
