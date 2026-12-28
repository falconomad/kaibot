// The Rule page (R1, #1339) and the Change level sheet (R2, #1340): docs/design/rule_page.md, epic #1337 stage 1.
// "What does kaibo follow, how good is it, what happens next, and what can I change?" on one page, read-only except
// for the level. The level is sent with the existing `set_level` command only, after a confirmation, with one
// idempotency key per intent (lib/intentkey.ts, W4-09). Nothing here can loosen a hard limit: the three levels are
// the profiles' own, which only tighten HARD_CEILINGS. Paper only: there is no live-trading control anywhere.
// Go / no-go's content lives here now (UI-15): the ten-year verdict in Evidence, the other rules and the closed-trade
// report under "Other rules tested". The retired day rules' pages (Strategy, Fine-tune, their My lists) were removed
// (#1602, owner 17 Dec 2026).
import { useQuery } from "@tanstack/react-query";
import { Suspense, lazy, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Back } from "../components/Back";
import { engineChip, livePot, useRunCtx } from "../components/Shell";
import { engineDetail, experimentsOf, Whole } from "../components/Experiment";
import { Sheet } from "../components/Sheet";
import { useTracking } from "../components/AgainstTest";
import { FactStrip, ListCard, ListLoading, ListRow, SectionHead } from "../components/Cards";
import { ErrorState } from "../components/States";
import { OWN_RULE, REPLAY_TAG, VIEW_ICON, runWord, standardRule, tenYearRow, type RuleFacts } from "../lib/rulesview";
import { savedPath } from "../profiles/builder/paths";
import { runFacts, useRunProfile } from "../profiles/runs";
import { bpPct, verdictText } from "../lib/tracking";
import { Accordion } from "../components/Accordion";
import { useBook } from "../components/useBook";
import { type Level, type Overview, type Run, api } from "../lib/api";
import { levelPlan } from "../lib/derive";
import { engineDetail as beatDetail, findExperiment, multiDayFrom, noneActive, type Experiment } from "../lib/experiment";
import { experimentView } from "../lib/experimentwords";
import { RETIRED_RULE, THEN_NEW } from "../lib/retired";
import { busyBeat } from "../lib/safetychecks";
import { bookLine } from "../lib/multiday";
import { heldBook, mtmCurve } from "../lib/book";
import { dateWord } from "../lib/fmt";
import { nextAction, saleAsked, sessionsFrom, etAt } from "../lib/nextaction";
import { serverNow } from "../lib/serverclock";
import { commandText } from "../lib/explain";
import { tenYearVerdict, whyItRuns } from "../lib/ruleEvidence";
import { paperRecord } from "../lib/paperrecord";
import { ideasTestedFrom, ideasTestedLine, ruleCard } from "../lib/rulecard";
import {
  HOLDINGS_EFFECT, LEVEL_ORDER, endsRule, holdingsEffect, LOCKED_ROWS, LOCKED_WHY, NOT_YET, OWN_EFFECT, SAYS_DAY, endLineNote, backWord, decideWord, levelCardLines, levelFrom, levelName, levelOptionLines,
  nextOrders, ownLimits, pct1, sendClock, type OwnLimits,
  lostLine,
} from "../lib/rule";
import { Gate as OtherRulesReport } from "./Gate";
import { NAME, REPO_DIR } from "../brand/brand";
import "./rule.css";
import "./ruleview.css";
import { useLevelChange } from "../lib/useLevelChange";
import { runEnd } from "../lib/endline";

const RULE = "trend_momentum", RunRule = lazy(() => import("../profiles/builder/RunRule"));
const cap = (s: string) => s[0].toUpperCase() + s.slice(1);
/** The rule's written test plan (its pre-registration) in the public repository. */
const PREREG_URL = `https://github.com/falconomad/${REPO_DIR}/blob/main/docs/prereg/trend_momentum.md`;
const obj = (v: unknown): Record<string, unknown> | null => (v && typeof v === "object" && !Array.isArray(v) ? v as Record<string, unknown> : null);
const ACTIVE = ["scheduled", "running", "paused"];

