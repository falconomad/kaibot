// The Custom wizard (#1913; INTERACTIONS.md "Custom wizard", prototype wiz.py, owner-approved 22 Dec 2026 with the two
// corrections: the minimal page glow, and the rule cards in neutral with a border and a tick only). Six steps on one
// state (useCustom): Stocks, The rule, When to sell, Limits, Safety nets, Review. Next is always allowed: every value
// starts at kaibo default's. The shields stay pinned on top. Each step's picture (Pictures.tsx, Bubbles.tsx) has a
// sentence that says the same; the controls are the dashboard's rows (controls.tsx), greyed where the engine does not
// read the setting yet. Step changes slide 28 px and fade (transform, opacity); reduced motion swaps them.
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ErrorState } from "../../components/States";
import { Skeleton } from "../../components/Skeleton";
import type { Capabilities, ProfileDetail, ProfileField, SaveResult } from "./contract";
import { AlwaysOnList, SOON, SettingRow, type RowCtx } from "./controls";
import { Icon, ICON } from "./icons";
import { GROUPS, STEPS, fieldMap, label, risk, summaryParts } from "./model";
import { NetPin } from "./NetPin";
import { PastTestSwitch, TEST_KEY, hasTest, testOn } from "./PastTest";
import { FallPic, NameDots, NetsPic, PotBar, RankBand, TrendPic } from "./Pictures";
import { SectorBubbles } from "./Bubbles";
import { StepPath } from "./StepPath";
import { TypedConfirm } from "./TypedConfirm";
import { Missing, SaveLine, testedWords, Universe, profileKey, universeLive, useCaps } from "./parts";
import { useCustom } from "./useCustom";
import { count, fromSettings, pickedSectors, tapSector, toSettings, universeSay, waysOpen } from "./universe";
import type { UniTab } from "./UniversePicker";
import { NAME } from "../../brand/brand";

export function CustomWizard() {
  const caps = useCaps();
  if (caps.isPending) return <Skeleton />;
  if (caps.isError && !caps.data) return <ErrorState what="The profile settings" error={caps.error} retry={() => void caps.refetch()} />;
  if (!caps.data) return <Missing />;
  return <Wizard caps={caps.data} />;
}

const TITLE = ["Which stocks?", "The rule", "When to sell", "Limits", "Safety nets", "Review"];

