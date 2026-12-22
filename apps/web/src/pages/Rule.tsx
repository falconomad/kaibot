// The Rule page (R1, #1339) and the Change level sheet (R2, #1340): docs/design/rule_page.md, epic #1337 stage 1.
// "What does kaibo follow, how good is it, what happens next, and what can I change?" on one page, read-only except
// for the level. The level is sent with the existing `set_level` command only, after a confirmation, with one
// idempotency key per intent (lib/intentkey.ts, W4-09). Nothing here can loosen a hard limit: the three levels are
// the profiles' own, which only tighten HARD_CEILINGS. Paper only: there is no live-trading control anywhere.
// Go / no-go's content lives here now (UI-15): the ten-year verdict in Evidence, the other rules and the closed-trade
// report under "Other rules tested". The retired day rules' pages (Strategy, Fine-tune, their My lists) were removed
// (#1602, owner 17 Dec 2026).
import { runRefusal, sendForRun } from "../lib/runcommand";
import { skipToken, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { engineChip, livePot, useRunCtx } from "../components/Shell";
import { engineDetail, experimentsOf, Whole } from "../components/Experiment";
import { Sheet } from "../components/Sheet";
import { useTracking } from "../components/AgainstTest";
import { FactStrip, ListCard, ListRow, SectionHead } from "../components/Cards";
import { CURRENT_FACTS, VIEW_ICON, currentRuleRows, tenYearRow } from "../lib/rulesview";
import { tenYearVerdict, whyItRuns } from "../lib/ruleEvidence";
import { bpPct, verdictText } from "../lib/tracking";
import { Accordion } from "../components/Accordion";
import { useBook } from "../components/useBook";
import { api, type Level, type Overview, type Run } from "../lib/api";
import { levelPlan } from "../lib/derive";
import { experimentView, findExperiment, multiDayFrom, type Experiment } from "../lib/experiment";
import { bookLine } from "../lib/multiday";
import { mtmCurve } from "../lib/book";
import { dateWord, clock, pct } from "../lib/fmt";
import { intentKeys } from "../lib/intentkey";
import { nextAction, sessionsFrom, etAt } from "../lib/nextaction";
import { serverNow } from "../lib/serverclock";
import { commandText } from "../lib/explain";
import { ideasTestedFrom, ideasTestedLine, ruleCard } from "../lib/rulecard";
import {
  HOLDINGS_EFFECT, LEVEL_ORDER, endsRule, holdingsEffect, LOCKED_ROWS, LOCKED_WHY, NOT_YET, endLineNote, levelCardLines, levelFrom, levelName, levelOptionLines,
  NOT_APPLIED_AFTER_MS, nextWeekly, pct1, receiptText, scheduledText, sendClock, type ReceiptStep,
} from "../lib/rule";
import { Gate as OtherRulesReport } from "./Gate";
import { NAME, REPO_DIR } from "../brand/brand";
import "./rule.css";
import { PK, profilesRpc } from "../profiles/rpc";
import { profileErrorWords } from "../profiles/errors";
import { levelChangeVia } from "../profiles/levelchange";
import { runEnd } from "../lib/endline";
import { said } from "../lib/writes";

const RULE = "trend_momentum";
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
  const calendar = useQuery<{ sessions?: string[] } | null>({ queryKey: ["market-notices"], queryFn: skipToken });
  const sessions = sessionsFrom(etAt(now).day, calendar.data?.sessions, obj(detail)?.next_open);
  const weekly = nextWeekly(now, sessions);
  const paper = run.kind === "paper";
  const runEnded = paper && !ACTIVE.includes(run.status);
  const bookEnded = paper && (line?.ended === true || md?.bookEnded === true);
  const ended = runEnded || bookEnded;
  const chip = overview ? engineChip(overview, run, undefined, now, link) : null;
  const halted = paper && !ended && (red?.length ?? 0) > 0 ? red![0] : null;

  return (
    <>
      {/* page map v6 (#1600): the current rule's page, under the Rules tab */}
      <p className="rule-back"><Link to="/rule/rules">‹ Rules</Link></p>
      <div className="rule-cols">
        <div className="rule-col">
          <RuleCard exp={exp} sendDay={weekly?.send ?? null} ended={bookEnded ? line : null} runEnded={runEnded ? run : null} level={levelPlan(run, overview?.segments).current ?? run.level ?? null} halted={halted} />
          <section aria-labelledby="ev-h" id="evidence" className="rv-group">
            <SectionHead id="ev-h">Evidence</SectionHead>
            <Evidence run={run} overview={overview} exp={exp} />
          </section>
          <section aria-labelledby="other-h" className="rule-rows">
            <h2 id="other-h" className="sr-only">More about this rule and the others</h2>
            <Accordion title="Other rules tested" hint="good enough for real money?" id="other-rules">
              <OtherRulesReport embedded />
            </Accordion>
          </section>
        </div>
        <div className="rule-col">
          {paper && !ended && (
            <section className="card" aria-labelledby="lv-h">
              <h2 id="lv-h">What you can change</h2>
              {overview ? <LevelCard run={run} overview={overview} fall={line?.drawdownPct ?? null} endPct={runEnd(overview, run)?.pct ?? null}
                halted={halted} offline={chip ? !chip.live : false} nextOpen={obj(detail)?.next_open} />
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
              <NextBlock run={run} overview={overview} weekly={weekly} live={chip?.live ?? false} asleep={chip?.asleep ?? false}
                journal={chip?.journal === true} now={now} calendar={calendar.data?.sessions} />
            </section>
          )}
          <section className="card" aria-labelledby="lk-h">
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
          </section>
        </div>
      </div>
    </>
  );
}

// ---------------------------------------------------------------- 1. the rule card

function RuleCard({ exp, sendDay, ended, runEnded, level, halted }: { exp: Experiment | null; sendDay: string | null;
  ended: ReturnType<typeof bookLine>; runEnded: Run | null; level: Level | null; halted: string | null }) {
  // the weekly orders' time on the viewer's clock and New York's; a day is needed for summer and winter time
  const orderClock = sendDay ? sendClock(sendDay) : "15:50 ET";
  const tag = ended ? `Ended: the pot fell ${pct1(ended.drawdownPct)} below its peak`
    : runEnded ? `This run has ended${runEnded.end_reason ? `: ${runEnded.end_reason}` : ""}`
    : exp ? experimentView(exp).text : "Experiment · paper only";
  return (
    <>
      <section className="lc" aria-label="Trend momentum">
        <div className="lc-top"><span className="lc-chip big tn-violet" aria-hidden="true"><svg className="lc-ic" width="27" height="27" viewBox="0 0 24 24"><path d={VIEW_ICON.trend} /></svg></span>
          <div className="lc-words"><span className="lc-sub">{ended || runEnded ? "Ended" : "Running on paper"}</span><h1 className="rv-name">Trend momentum</h1><span className="lc-sub rv-exp"><Whole text={tag} /></span></div></div>
        <FactStrip facts={[{ label: "Holds", value: CURRENT_FACTS.holds }, { label: "Decides", value: CURRENT_FACTS.decides }, { label: "Level", value: level ? levelName(level) : "Not known" }]} />
      </section>
      {halted && <ListCard label="Level"><ListRow icon={VIEW_ICON.lock} tone="red" to="/safety" title={<span role="alert">No level change until this is cleared</span>} sub={`${halted}. Open Safety`} /></ListCard>}
      <SectionHead>What it does</SectionHead>
      <ListCard label="What it does">{currentRuleRows(orderClock).map((r) => <ListRow key={r.title} icon={VIEW_ICON[r.icon]} tone={r.tone} title={r.title} sub={<span className="rv-fact">{r.sub}</span>} />)}</ListCard>
      {ended && <p className="muted" style={{ margin: 0 }}>Start a new paper run in <Link to="/settings">Settings</Link>, under Runs and profiles.</p>}
    </>
  );
}

// ---------------------------------------------------------------- 2. what you can change, and the sheet (R2)

type Sent = { level: Level; at: number; doneAt: number | null };

function LevelCard({ run, overview, fall, endPct, halted, offline, nextOpen }: { run: Run; overview: Overview; fall: number | null;
  endPct: number | null; halted: string | null; offline: boolean; nextOpen: unknown }) {
  const qc = useQueryClient();
  const plan = levelPlan(run, overview.segments);
  const current: Level = plan.current ?? run.level ?? "balanced";
  const book = useBook(run);
  const potRaw = livePot(run, overview, book.book.data, book.series.data).pot;
  const pot = Number.isFinite(potRaw) && potRaw > 0 ? potRaw : null;
  const [open, setOpen] = useState(false);
  const [undo, setUndo] = useState(false);
  const [sent, setSent] = useState<Sent | null>(null);
  const keys = useRef(intentKeys()).current;
  // F2 (#1912): a run started from a profile changes its level by saving the profile (kb_profile_save, which queues the
  // set_level for the run); a run from before profiles keeps the set_level command. kaibo default keeps Balanced.
  const rp = useQuery({ queryKey: PK.run(run.id), queryFn: () => profilesRpc.runProfile(run.id), retry: false, staleTime: 60_000 });
  const via = levelChangeVia(rp.data);
  const cmd = useMutation({
    mutationFn: async (level: Level) => {
      // the run's profile may still be loading: ask before choosing the way, never send set_level past a profile
      const way = levelChangeVia(rp.data !== undefined ? rp.data : await qc.fetchQuery({ queryKey: PK.run(run.id), queryFn: () => profilesRpc.runProfile(run.id), retry: false, networkMode: "always" }));
      if (way.kind === "locked" || way.kind === "settings") throw new Error("this run's level is set by its profile");
      if (way.kind === "profile") {
        const p = way.profile;
        const r = await profilesRpc.save({ id: p.id, kind: p.kind, name: p.name, settings: { ...p.current.settings, level },
          idem: keys.key("set_level", { level, profile: p.id }), baseVersion: p.current_version })
          .catch((e: unknown) => { throw new Error(profileErrorWords(e)); });
        if (!r) throw new Error("the profiles are not in the database yet");
        return r;
      }
      return sendForRun(api.command, { kind: "set_level", payload: { level }, run: run.id, key: (renew) => { if (renew) keys.done("set_level", { level }); return keys.key("set_level", { level }); } })
        .catch((e: unknown) => { const w = runRefusal(e); throw w ? new Error(w) : e; });
    },
    onSuccess: (_r, level) => {
      keys.done("set_level", { level }); if (rp.data?.profile) keys.done("set_level", { level, profile: rp.data.profile.id });
      void qc.invalidateQueries({ queryKey: PK.run(run.id) });
      setSent({ level, at: Date.now(), doneAt: null });
      setOpen(false); setUndo(false);
      void qc.invalidateQueries({ queryKey: ["overview"] });
    },
  });
  const pending = overview.pending_commands.some((p) => p.kind === "set_level");
  // the receipt: sent -> applied once the engine has taken the command off the queue
  // applied: the engine took it off the queue and the run's segments show it (not merely "no answer yet" before the
  // overview is read again)
  const shows = sent !== null && (plan.next?.level ?? plan.current ?? run.level) === sent.level;
  useEffect(() => {
    if (sent && sent.doneAt === null && !pending && !cmd.isPending && shows) {
      const t = setTimeout(() => setSent((s) => (s && s.doneAt === null ? { ...s, doneAt: Date.now() } : s)), 0);
      return () => clearTimeout(t);
    }
  }, [sent, pending, cmd.isPending, shows]);
  // W6-12 (#1598): the engine took the command off its queue and, a minute on, the run's levels still do not show it
  const refused = !!sent && sent.doneAt === null && !pending && !cmd.isPending && !shows && Date.now() - sent.at > NOT_APPLIED_AFTER_MS;
  const step: ReceiptStep | null = !sent ? null : sent.doneAt !== null ? "applied" : refused ? "not_applied" : offline ? "offline" : "sent";
  const lines = levelCardLines(current, pot, endPct);
  const scheduled = plan.next ? scheduledText(current, plan.next) : null;
  const end = endPct ?? null;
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
        <p role="status" className={step === "not_applied" ? "rule-receipt warn-text" : "rule-receipt"}>{receiptText(step, clock(new Date(step === "applied" ? sent!.doneAt! : sent!.at)), scheduled)}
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
      {cmd.isError && !open && <p className="loss" role="alert">{said(cmd.error, `Not sent: ${errWords(cmd.error)}. Try again.`)}</p>}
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
      {offline && !step && <p className="muted" style={{ fontSize: "var(--t-sm)" }}>{NAME} is not running now; a change is picked up when it is back.</p>}
      {pending && !sent && <p className="muted" style={{ fontSize: "var(--t-cap)" }}>Waiting for the engine: {commandText("set_level")}</p>}
      <LevelSheet open={open} onClose={() => setOpen(false)} current={plan.next?.level ?? current} pot={pot} fall={fall}
        from={levelFrom(serverNow(), nextOpen)} sending={cmd.isPending} error={cmd.isError ? said(cmd.error, `Not sent: ${errWords(cmd.error)}. Try again.`) : null}
        onConfirm={(lv) => { if (!cmd.isPending) cmd.mutate(lv); }} />
    </>
  );
}

