// The profiles API's refusals in words (contract "Error codes"): the server refuses, never clamps.
import { NAME } from "../brand/brand";
import { mayHaveArrived, refusal, why } from "../lib/errorwords";
import { whyRefused } from "../lib/runrefusal";
import { rowOf } from "../lib/safetynets";
import { NOT_SENT } from "../lib/writes";

/** A refused write, in words; one without an answer stays what it is (errorwords.writeFailed says so). */
export const profileRefusal = (e: unknown): unknown => (mayHaveArrived(e) ? e : e instanceof Error && e.message === NOT_SENT ? e : refusal(profileErrorWords(e)));

/** The profile or rule no longer exists (deleted here or on another device). */
export const ruleGone = (e: unknown): boolean => (e as { code?: unknown } | null)?.code === "P0002";
export const RULE_GONE = "This rule no longer exists.";

export function profileErrorWords(e: unknown): string {
  const x = e as { code?: string; hint?: string; message?: string };
  const hint = x?.hint ? String(x.hint) : "";
  const said = x?.message ? why(e) : `${NAME} did not answer`;
  switch (x?.code) {
    case "42501": return "only the owner can change profiles";
    case "P0002": return "this profile or run no longer exists";
    case "22023": return hint === "level" ? "the level does not match the profile" : hint === "amount" ? "the pot must be $1,000 to $100,000"
      : hint === "name" ? "the name must be 1 to 40 characters" : rowOf(hint) ? `this value is not allowed (${rowOf(hint)!.name})` : said;
    case "KB412": return whyRefused(hint); // 0111: the run it was to replace
    case "KB428": return hint === "replace main run" ? "type replace main run to confirm" : "a safety net is off: confirm with the two words turn off";
    case "KB409": return `the profile was saved somewhere else in the meantime (now version ${hint || "newer"}); look again and retry`;
    case "55000": return hint === "side_runs" ? `side runs start once ${NAME}'s evening simulation is running`
      : hint === "market_filter" ? "a run without the market filter waits until that idea has been tested. Switch the filter on to start now"
      : hint === "profile" ? "this profile already has a side run"
      : said; // several refusals share this code without a hint (a side run that is over, a profile in use): the server's own words
    case "23505": return hint === "name" ? "another profile already has this name" : said;
    case "54000": return /profiles/.test(said) ? "you have 20 profiles, the most there can be: delete one in Settings, under Runs and profiles" : said; // or "at most 5 side runs at once"
    default: return said;
  }
}