function Wizard({ caps }: { caps: Capabilities }) {
  const nav = useNavigate();
  const qc = useQueryClient();
  const [step, setStep] = useState(0);
  const [dir, setDir] = useState<"fwd" | "back" | null>(null);
  const [name, setName] = useState("Custom");
  const [uni, setUni] = useState<UniTab | null>(null);
  const [last, setLast] = useState<string | null>(null);   // the limit touched last (outlined under the pot bar)
  const head = useRef<HTMLHeadingElement>(null);
  const nameId = useId();
  const onSaved = (r: SaveResult, mine: boolean) => {
    qc.setQueryData(profileKey(r.id), { ...r, versions: [] } satisfies ProfileDetail);
    nav(`/profiles/custom/${r.id}`, { replace: true, state: mine ? { saved: r.version } : null });
  };
  const c = useCustom(caps, {}, { id: null, name, baseVersion: null, onSaved });
  const first = useRef(true);
  useEffect(() => { if (first.current) { first.current = false; return; } head.current?.focus(); }, [step]);
  const end = STEPS.length - 1;
  const go = (n: number) => { const to = Math.max(0, Math.min(end, n)); setDir(to >= step ? "fwd" : "back"); setStep(to); };
  const busy = c.state.kind === "saving";
  const live = universeLive(caps), ways = waysOpen(caps);
  const ctx: RowCtx = { caps, eff: c.eff, base: null, busy, errors: c.errors,
    set: (k, v) => { setLast(k); c.set(k, v); }, invalid: c.invalid, openUniverse: live ? () => setUni("S&P 500") : undefined };
  const map = fieldMap(caps);
  const rows = (keys: string[]) => keys.map((k) => map.get(k)).filter((f): f is ProfileField => !!f).map((f) => <SettingRow key={f.key} f={f} ctx={ctx} />);
  const u = fromSettings(c.eff);
  const n = count(u, []);
  const nameBad = c.state.kind === "refused" && c.state.key === "name";
  const off = c.offFields.length;
  const tests = testOn(caps, c.eff);

  let body;
  if (step === 0) {
    const say = universeSay(u);
    body = (
      <>
        <p className="cp-bigcount num" role="status"><b>{n}</b> {n === 1 ? "stock" : "stocks"}</p>
        <p className="cp-sent-l"><b>{say.charAt(0).toUpperCase() + say.slice(1)}.</b>{" "}
          <span className="muted">{!live ? `Which stocks ${SOON}: the run trades the S&P 500.` : u.mode === "sp500" ? "Tap a sector to take it out." : "Tap a sector to add it or take it out."}</span></p>
        <div className={live ? undefined : "cp-soonbox"} inert={!live || undefined}>
          <SectorBubbles picked={pickedSectors(u)} exclude={u.exclude} disabled={!live || !ways.sectors || busy}
            onTap={(code) => c.setMany(toSettings(tapSector(u, code)))} />
        </div>
        {n === 0 && <p className="cp-risk" role="status"><b>0 stocks:</b> pick at least one.</p>}
        <div className="cp-g2">
          <button type="button" className="cp-lc t-violet" disabled={!live || busy || !(ways.list || ways.picked)} onClick={() => setUni(ways.list ? "My lists" : "Pick stocks")}><Icon d={ICON.list} size={22} /><b>Use a list, or pick one by one</b>
            {live && !(ways.list || ways.picked) && <span className="muted cp-sent">{SOON}</span>}</button>
          <button type="button" className="cp-lc t-orange" disabled={!live || busy || !ways.exclude} onClick={() => setUni("Exclude")}><Icon d={ICON.x} size={22} /><b>Leave stocks out</b>
            <span className="muted cp-sent">{u.exclude.length ? `Leaves out ${u.exclude.join(", ")}` : "Nothing left out"}</span></button>
        </div>
        <p className="muted cp-sent">Safety filters stay on: tradable, enough volume, $5 or more, enough history. Sector counts are from 16 Dec 2026.</p>
      </>
    );
  } else if (step === 1) {
    body = (
      <>
        {rows(["rule"])}
        <section className="cp-say-card">
          <RankBand eff={c.eff} n={n || 1} />
          {rows(["enter_top_pct", "exit_top_pct"])}
        </section>
        <section className="cp-say-card">
          {rows(["max_names"])}
          <NameDots names={typeof c.eff.max_names === "number" ? c.eff.max_names : 30} />
          {rows(["atr_risk_pct", "schedule"])}
        </section>
        <section className="cp-say-card">{rows(["market_filter"])}</section>
      </>
    );
  } else if (step === 2) {
    body = (
      <>
        <section className="cp-say-card">
          <FallPic end={typeof c.eff.run_end_pct === "number" ? c.eff.run_end_pct : null} />
          {rows(["run_end_pct"])}
        </section>
        <section className="cp-say-card"><TrendPic on={c.eff.trend_exit !== false} />{rows(["trend_exit"])}</section>
      </>
    );
  } else if (step === 3) {
    body = (
      <>
        <div className="cp-stick"><PotBar eff={c.eff} last={last} /></div>
        <section className="cp-say-card">{rows(GROUPS[3].keys)}</section>
      </>
    );
  } else if (step === 4) {
    body = (
      <>
        <p className="muted">All start on. Each one is yours to switch off, on paper only. Switch one to see what it protects against.</p>
        <div className="cp-stick"><NetsPic eff={c.eff} /></div>
        <section className="cp-say-card">{rows(GROUPS[4].keys)}</section>
        <section className="cp-alwayscard"><h2>Always on</h2><p className="muted">{`These keep ${NAME} honest. No profile can switch them off, Custom included.`}</p>
          <AlwaysOnList items={caps.always_on} /></section>
      </>
    );
  } else {
    body = (
      <div className="cp-review">
        <section className="cp-rc" aria-label="What this run does">
          {summaryParts(caps, c.eff).map((p, i) => p.hue || p.bad ? <span key={i} className={`cp-pw${p.bad ? " bad" : ""}`}>{p.t}</span> : <span key={i}>{p.t}</span>)}
        </section>
        {off ? (
          <section className="cp-panel t-amber">
            <b className="cp-warn-h">Safety nets off: {off}</b>
            {c.offFields.map((f) => <span key={f.key} className="cp-offrow"><Icon d={ICON.shieldoff} size={20} /><span><b>{label(f)}</b><br /><span className="muted cp-sent">{risk(f)}</span></span></span>)}
            <button type="button" onClick={() => go(4)}>Look at the nets again</button>
          </section>
        ) : <p className="cp-panel t-green"><Icon d={ICON.safety} size={22} /><b>Every safety net is on.</b></p>}
        <label className="cp-lab" htmlFor={nameId}>Name</label>
        <input id={nameId} type="text" value={name} maxLength={40} disabled={busy} aria-invalid={nameBad || undefined}
          onChange={(e) => setName(e.currentTarget.value)} />
        {hasTest(caps) && <PastTestSwitch on={tests} busy={busy} onChange={(v) => c.set(TEST_KEY, v)} />}
        <p className="muted cp-sent">{testedWords(tests)} You pick the pot and start it on the next page.</p>
        <SaveLine state={c.state} />
      </div>
    );
  }

  return (
    <div className="cp-page cp-wizard pf-k-custom">
      <section className="cp-pin" aria-label="This run so far">
        <div className="cp-top">
          <span className="tag cp-tag"><Icon d={ICON.wrench} size={14} /> Custom · paper only</span>
          {step < end && <button type="button" className="linkbtn" onClick={() => go(end)}>Skip to review</button>}
        </div>
        <StepPath step={step} go={go} />
        <NetPin caps={caps} eff={c.eff} />
      </section>
      <p className="cp-stepline muted num">Step {step + 1} of {STEPS.length} · {STEPS[step]}</p>
      <h1 className="page-title" tabIndex={-1} ref={head}>{TITLE[step]}</h1>
      <div key={step} className={`cp-stepbody${dir ? ` cp-${dir}` : ""}`}>{body}</div>

      <div className="cp-foot">
        <button type="button" disabled={busy} onClick={() => (step ? go(step - 1) : nav(-1))}>Back</button>
        {step < end
          ? <button type="button" className="primary" onClick={() => go(step + 1)}>Next: {STEPS[step + 1]}</button>
          : <button type="button" className="primary" disabled={busy || c.blocked || !name.trim()} onClick={c.save}>{busy ? "Saving…" : tests ? "Save and test" : "Save"}</button>}
      </div>
      {c.blocked && step === end && <p className="cp-err" role="alert">Fix the values marked in red first: {Object.values(c.errors).join(" ")}</p>}
      {uni && <Universe c={c} caps={caps} open tab={uni} onClose={() => setUni(null)} />}
      <TypedConfirm open={c.state.kind === "confirm" || (busy && c.off.length > 0)} nets={c.offFields} busy={busy}
        onConfirm={c.confirm} onKeep={c.keepOn} onClose={c.cancel} />
    </div>
  );
}