export function Rule() {
  const { run, overview, red, link } = useRunCtx();
  const now = serverNow();
  const detail = engineDetail(overview?.heartbeat);
  const md = multiDayFrom(detail);
  const line = bookLine(obj(detail)?.multi_day, run.id);
  const exp = findExperiment(RULE, experimentsOf(overview?.heartbeat));
  const health = useQuery<{ events?: Parameters<typeof nextAction>[0]["events"] }>({ queryKey: ["health"], queryFn: api.health, enabled: false });
  const calendar = useQuery<{ sessions?: string[] } | null>({ queryKey: ["market-notices"], queryFn: () => import("../lib/notices").then((m) => m.fetchNotices()), enabled: false });
  const sessions = sessionsFrom(etAt(now).day, calendar.data?.sessions, obj(detail)?.next_open);
  const paper = run.kind === "paper";
  // whose rule this run follows: nothing is said of the standard one until that is known
  const rp = useRunProfile(run.id, paper), wait = paper && rp.isPending, unknown = paper && rp.isError && rp.data === undefined, known = !wait && !unknown;
  const own = rp.data?.profile?.kind === "custom" ? rp.data.profile : null, filterOff = runFacts(run, rp.data).filterOff, standard = known && !own;
  const next = nextOrders(now, sessions, obj(detail)?.multi_day, standard);
  const runEnded = paper && !ACTIVE.includes(run.status);
  const bookEnded = paper && (line?.ended === true || md?.bookEnded === true);
  const ended = runEnded || bookEnded, retired = paper && noneActive(md);
  const chip = overview ? engineChip(overview, run, undefined, now, link) : null;
  const halted = paper && !ended && (red?.length ?? 0) > 0 ? red![0] : null;
  const card = (rule: RuleFacts, tag: string) => <RuleCard rule={rule} word={runWord(run, bookEnded, retired)} retired={retired} over={ended} tag={paper ? tag : REPLAY_TAG} ended={bookEnded ? line : null} runEnded={runEnded ? run : null}
    level={levelPlan(run, overview?.segments).current ?? run.level ?? null} halted={halted} />;
  const end = runEnd(overview, run), limits = own ? ownLimits(own.current.settings) : undefined;

  return (
    <>
      {/* page map v6 (#1600): the current rule's page, under the Rules tab */}
      <Back to="/rule/rules" label="Rules" />
      <div className="rule-cols">
        <div className="rule-col">
          {wait ? <ListLoading rows={5} label="Loading the rule" /> : unknown ? <ErrorState what="The rule of this run" error={rp.error} retry={() => { void rp.refetch(); }} />
            : own ? <Suspense fallback={<ListLoading rows={5} label="Loading the rule" />}><RunRule p={own}>{(r) => card(r, OWN_RULE.tag)}</RunRule></Suspense>
            // the weekly orders' time on the viewer's clock and New York's; a day is needed for summer and winter time
            : card(standardRule(next ? sendClock(next.send) : "15:50 ET", filterOff), exp ? experimentView(exp).text : "Experiment · paper only")}
          {known && <section aria-labelledby="ev-h" id="evidence" className="rv-group">
            <SectionHead id="ev-h">{own ? "Its record" : "Evidence"}</SectionHead>
            <Evidence run={run} overview={overview} exp={exp} own={own?.id ?? null} filterOff={filterOff} ended={ended} />
          </section>}
          {standard && <section aria-labelledby="other-h" className="rule-rows">
            <h2 id="other-h" className="sr-only">More about this rule and the others</h2>
            <Accordion title="Other rules tested" hint="good enough for real money?" id="other-rules">
              <OtherRulesReport embedded />
            </Accordion>
          </section>}
        </div>
        <div className="rule-col">
          {paper && !ended && !unknown && (
            <section className="card" aria-labelledby="lv-h">
              <h2 id="lv-h">What you can change</h2>
              {overview && known ? <LevelCard run={run} overview={overview} fall={line?.drawdownPct ?? null} endPct={(end?.source === "book" ? null : limits?.endPct) ?? end?.pct ?? null} own={limits}
                halted={halted} offline={chip ? !chip.live : false} lost={chip?.lost ? chip.text : null} nextOpen={obj(detail)?.next_open} />
                : <span className="sk sk-card" role="status" aria-label="Loading the level" />}
            </section>
          )}
          {paper && runEnded && (
            <section className="card"><h2>What you can change</h2>
              <p className="muted" style={{ margin: 0 }}>This run has ended. Start a new paper run in <Link to="/settings">Settings</Link>, under Runs and profiles.</p></section>
          )}
          {paper && !ended && (
            <section className="card" aria-labelledby="nx-h">
              <h2 id="nx-h">What happens next</h2>
              <NextBlock run={run} overview={overview} next={next} live={chip?.live ?? false} asleep={chip?.asleep ?? false}
                journal={chip?.journal === true} lost={chip?.lost === true} now={now} calendar={calendar.data?.sessions} events={health.data?.events} />
            </section>
          )}
          {standard && <section className="card" aria-labelledby="lk-h">
            <h2 id="lk-h">What {NAME} decides, not you</h2>
            <ul className="rule-locked">
              {LOCKED_ROWS.map((r) => (
                <li key={r.label}>
                  <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
                    <path d="M6 11 H18 V20 H6 Z M8.5 11 V8 A3.5 3.5 0 0 1 15.5 8 V11" /></svg>
                  <span><span className="rule-locked-label">{r.label}</span><span className="muted">{r.value}</span></span>
                </li>
              ))}
            </ul>
            <p className="muted" style={{ marginBottom: 0, fontSize: "var(--t-sm)" }}>{LOCKED_WHY}</p>
          </section>}
        </div>
      </div>
    </>
  );
}

