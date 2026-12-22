// What Safety shows of kaibo's health answer, put together once for the web's page and the phone app's: the trading state, the status card with its facts, and the list of checks.
import type { Health, Overview, Run } from "./api";
import type { DeadmanState } from "./deadman";
import { haltFeedFrom } from "./haltfeed";
import { type Link, checkRows, heroFacts, heroView, lostSight } from "./safetycards";
import { safetyView } from "./safetyview";
import type { StopFacts } from "./stopfacts";
import { tradingState } from "./tradingstate";

/** The chip's fields that this page reads. */
export interface EngineChip { live: boolean; asleep: boolean; text: string; sub: string; note: string; journal?: boolean; checking?: boolean; host?: string }
type Input = { /** the engine's chip from the same answer (the shell's engineChip) */ chipOf: () => EngineChip; h: Health; run: Run; overview: Overview | undefined; risk?: { severity: string; items: string[] } | null; red?: string[]; link?: Link | null; stops: StopFacts;
  dm: DeadmanState | null | undefined; dmFailed: boolean; netsOff: string[] | null; netsFailed: boolean };
function build(o: Input) {
  const { h, run, overview, risk, red, stops, dm } = o;
  const chip = o.chipOf();
  const view = safetyView({ h, dm, run, stops, chip: chip as never }), engine = view.engine, lost = lostSight(o.link, engine);
  const ts = run.kind === "paper" ? tradingState(run, { pending_commands: [], halts_today: [], ...(overview ?? {}), heartbeat: h.heartbeat }, h.events) : null;
  // a breach is a halt even where the shell's red list has not got it (the risk strip's items)
  const hero = heroView({ run, chip, ts, beat: engine, lost, red: red?.length ? red : risk?.severity === "breach" ? risk.items : [], warn: risk?.severity === "warn" ? risk.items : [] });
  return { chip, view, ts, lost, hero, facts: heroFacts({ run, chip, beat: engine, lost, tone: hero.tone }),
    rows: checkRows({ checks: view.checks, dead: view.dead, dm, dmFailed: o.dmFailed, engine, guard: h.heartbeat.find((b) => b.process === "watchdog"), recon: view.recon,
      lastRead: haltFeedFrom(engine?.detail)?.lastRead ?? null, chip, lost, netsOff: o.netsOff, netsFailed: o.netsFailed }) };
}
/** Null when the answer has a shape this page cannot read: it then says so, and the controls beside it stay (#1933). */
export function pageFacts(o: Input): ReturnType<typeof build> | null {
  try { return build(o); } catch { return null; }
}
