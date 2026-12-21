import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Logo } from "../components/Logo";
import { useGlow } from "../lib/glow";
import { BRAND, NAME } from "../brand/brand";
import { api, type Level } from "../lib/api";
import { BOOK_LEVELS, LEVELS } from "../lib/model";
import { dateWord, money, timeBoth } from "../lib/fmt";
import { holding, pendingNewRun, runInProgress, startLabel, stocksWord } from "../lib/startover";
import { intentKeys } from "../lib/intentkey";
import { ErrorState } from "../components/States";
import { Sheet } from "../components/Sheet";
import { experimentsOf } from "../components/Experiment";
import { experimentView, verdictWords } from "../lib/experiment";
import { ruleName } from "../lib/explain";

const STEPS = ["Amount", "Level", "Contract", "Start"];

export function Onboarding() {
  useGlow("start");
  const [step, setStep] = useState(1);
  const [amount, setAmount] = useState(5000);
  const [level, setLevel] = useState<Level>("balanced");
  const [agreed, setAgreed] = useState(false);
  const [levelInfo, setLevelInfo] = useState(false);
  // #1319 (UI-01): with a run in progress the wizard opens on step 0, which says what starting over sells. Kept apart
  // from `step` so the four steps stay as they were when there is no run.
  const [overSeen, setOverSeen] = useState(false);
  // #1335 g: starting over, the amount starts from the current pot (rounded to $500), not $5,000
  const [amountFromPot, setAmountFromPot] = useState(false);
  const nav = useNavigate();
  const qc = useQueryClient();
  // W6-2 (#1576): one key per intent (this amount and level), kept until the server answers: a retry after a lost
  // answer sends the same key and kb_new_run queues one command
  const keys = useRef(intentKeys()).current;
  const start = useMutation({
    mutationFn: (v: { amount: number; level: Level }) => api.newRun(v.amount, v.level, keys.key("new_run", v)),
    onSuccess: (_r, v) => { keys.done("new_run", v); qc.invalidateQueries(); nav("/"); },
  });
  // What the engine runs now: with the multi-day path on (heartbeat `experiments`, #205) the contract says that the
  // paper experiment holds stocks overnight. No heartbeat, or an older engine: the day-only contract, as before.
  const health = useQuery({ queryKey: ["health"], queryFn: api.health, retry: false, staleTime: 60_000 });
  const exps = experimentsOf(health.data?.heartbeat).filter((e) => e.experiment);
  // W6-2: a new run already waits for the engine: say so and do not queue a second one
  const waiting = pendingNewRun(health.data?.pending_commands);
  const runs = useQuery({ queryKey: ["runs"], queryFn: api.runs, retry: false });
  const current = runInProgress(runs.data);
  const book = useQuery({ queryKey: ["book", current?.id], queryFn: () => api.book(current!.id), enabled: !!current, retry: false });
  const held = book.data ? holding(book.data) : null;
  useEffect(() => {
    if (amountFromPot || !held?.pot) return;
    setAmountFromPot(true);
    setAmount(Math.min(100000, Math.max(1000, Math.round(held.pot / 500) * 500)));
  }, [held?.pot, amountFromPot]);
  const lv = LEVELS[level];
  const clamp = (v: number) => Math.min(100000, Math.max(1000, Math.round(v / 500) * 500));
  const canNext = step !== 3 || agreed;

  return (
    <div className="shell">
      <header className="top">
        <div className="brand-lockup"><Link to="/" className="brand" aria-label={`${BRAND} home`}><Logo animate idle /></Link><span className="pill">PAPER</span></div>
      </header>
      <main style={{ maxWidth: 880, margin: "0 auto", width: "100%" }}>
        {runs.isPending ? <p className="skeleton" role="status">Checking whether a run is in progress…</p>
          : runs.isError ? <ErrorState what="Your runs" error={runs.error} retry={() => { void runs.refetch(); }} />
          : current && !overSeen ? (
          <section className="card startover" aria-labelledby="over-h">
            <h1 id="over-h" style={{ margin: "0 0 var(--sp-2)", fontSize: "var(--t-lg)" }}>You have a run in progress</h1>
            {book.isPending ? <p className="skeleton" role="status">Loading what this run holds…</p>
              : book.isError || !held ? <ErrorState what="What this run holds" error={book.error} retry={() => { void book.refetch(); }} />
              : <p className="num" style={{ fontSize: "var(--t-lg)" }}>{current.label ?? `Run ${current.id}`}: {held.stocks
                  ? `${stocksWord(held.stocks)} worth ${money(held.invested)}`
                  : "no stocks"}{held.pot !== null ? `, pot ${money(held.pot)}` : ""}{current.started_on ? `, started ${dateWord(current.started_on)}` : ""}.</p>}
            <p><b>Starting over {held && held.stocks ? `sells all ${stocksWord(held.stocks)}` : "sells everything it holds"} as soon as the market is open, and ends this run for good.</b>{" "}
              Its record stays readable, but the run cannot be resumed and the new run starts from cash.</p>
            <div className="startover-actions">
              <button className="primary" onClick={() => nav("/")}>Keep my run</button>
              <button className="danger" disabled={!held} onClick={() => setOverSeen(true)}>Sell all and start over</button>
            </div>
          </section>
        ) : <>
        <div className="steps" aria-label="Progress">
          {STEPS.map((s, i) => <span key={s} className={i + 1 === step ? "on" : ""} aria-current={i + 1 === step ? "step" : undefined}>{i + 1} {s}</span>)}
        </div>

        {step === 1 && (
          <section className="card">
            <h1 style={{ margin: "0 0 var(--sp-1)", fontSize: "var(--t-lg)" }}>How much paper money should {NAME} trade?</h1>
            <p className="muted" style={{ marginTop: 0 }}>Simulated money only. {NAME} keeps its own ledger at exactly this amount and never uses more.</p>
            <div style={{ display: "flex", alignItems: "center", gap: "var(--sp-3)", maxWidth: "100%" }}>
              <button aria-label="Less" onClick={() => setAmount(clamp(amount - 500))}>−</button>
              <input type="text" inputMode="numeric" aria-label="Amount in US dollars" className="hero" style={{ width: 260, minWidth: 0, flex: "0 1 260px", height: 56, fontSize: "clamp(24px, 8vw, 32px)", textAlign: "center" }}
                value={money(amount).replace(".00", "")} onChange={(e) => { const v = Number(e.target.value.replace(/[^0-9]/g, "")); if (v) setAmount(Math.min(100000, v)); }}
                onBlur={() => setAmount(clamp(amount))} />
              <button aria-label="More" onClick={() => setAmount(clamp(amount + 500))}>+</button>
            </div>
            <p className="muted" style={{ fontSize: "var(--t-cap)" }}>$1,000 to $100,000 · trades in USD</p>
          </section>
        )}

        {step === 2 && (
          <section className="card">
            <h1 style={{ margin: "0 0 var(--sp-1)", fontSize: "var(--t-lg)" }}>Choose a level</h1>
            <button type="button" className="linkbtn" aria-haspopup="dialog" onClick={() => setLevelInfo(true)} style={{ minHeight: 44, fontSize: "var(--t-sm)" }}>What does a level mean?</button>
            <Sheet open={levelInfo} onClose={() => setLevelInfo(false)} title="What a level means">
              <p>A level sets how much room {NAME} has: how much of the pot it may put in stocks, the most in any one stock, and how far the pot
                may fall below its peak before the rule ends.</p>
              <p className="muted">{NAME} applies the level by itself. You can change it later; a change starts at the next session.</p>
            </Sheet>
            <p className="muted" style={{ marginTop: 0 }}>Higher levels put more of the pot in stocks and allow a deeper fall before the rule ends.
              The rule holds stocks overnight and for weeks. No level uses leverage or shorts.</p>
            <div className="levels">
              {(Object.keys(LEVELS) as Level[]).map((k) => {
                // UI-16 (#1188): the limits of the rule that trades (BOOK_LEVELS), not the retired day rules'
                const l = LEVELS[k], bl = BOOK_LEVELS[k];
                return (
                  <button key={k} aria-pressed={level === k} onClick={() => setLevel(k)}>
                    <b>{l.name}</b>
                    <span className="num muted">Up to {bl.capPct}% of the pot in stocks · no stock above {bl.namePct}%</span>
                    <span>Ends the rule at <b className="num">{bl.endPct}%</b> below the peak <span className="muted">(about −${Math.round((amount * bl.endPct) / 100).toLocaleString("en-US")})</span></span>
                  </button>
                );
              })}
            </div>
            <p className="muted" style={{ fontSize: "var(--t-cap)" }}>Only limits are shown, because they are rules, not forecasts.</p>
          </section>
        )}

        {step === 3 && (
          <section className="card">
            <h1 style={{ margin: "0 0 var(--sp-2)", fontSize: "var(--t-lg)" }}>The contract</h1>
            {exps.length ? (
              <p><b>What {NAME} does:</b> trades liquid US stocks with paper money, on its own.
                {exps.map((e) => {
                  const v = experimentView(e), same = e.level === level;
                  const limits = same && (v.cap || v.stop) ? ` (at ${lv.name}: ${[v.cap, v.stop].filter(Boolean).join(", ")})` : "";
                  return <span key={e.strategy}> The {ruleName(e.strategy)} paper experiment ({verdictWords(e)}) holds stocks for weeks,
                    overnight included, within the level's cap and stop line{limits}. It never trades real money.</span>;
                })} No shorts or leverage, ever.</p>
            ) : (
              <p><b>What {NAME} does:</b> trades liquid US stocks with paper money, on its own. No shorts or leverage.</p>
            )}
            <p><b>What to expect:</b> success means beating SPY and cash after costs, by a small margin. Expect 4–5 losing days in 10, and some red weeks.
              The replays so far show no reliable edge.</p>
            <p><b>What it won't do:</b> promise profit, or go live on its own. That takes a rule passing the pass mark set in advance in its written test plan, on its live paper record, then a conversation.</p>
            <p><b>What you keep:</b> pause buying, and sell everything and end the run. Level changes apply from the next session.</p>
            <label style={{ display: "flex", gap: "var(--sp-2)", alignItems: "center" }}>
              <input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} />
              I understand this is an experiment and losing days are part of it.
            </label>
          </section>
        )}

        {step === 4 && (
          <section className="card">
            <h1 style={{ margin: "0 0 var(--sp-2)", fontSize: "var(--t-lg)" }}>Ready</h1>
            <p className="num" style={{ fontSize: "var(--t-lg)" }}>{money(amount)} · {lv.name} · up to {BOOK_LEVELS[level].capPct}% in stocks · ends at {BOOK_LEVELS[level].endPct}% below the peak</p>
            {current && held && (
              <div className="startover-warn" role="note">
                <p style={{ margin: 0 }}><b>{held.stocks
                  ? `This sells all ${stocksWord(held.stocks)} of your current run (about ${money(held.invested)}) as soon as the market is open, and ends that run for good.`
                  : `This ends your current run for good. It holds no stocks.`}</b> Its record stays readable; it cannot be resumed.</p>
              </div>
            )}
            {/* #1335 h: no machine or check interval in the owner's words; the times match Home's start banner */}
            <p className="muted">{NAME} starts it at the next open. If the market is open now, it starts within a few minutes.</p>
            {waiting && <p className="banner warn" role="status" style={{ marginBottom: 0 }}><b>A new run is already waiting for {NAME}</b> (sent {timeBoth(waiting.ts)}).
              It starts when {NAME} picks it up; a second one is not sent.</p>}
            {start.isError && <p className="loss" role="alert">The new run was not confirmed: {start.error instanceof Error ? start.error.message : String(start.error)}.
              Press again to retry; the same request is queued only once.</p>}
          </section>
        )}

        <div style={{ display: "flex", gap: "var(--sp-3)" }}>
          {step > 1 ? <button onClick={() => setStep(step - 1)}>Back</button> : <button onClick={() => nav("/")}>Cancel</button>}
          <span className="spacer" />
          {step < 4
            ? <button className="primary" disabled={!canNext} onClick={() => setStep(step + 1)}>Next</button>
            : <button className={current ? "destructive" : "primary"} disabled={start.isPending || (!!current && !held) || !!waiting}
                onClick={() => start.mutate({ amount, level })}>{start.isPending ? "Queuing…" : startLabel(held, !!current)}</button>}
        </div>
        </>}
      </main>
    </div>
  );
}