// ---------------------------------------------------------------- 1. the rule card

function RuleCard({ rule, word, tag: label, ended, over, retired, runEnded, level, halted }: { rule: RuleFacts; word: string; tag: string; /** no rule of the run trades any more */ retired: boolean;
  ended: ReturnType<typeof bookLine>; /** the run, or its book, has ended (after a restart the engine says that without the line) */ over: boolean; runEnded: Run | null; level: Level | null; halted: string | null }) {
  const tag = ended ? `Ended: the pot fell ${pct1(ended.drawdownPct)} below its peak`
    : runEnded ? `This run has ended${runEnded.end_reason ? `: ${runEnded.end_reason}` : ""}`
    : over ? "Ended at its end line" : label;
  return (
    <>
      <section className="lc" aria-label={rule.name}>
        <div className="lc-top"><span className="lc-chip big tn-violet" aria-hidden="true"><svg className="lc-ic" width="27" height="27" viewBox="0 0 24 24"><path d={VIEW_ICON.trend} /></svg></span>
          <div className="lc-words"><span className="lc-sub">{word}</span><h1 className="rv-name">{rule.name}</h1><span className="lc-sub rv-exp"><Whole text={tag} /></span></div></div>
        <FactStrip facts={[{ label: "Holds", value: rule.holds }, { label: "Decides", value: rule.decides }, { label: "Level", value: level ? levelName(level) : "Not known" }]} />
      </section>
      {halted && <ListCard label="Level"><ListRow icon={VIEW_ICON.lock} tone="red" to="/safety" title={<span role="alert">No level change until this is cleared</span>} sub={`${halted}. Open Safety`} /></ListCard>}
      <SectionHead>What it does</SectionHead>
      <ListCard label="What it does">{rule.rows.map((r) => <ListRow key={r.title} icon={r.icon} tone={r.tone} title={r.title} sub={<span className="rv-fact">{r.sub}</span>} />)}</ListCard>
      {retired ? <p className="muted" style={{ margin: 0 }}>{RETIRED_RULE} <Link to="/safety">Safety</Link> has the line to add.{over && ` ${THEN_NEW}`}</p> : over && <p className="muted" style={{ margin: 0 }}>Start a new paper run in <Link to="/settings">Settings</Link>, under Runs and profiles.</p>}
    </>
  );
}

// ---------------------------------------------------------------- 2. what you can change, and the sheet (R2)

