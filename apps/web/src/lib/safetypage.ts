// What Safety shows of kaibo's health answer, put together once for the web's page and the phone app's: the trading state, the status card with its facts, and the list of checks.
import { alarmFacts } from "./alarmfacts";
import type { Close } from "./accountread";
import type { Health, Overview, Run } from "./api";
import type { DeadmanState } from "./deadman";
import { haltFeedFrom } from "./haltfeed";
import { dbUnreachable } from "./ownernotes";
import { PAUSED_OR_ON } from "./pausewords";
import { type Link, checkRows, cutOff, heroFacts, heroView, lostSight } from "./safetycards";
import { safetyView } from "./safetyview";
import { serverNow } from "./serverclock";
import type { StopFacts } from "./stopfacts";
import { fromHealth, withHealth } from "./shellstate";
import { tradingState } from "./tradingstate";

/** How well this page still sees kaibo. Its check-in comes with two reads, so one that fails takes nothing away: only when
 *  the health answer fails and there is no overview, or the overview fails and the health found nothing out (W9-5). */
export const healthLink = (link: Link | null | undefined, failed: boolean, error: unknown, overview: boolean): Link => ({ offline: !!link?.offline, dbDown: !!link?.dbDown || (failed && !overview), off: !!link?.off,
  answered: link?.dbDown ? !!link.answered : failed && !dbUnreachable(error) });

/** The chip's fields that this page reads. */
export interface EngineChip { live: boolean; asleep: boolean; text: string; sub: string; note: string; journal?: boolean; checking?: boolean; host?: string }
/** What needs a look, where it is not known whether the run is still paused (#2119). */
export const unsureItems = (items: string[]) => items.map((t) => (t === "Buying paused" ? PAUSED_OR_ON : t));
type Input = { /** lib/commandstore usePauseUnsure */ unsure?: boolean; /** the engine's chip from the same answer (the shell's engineChip) */ chipOf: () => EngineChip; h: Health; run: Run; /** the run the other pages show, when it is another */ viewed?: Run | null; overview: Overview | undefined; risk?: { severity: string; items: string[] } | null; red?: string[]; link?: Link | null; stops: StopFacts;
  /** the run's last comparison of a close */ close?: Close | null; dm: DeadmanState | null | undefined; dmFailed: boolean; netsOff: string[] | null; netsFailed: boolean; /** the health answer's last re-read failed */ unread?: boolean };
function build(o: Input) {
  const { h, overview, risk, red, stops, dm } = o, run = o.unsure ? { ...o.run, unsure: true } : o.run;
  const chip = o.chipOf();
  // one list for the card, the weekly row and "waiting": what either answer names (they are up to 15 seconds apart). A health
  // answer that could not be read again names what may be long done: then the overview's alone
  const answer = { ...(!overview ? fromHealth(h, run) : o.unread ? overview : withHealth(overview, h, run)), heartbeat: h.heartbeat };
  const engine = h.heartbeat.find((b) => b.process === "engine"), lost = lostSight(o.link, engine), view = safetyView({ h, close: o.close, dm, run, stops, chip: chip as never, lost, pending: answer.pending_commands });
  const ts = run.kind === "paper" ? tradingState(run, answer, h.events) : null;
  // the sheet's line: an old check-in out of sight is not "Not running" (W9-5)
  const line = ts && lost ? tradingState(run, answer, h.events, serverNow(), !o.link?.offline, NaN, !!o.link?.answered) : ts;
  const alarms = alarmFacts({ events: h.events, run: o.run, viewed: o.viewed, stops }); // R17-QA-3
  // a breach is a halt even where the shell's red list has not got it (the risk strip's items)
  const hero = heroView({ unsure: o.unsure, run, chip, ts, beat: engine, lost, answered: !o.link?.offline && !!o.link?.answered, red: red?.length ? red : risk?.severity === "breach" ? risk.items : [], warn: [...(risk?.severity === "warn" ? risk.items : []), ...alarms.filter((f) => f.key === "unjudged" || f.key === "refused").map((f) => f.title)] });
  return { chip, view, ts, line, lost, hero, alarms, facts: heroFacts({ unsure: o.unsure, run, chip, beat: engine, lost, tone: hero.tone, pending: answer.pending_commands }),
    rows: checkRows({ checks: view.checks, dead: view.dead, dm, dmFailed: o.dmFailed, engine, guard: h.heartbeat.find((b) => b.process === "watchdog"), recon: view.recon,
      lastRead: haltFeedFrom(engine?.detail)?.lastRead ?? null, chip, lost, unread: o.unread || cutOff(o.link), netsOff: o.netsOff, netsFailed: o.netsFailed }) };
}
/** Null when the answer has a shape this page cannot read: it then says so, and the controls beside it stay (#1933). */
export function pageFacts(o: Input): ReturnType<typeof build> | null {
  try { return build(o); } catch { return null; }
}
