// F2 (#1912): how a run's level is changed. A run started from a Guided, Flexible or Custom profile saves the profile
// with the new level (kb_profile_save; the server queues set_level for the run, applied from the next session). A
// kaibo default run keeps Balanced (its level is locked). A run from before profiles, or a server without them, keeps
// the set_level command. Pure: levelchange.test.ts.
import type { RunProfile } from "./types";

export type LevelVia =
  | { kind: "command" }
  | { kind: "locked" }
  | { kind: "profile"; profile: NonNullable<RunProfile["profile"]> };

export function levelChangeVia(rp: RunProfile | null | undefined): LevelVia {
  const p = rp?.profile;
  if (!p || p.archived) return { kind: "command" };
  if (p.kind === "default") return { kind: "locked" };
  return { kind: "profile", profile: p };
}