function LevelCard({ run, overview, fall, endPct, own, halted, offline, lost, nextOpen }: { run: Run; overview: Overview; fall: number | null;
  endPct: number | null; /** the limits a Custom rule sets itself */ own?: OwnLimits; halted: string | null; offline: boolean; /** the chip's words when this page has lost sight of the engine */ lost: string | null; nextOpen: unknown }) {
  const book = useBook(run);
  const potRaw = livePot(run, overview, book.book.data, book.series.data).pot;
  const pot = Number.isFinite(potRaw) && potRaw > 0 ? potRaw : null;
  const [open, setOpen] = useState(false);
  const [undo, setUndo] = useState(false);
  const { plan, current, via, cmd, pending, sent, step, scheduled, receipt, failed } = useLevelChange({ run, overview, offline, lost: lost !== null, onSent: () => { setOpen(false); setUndo(false); } });
  const lines = levelCardLines(current, pot, endPct, own);
  const end = endPct !== null && endPct < 100 ? endPct : null;
  const shownFall = fall ?? null;
  return (
    <>
      <div className="rule-level-head">
        <span><span className="rule-cap">Level</span> <b className="rule-level-name">{levelName(current)}</b></span>
        <button type="button" className="primary" disabled={!!halted || cmd.isPending || via.kind === "locked" || via.kind === "settings"} onClick={() => { cmd.reset(); setOpen(true); }}
          aria-haspopup="dialog">Change level</button>
      </div>
      {via.kind === "settings" && <p className="muted" style={{ fontSize: "var(--t-sm)" }}>This run has a safety net off. Change its level in <Link to={`/profiles/custom/${via.id}`}>its settings</Link>.</p>}
      {via.kind === "locked" && <p className="muted" style={{ fontSize: "var(--t-sm)" }}>{NAME} default keeps Balanced. To choose the level, start a Guided run.</p>}
      {halted && <p className="muted" style={{ fontSize: "var(--t-sm)" }}>Change level waits until the problem above is cleared.</p>}
      {step ? (
        <p role="status" className={step === "not_applied" ? "rule-receipt warn-text" : "rule-receipt"}>{receipt}
          {step === "applied" && plan.next && <> <UndoButton onAsk={() => setUndo(true)} /></>}</p>
      ) : scheduled ? (
        <p role="status" className="rule-receipt">{scheduled}. <UndoButton onAsk={() => setUndo(true)} /></p>
      ) : null}
      {undo && plan.next && (
        <p className="banner rule-undo" role="alertdialog" aria-label="Undo the level change">
          Keep {levelName(current)} after all? The change to {levelName(plan.next.level)} is not made.
          <span className="rule-undo-actions">
            <button type="button" onClick={() => setUndo(false)}>No, keep the change</button>
            <button type="button" className="primary" disabled={cmd.isPending} onClick={() => cmd.mutate(current)}>Yes, keep {levelName(current)}</button>
          </span>
        </p>
      )}
      {failed && !open && <p className="loss" role="alert">{failed}</p>}
      <p style={{ marginBottom: "var(--sp-1)" }}>{lines.invested}</p>
      <p className="muted" style={{ marginTop: 0 }}>{lines.caps}</p>
      <p style={{ marginBottom: "var(--sp-2)" }}>{lines.end}{shownFall !== null && end !== null ? ` Now: ${pct1(shownFall)} below.` : ""}</p>
      {shownFall !== null && end !== null && (
        <div className="rule-meter">
          <div className="bar" role="meter" aria-label="Below the peak" aria-valuenow={Number(shownFall.toFixed(1))} aria-valuemin={0} aria-valuemax={end}
            aria-valuetext={`${pct1(shownFall)} of ${pct1(end)}`}>
            <i style={{ transform: `scaleX(${Math.min(1, Math.max(0, shownFall / end))})` }} />
          </div>
          <span className="num muted">{pct1(shownFall)} of {pct1(end)}</span>
        </div>
      )}
      {offline && !step && <p className="muted" style={{ fontSize: "var(--t-sm)" }}>{lost ? lostLine(lost) : `${NAME} is not running now; a change is picked up when it is back.`}</p>}
      {pending && !sent && <p className="muted" style={{ fontSize: "var(--t-cap)" }}>Waiting for the engine: {commandText("set_level")}</p>}
      <LevelSheet open={open} onClose={() => setOpen(false)} current={plan.next?.level ?? current} scheduled={!!plan.next} pot={pot} fall={fall} own={own}
        from={levelFrom(serverNow(), nextOpen)} sending={cmd.isPending} error={failed}
        onConfirm={(lv) => { if (!cmd.isPending) cmd.mutate(lv); }} />
    </>
  );
}

function UndoButton({ onAsk }: { onAsk: () => void }) {
  return <button type="button" className="linkbtn rule-undo-btn" onClick={onAsk}>Undo</button>;
}

/** R2: three levels, the current one marked; the confirm button stays off until another level is chosen and names the
 *  change and its date. An arrow key only moves the choice: nothing is sent without the button. */
