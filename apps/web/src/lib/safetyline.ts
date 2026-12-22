// The Safety page's one status sentence (docs/design/page_map_v5.md section 2; content_guide.md section 6): the state
// first, in bold, then what happens next. Built only from what the page already knows (the engine chip, the run, the
// halts in force); it says nothing it cannot see, so no time or date is invented.
import { NAME } from "../brand/brand";
import type { Run } from "./api";

const end = (t: string) => t.replace(/[.\s]+$/, "");

export interface SafetyLine { tone: "ok" | "calm" | "warn" | "red"; state: string; next: string }

export function safetyLine(input: {
  run: Pick<Run, "kind" | "status">;
  chip: { live: boolean; asleep: boolean; journal?: boolean; late?: boolean; note: string; sub: string } | null;
  /** halts or safety problems in force (the shell's red list) */
  red?: string[];
  /** amber items ("Heads up") */
  warn?: string[];
}): SafetyLine {
  const { run, chip } = input;
  const red = (input.red ?? []).map(end), warn = (input.warn ?? []).map(end);
  if (run.kind === "replay") return { tone: "calm", state: "Replay.", next: "This is past data; nothing here sends orders." };
  if (!["scheduled", "running", "paused"].includes(run.status))
    return { tone: "calm", state: "This run has ended.", next: `${NAME} sends no orders for it. Start a new paper run in Settings › Runs and profiles.` };
  if (!chip) return { tone: "calm", state: "Checking…", next: "" };
  if (chip.journal) return { tone: "red", state: "Halted:", next: `${chip.note}.` };
  if (red.length) return { tone: "red", state: "Halted:", next: `${red[0]}${red.length > 1 ? ` (and ${red.length - 1} more)` : ""}.` };
  if (!chip.live && !chip.asleep)
    return { tone: "warn", state: `${NAME} is not running.`, next: "It cannot send orders until it is back." };
  if (run.status === "paused") return { tone: "warn", state: "Buying paused.", next: `${NAME} still sells.` };
  if (warn.length) return { tone: "warn", state: "Heads up:", next: `${warn[0]}.` };
  if (chip.asleep)
    return { tone: "ok", state: "All good.", next: `${NAME} is off while the market is closed${chip.sub.startsWith("starts") ? `; it ${chip.sub}` : ""}.` };
  return { tone: "ok", state: "All good.", next: `${NAME} is running.` };
}