const errWords = (e: unknown) => (e instanceof Error ? e.message : String(e));

function UndoButton({ onAsk }: { onAsk: () => void }) {
  return <button type="button" className="linkbtn rule-undo-btn" onClick={onAsk}>Undo</button>;
}

/** R2: three levels, the current one marked; the confirm button stays off until another level is chosen and names the
 *  change and its date. An arrow key only moves the choice: nothing is sent without the button. */
export function LevelSheet({ open, onClose, current, pot, fall, from, sending, error, onConfirm }: { open: boolean; onClose: () => void;
  current: Level; pot: number | null; fall: number | null; from: string; sending: boolean; error: string | null; onConfirm: (l: Level) => void }) {
  const [choice, setChoice] = useState<Level>(current);
  useEffect(() => { if (open) setChoice(current); }, [open, current]);
  const changed = choice !== current;
  const note = changed ? endLineNote(fall, choice) : null;
  // #1353: past the new level's end line the engine ends the rule in the next session and sells every stock
  const ends = changed && endsRule(fall, choice);
  const when = dateWord(from);
  return (
    <Sheet open={open} onClose={onClose} title={`How much room should ${NAME} have?`}>
      <p className="muted" style={{ marginTop: 0 }}>Applies from the next session, {when}.</p>
      <fieldset className="rule-levels">
        <legend className="sr-only">Level</legend>
        <div role="radiogroup" aria-label="Level">
          {LEVEL_ORDER.map((lv) => {
            const [a, b] = levelOptionLines(lv, pot);
            return (
              <label key={lv} className={`rule-level${choice === lv ? " on" : ""}`}>
                <input type="radio" name="level" value={lv} checked={choice === lv} onChange={() => setChoice(lv)}
                  data-autofocus={lv === current ? "" : undefined} />
                <span className="rule-level-text">
                  <span className="rule-level-title"><b>{levelName(lv)}</b>{lv === current && <span className="tag info">Current</span>}</span>
                  <span className="muted">{a}</span><span className="muted">{b}</span>
                </span>
              </label>
            );
          })}
        </div>
      </fieldset>
      <div className="rule-effect"><b>What happens to your stocks</b><p style={{ margin: "var(--sp-1) 0 0" }}>{changed ? holdingsEffect(current, choice) : HOLDINGS_EFFECT}</p></div>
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

function NextBlock({ run, overview, weekly, live, asleep, journal, now, calendar }: { run: Run; overview: Overview | undefined;
  weekly: { decide: string; send: string } | null; live: boolean; asleep: boolean; journal: boolean; now: number; calendar?: string[] }) {
  if (!overview) return <span className="sk sk-line" role="status" aria-label="Loading" />;
  if (!weekly) return <p className="muted" style={{ margin: 0 }}>The next decision day is {NOT_YET}.</p>;
  const beat = overview.heartbeat.find((h) => h.process === "engine");
  const sentence = nextAction({ run, detail: beat?.detail, engine: { live, asleep, journal }, now, calendar });
  const off = !live && !asleep;
  // a hold or a block in force is said beside the two rows; the plain "weekly orders" sentence would repeat them
  const extra = sentence && !/^Next: weekly orders/.test(sentence) ? sentence.replace(/^Next: /, "") : null;
  return (
    <>
      {off && <p style={{ marginTop: 0 }}>When {NAME} is back: next decision {dateWord(weekly.decide)}.</p>}
      <dl className="rule-next">
        <div><dt>{dateWord(weekly.decide)} after the close</dt><dd>{NAME} decides</dd></div>
        <div><dt>{dateWord(weekly.send)} {sendClock(weekly.send)}</dt><dd>orders go out</dd></div>
      </dl>
      {extra && <p className="muted" style={{ marginBottom: 0, fontSize: "var(--t-sm)" }}>{extra.charAt(0).toUpperCase() + extra.slice(1)}.</p>}
    </>
  );
}

// ---------------------------------------------------------------- 5. evidence

function Evidence({ run, overview, exp }: { run: Run; overview: Overview | undefined; exp: Experiment | null }) {
  const paper = run.kind === "paper";
  const { series } = useBook(run);
  const pts = paper && series.data && overview ? mtmCurve(run.amount_usd, series.data, overview.daily) : [];
  const last = pts.at(-1);
  // kb_rule_card (0071): the programme's count of ideas tested, from the trial registry's copy (0068)
  const ideas = useQuery({ queryKey: ["rule-card"], queryFn: async () => ideasTestedFrom(await ruleCard()), staleTime: 10 * 60_000, retry: false });
  const [open, setOpen] = useState<"test" | "why" | null>(null);
  const test = tenYearRow(exp), change = (v: number) => pct(((v - run.amount_usd) / run.amount_usd) * 100, 1);
  const track = useTracking(run);
  const record = !paper ? "A replay on past data: no paper record." : series.isError ? `The record couldn't load. ${NAME} keeps trading.`
    : !last ? (series.isPending ? "Loading…" : "No closed session yet.") : `${pts.length} session${pts.length === 1 ? "" : "s"} · pot ${change(last.pot)} · same amount in SPY ${change(last.spy)}`;
  return (
    <>
      <ListCard label="Evidence">
        <ListRow icon={VIEW_ICON[test.icon]} tone={test.tone} title={test.title} sub={test.sub} onPress={() => setOpen("test")} />
        <ListRow icon={VIEW_ICON.flask} tone="violet" title="Why it runs anyway" sub="To check that live trading matches the test" onPress={() => setOpen("why")} />
        {track && <ListRow icon={VIEW_ICON.trend} tone="cyan" title="Against the test" sub={`${verdictText(track)} ${track.reason}${track.meanAbsBp === null ? "" : ` Average gap ${bpPct(track.meanAbsBp)} a day (allowed: ${bpPct(track.toleranceBp)}).`}`} />}
        <ListRow icon={VIEW_ICON.cal} tone="blue" title="On paper so far" sub={record} to={last ? "/results" : undefined} end={paper && series.isError && <button type="button" onClick={() => { void series.refetch(); }}>Try again</button>} />
        <ListRow icon={VIEW_ICON.target} tone="amber" title="Ideas tested" sub={`${cap(ideasTestedLine(ideas.data ?? null))}. Every test raises the pass mark.`} />
        <ListRow icon={VIEW_ICON.doc} tone="blue" title="The written test plan" sub="Set before the first test" href={PREREG_URL} />
        <ListRow icon={VIEW_ICON.info} tone="grey" title={`How ${NAME} decides`} sub="Step by step" to="/how" />
      </ListCard>
      <Sheet open={open === "test"} onClose={() => setOpen(null)} title="Ten-year test"><p style={{ margin: 0 }}>{tenYearVerdict(exp)}</p></Sheet>
      <Sheet open={open === "why"} onClose={() => setOpen(null)} title="Why it runs anyway"><p style={{ margin: 0 }}>{whyItRuns(exp)}</p></Sheet>
    </>
  );
}