export function LevelSheet({ open, onClose, current, scheduled = false, pot, fall, own, from, sending, error, onConfirm }: { open: boolean; onClose: () => void;
  current: Level; /** `current` is not in force yet: it starts with the next session */ scheduled?: boolean; pot: number | null; fall: number | null; own?: OwnLimits; from: string; sending: boolean; error: string | null; onConfirm: (l: Level) => void }) {
  const [choice, setChoice] = useState<Level>(current);
  useEffect(() => { if (open) setChoice(current); }, [open, current]);
  const changed = choice !== current;
  const note = changed ? endLineNote(fall, choice, own) : null;
  // #1353: past the new level's end line the engine ends the rule in the next session and sells every stock
  const ends = changed && endsRule(fall, choice, own);
  const when = dateWord(from);
  return (
    <Sheet open={open} onClose={onClose} title={`How much room should ${NAME} have?`}>
      <p className="muted" style={{ marginTop: 0 }}>Applies from the next session, {when}.</p>
      <fieldset className="rule-levels">
        <legend className="sr-only">Level</legend>
        <div role="radiogroup" aria-label="Level">
          {LEVEL_ORDER.map((lv) => {
            const [a, b] = levelOptionLines(lv, pot, own);
            return (
              <label key={lv} className={`rule-level${choice === lv ? " on" : ""}`}>
                <input type="radio" name="level" value={lv} checked={choice === lv} onChange={() => setChoice(lv)}
                  data-autofocus={lv === current ? "" : undefined} />
                <span className="rule-level-text">
                  <span className="rule-level-title"><b>{levelName(lv)}</b>{lv === current && <span className="tag info">{scheduled ? "Scheduled" : "Current"}</span>}</span>
                  <span className="muted">{a}</span><span className="muted">{b}</span>
                </span>
              </label>
            );
          })}
        </div>
      </fieldset>
      <div className="rule-effect"><b>What happens to your stocks</b><p style={{ margin: "var(--sp-1) 0 0" }}>{own ? OWN_EFFECT : changed ? holdingsEffect(current, choice) : HOLDINGS_EFFECT}</p></div>
      {note && <p className={ends ? "loss" : "muted"} role={ends ? "alert" : undefined}>{note}</p>}
      {error && <p className="loss" role="alert">{error}</p>}
      <div className="rule-sheet-actions">
        <button type="button" onClick={onClose}>Keep {levelName(current)}</button>
        <button type="button" className={ends ? "destructive" : "primary"} disabled={!changed || sending} onClick={() => onConfirm(choice)}>
          {!changed ? "Choose another level" : ends ? `End the rule: change to ${levelName(choice)}` : `Change to ${levelName(choice)} from ${when}`}</button>
      </div>
    </Sheet>
  );
}

// ---------------------------------------------------------------- 4. what happens next

function NextBlock({ run, overview, next: due, live, asleep, journal, lost, now, calendar, events }: { run: Run; overview: Overview | undefined; events?: Parameters<typeof nextAction>[0]["events"];
  next: { decide: string; send: string } | null; live: boolean; asleep: boolean; journal: boolean; lost: boolean; now: number; calendar?: string[] }) {
  const holds = heldBook(useBook(run).book.data, overview?.ledger)?.positions.map((p) => p.symbol);
  if (!overview) return <span className="sk sk-line" role="status" aria-label="Loading" />;
  const beat = overview.heartbeat.find((h) => h.process === "engine");
  const sentence = nextAction({ run, detail: beat?.detail, engine: { live, asleep, journal, lost }, pending: overview.pending_commands, now, calendar, events, holds });
  const off = !live && !asleep && !lost, next = saleAsked(overview.pending_commands) ? null : due; // R23-APP-1: everything is to be sold first
  // a hold or a block in force is said beside the two rows; the plain "weekly orders" sentence would repeat them
  const extra = sentence && !(next && SAYS_DAY.test(sentence)) ? sentence.replace(/^Next: /, "") : null;
  if (!next) return <p className="muted" style={{ margin: 0 }}>{extra ? `${extra.charAt(0).toUpperCase() + extra.slice(1)}.` : `The next decision day is ${NOT_YET}.`}</p>;
  return (
    <>
      {off && <p style={{ marginTop: 0 }}>{backWord(next, now, (beat?.detail as { multi_day?: unknown } | null)?.multi_day)}</p>}
      <dl className="rule-next">
        <div><dt>{dateWord(next.decide)} after the close</dt><dd>{decideWord(next, now, (beat?.detail as { multi_day?: unknown } | null)?.multi_day)}</dd></div>
        <div><dt>{dateWord(next.send)} {sendClock(next.send)}</dt><dd>any orders go out</dd></div>
      </dl>
      {extra && <p className="muted" style={{ marginBottom: 0, fontSize: "var(--t-sm)" }}>{extra.charAt(0).toUpperCase() + extra.slice(1)}.</p>}
    </>
  );
}

