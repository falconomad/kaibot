// The profiles API's refusals in words (contract "Error codes"): the server refuses, never clamps.
import { NAME } from "../brand/brand";
import { rowOf } from "../lib/safetynets";

export function profileErrorWords(e: unknown): string {
  const x = e as { code?: string; hint?: string; message?: string };
  const hint = x?.hint ? String(x.hint) : "";
  switch (x?.code) {
    case "42501": return "only the owner can change profiles";
    case "P0002": return "this profile or run no longer exists";
    case "22023": return hint === "level" ? "the level does not match the profile" : `this value is not allowed${rowOf(hint) ? ` (${rowOf(hint)!.name})` : ""}`;
    case "KB428": return hint === "replace main run" ? "type replace main run to confirm" : "a safety net is off: confirm with the two words turn off";
    case "KB409": return `the profile was saved somewhere else in the meantime (now version ${hint || "newer"}); look again and retry`;
    case "55000": return hint === "side_runs" ? `side runs start once ${NAME}'s evening simulation is running`
      : hint === "market_filter" ? "a side run without the market filter waits until that idea has been tested"
      : hint === "profile" ? "this profile already has a side run"
      : "this profile is in use and cannot be changed that way";
    case "23505": return "another profile already has this name";
    case "54000": return "there are already as many as allowed (20 profiles, 5 side runs)";
    default: return x?.message ? String(x.message) : `${NAME} did not answer`;
  }
}