// ---------------------------------------------------------------- 5. evidence

function Evidence({ run, overview, exp, own, filterOff, ended }: { run: Run; overview: Overview | undefined; exp: Experiment | null; /** a Custom rule's number: the tests below are not of it */ own: number | null; filterOff: boolean; /** the run, or the rule at its own end line: as the card above says */ ended: boolean }) {
  const paper = run.kind === "paper";
  const { series } = useBook(run);
  const pts = paper && series.data && overview ? mtmCurve(run.amount_usd, series.data, overview.daily) : [];
  const last = pts.at(-1);
  // kb_rule_card (0071): the programme's count of ideas tested, from the trial registry's copy (0068)
  const ideas = useQuery({ queryKey: ["rule-card"], queryFn: async () => ideasTestedFrom(await ruleCard()), staleTime: 10 * 60_000, retry: false, enabled: own === null });
  const [open, setOpen] = useState<"test" | "why" | null>(null);
  const test = tenYearRow(exp, filterOff, busyBeat(beatDetail(overview?.heartbeat) as Record<string, unknown> | null));
  const track = useTracking(run);
  const record = !paper ? "A replay on past data: no paper record." : series.isError ? `The record couldn't load. ${NAME} keeps trading.`
    : !last ? (series.isPending ? "Loading…" : "No closed session yet.") : paperRecord(pts, run.amount_usd);
  const onPaper = <ListRow icon={VIEW_ICON.cal} tone="blue" title={paper && !ended ? "On paper so far" : "On paper"} sub={record} to={last ? "/results" : undefined} end={paper && series.isError && <button type="button" onClick={() => { void series.refetch(); }}>Try again</button>} />;
  if (own !== null) return (
    <>
      <ListCard label="Its record">{onPaper}<ListRow icon={VIEW_ICON.doc} tone="violet" title={OWN_RULE.page} sub={OWN_RULE.pageSub} to={savedPath(own)} /></ListCard>
      <p className="muted" style={{ margin: 0, fontSize: "var(--t-sm)" }}>{OWN_RULE.note(ended)}</p>
    </>
  );
  return (
    <>
      <ListCard label="Evidence">
        <ListRow icon={VIEW_ICON[test.icon]} tone={test.tone} title={test.title} sub={test.sub} onPress={() => setOpen("test")} />
        <ListRow icon={VIEW_ICON.flask} tone="violet" title={OWN_RULE.why(ended)} sub="To check that live trading matches the test" onPress={() => setOpen("why")} />
        {track && <ListRow icon={VIEW_ICON.trend} tone="cyan" title="Against the test" sub={`${verdictText(track)} ${track.reason}${track.meanAbsBp === null ? "" : ` Average gap ${bpPct(track.meanAbsBp)} a day (allowed: ${bpPct(track.toleranceBp)}).`}`} />}
        {onPaper}
        <ListRow icon={VIEW_ICON.target} tone="amber" title="Ideas tested" sub={`${cap(ideasTestedLine(ideas.data ?? null))}. Every test raises the pass mark.`} />
        <ListRow icon={VIEW_ICON.doc} tone="blue" title="The written test plan" sub="Set before the first test" href={PREREG_URL} />
        <ListRow icon={VIEW_ICON.info} tone="grey" title={`How ${NAME} decides`} sub="Step by step" to="/how" />
      </ListCard>
      <Sheet open={open === "test"} onClose={() => setOpen(null)} title="Ten-year test"><p style={{ margin: 0 }}>{tenYearVerdict(exp)}</p></Sheet>
      <Sheet open={open === "why"} onClose={() => setOpen(null)} title={OWN_RULE.why(ended)}><p style={{ margin: 0 }}>{whyItRuns(exp)}</p></Sheet>
    </>
  );
}
