// The Custom profile (#1913, decision 31, profiles_v1.md 3.5, 3.6, 3.9; the owner-approved prototype of 22 Dec 2026):
// a six-step wizard (/profiles/custom) and the dashboard of a saved profile (/profiles/custom/:id). Its own lazy chunk
// with its own stylesheet (size budget). Every control comes from kb_profile_capabilities: a setting the engine does not
// read yet is greyed with "arrives with the next kaibo release". Every value starts at Kaibo default's, so every net
// starts on and Next is always allowed; the daily loss cap starts off (Kaibo default has none).
import "../colours.css";
import "./custom.css";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { Sheet } from "../../components/Sheet";
import { ErrorState } from "../../components/States";
import { Skeleton } from "../../components/Skeleton";
import { useLayout } from "../../lib/useLayout";
import type { Capabilities, ProfileDetail, SaveResult, Settings } from "./contract";
import { AlwaysOnList, Count, GroupRows, type RowCtx } from "./controls";
import { GROUPS, STEPS, changed, effective, label, summary } from "./model";
import { TypedConfirm } from "./TypedConfirm";
import { profilesRpc } from "./profilesRpc";
import { useCustom, type SaveState } from "./useCustom";
import { NAME } from "../../brand/brand";

export const CAPS_KEY = ["profiles", "capabilities"] as const;
export const profileKey = (id: number) => ["profiles", "profile", id] as const;
const MISSING = `Custom arrives with the next ${NAME} release: the server cannot list its settings yet. Nothing was changed.`;
const TESTED = "Saving runs a test replay that counts as an idea tested in Custom's own family. Results of this run are labelled Custom paper run: not tested.";

function useCaps() {
  return useQuery({ queryKey: CAPS_KEY, queryFn: () => profilesRpc.capabilities(), staleTime: 5 * 60_000 });
}

function Missing() {
  return <section className="card cp-missing" role="status"><b>{MISSING}</b></section>;
}

function SaveLine({ state }: { state: SaveState }) {
  if (state.kind === "saved") return <p className="cp-status" role="status">{state.changed ? `Version ${state.version} saved. The test replay runs tonight.` : "Nothing changed, so nothing was saved."}</p>;
  if (state.kind === "refused") return <p className="cp-err" role="alert">{state.text}</p>;
  return <p className="sr-only" role="status" />;
}

/** The nets that are off, or that every net is on (Review, the summary card and sheet). */
function NetsOff({ c, onChange }: { c: ReturnType<typeof useCustom>; onChange?: () => void }) {
  if (!c.offFields.length) return <p className="cp-allon">Every safety net is on.</p>;
  return (
    <div className="cp-netsoff">
      <b>Safety nets off: {c.offFields.length}</b>
      <ul>{c.offFields.map((f) => <li key={f.key}>{label(f)}</li>)}</ul>
      {onChange && <button type="button" className="linkbtn" onClick={onChange}>Change ›</button>}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ the wizard

export function CustomWizard() {
  const caps = useCaps();
  if (caps.isPending) return <Skeleton />;
  if (caps.isError) return <ErrorState what="The profile settings" error={caps.error} retry={() => void caps.refetch()} />;
  if (!caps.data) return <Missing />;
  return <Wizard caps={caps.data} />;
}

function Wizard({ caps }: { caps: Capabilities }) {
  const nav = useNavigate();
  const qc = useQueryClient();
  const [step, setStep] = useState(0);
  const [name, setName] = useState("Custom");
  const head = useRef<HTMLHeadingElement>(null);
  const nameId = useId();
  const onSaved = (r: SaveResult) => {
    qc.setQueryData(profileKey(r.id), { ...r, versions: [] } satisfies ProfileDetail);
    nav(`/profiles/custom/${r.id}`, { replace: true, state: { saved: r.version } });
  };
  const c = useCustom(caps, {}, { id: null, name, baseVersion: null, onSaved });
  useEffect(() => { head.current?.focus(); }, [step]);
  const last = STEPS.length - 1;
  const go = (n: number) => setStep(Math.max(0, Math.min(last, n)));
  const busy = c.state.kind === "saving";
  const ctx: RowCtx = { caps, eff: c.eff, base: null, busy, errors: c.errors, set: c.set, invalid: c.invalid };
  const g = GROUPS[step];
  const nameBad = c.state.kind === "refused" && c.state.key === "name";

  return (
    <div className="cp-page cp-wizard pf-k-custom">
      <div className="cp-top">
        <button type="button" className="linkbtn" onClick={() => (step ? go(step - 1) : nav(-1))}>‹ Back</button>
        {step < last && <button type="button" className="linkbtn" onClick={() => go(last)}>Skip to review</button>}
      </div>
      <span className="tag cp-tag pf-kind-tag">Custom · paper only</span>
      <ol className="cp-stepper" aria-label="Steps">
        {STEPS.map((s, i) => (
          <li key={s} aria-current={i === step ? "step" : undefined} className={i < step ? "done" : undefined}>
            <button type="button" className="linkbtn" onClick={() => go(i)}>{i + 1}. {s}</button>
          </li>
        ))}
      </ol>
      <p className="cp-stepline muted num">Step {step + 1} of {STEPS.length} · {STEPS[step]}</p>
      <span className="cp-prog" aria-hidden="true"><i style={{ transform: `scaleX(${(step + 1) / STEPS.length})` }} /></span>
      <h1 className="page-title" tabIndex={-1} ref={head}>{step === last ? "Review" : g.step === "Stocks" ? "Which stocks?" : g.step === "Rule" ? "The rule" : g.step}</h1>

      {step < last ? (
        <>
          {g.id === "nets" && <p className="muted">All start on. Each one is yours to switch off, on paper only. Switch one to see what it protects against.</p>}
          {g.id === "nets" && <Count caps={caps} g={g} eff={c.eff} />}
          <GroupRows g={g} ctx={ctx} />
          {g.id === "nets" && (
            <section className="cp-alwayscard"><h2>Always on</h2><p className="muted">{`These keep ${NAME} honest. No profile can switch them off, Custom included.`}</p>
              <AlwaysOnList items={caps.always_on} /></section>
          )}
        </>
      ) : (
        <div className="cp-review">
          <section className="card"><h2>What this run does</h2><p className="muted">{summary(caps, c.eff)}</p></section>
          <section className={`card${c.offFields.length ? " cp-warncard" : ""}`}><NetsOff c={c} onChange={() => go(4)} /></section>
          <label className="cp-lab" htmlFor={nameId}>Name</label>
          <input id={nameId} type="text" value={name} maxLength={40} disabled={busy} aria-invalid={nameBad || undefined}
            onChange={(e) => setName(e.currentTarget.value)} />
          <p className="muted cp-sent">{TESTED}</p>
          <SaveLine state={c.state} />
        </div>
      )}

      <div className="cp-foot">
        <button type="button" disabled={step === 0 || busy} onClick={() => go(step - 1)}>Back</button>
        {step < last
          ? <button type="button" className="primary" onClick={() => go(step + 1)}>Next: {STEPS[step + 1]}</button>
          : <button type="button" className="primary" disabled={busy || c.blocked || !name.trim()} onClick={c.save}>{busy ? "Saving and testing…" : "Save and test"}</button>}
      </div>
      {c.blocked && step === last && <p className="cp-err" role="alert">Fix the values marked in red first: {Object.values(c.errors).join(" ")}</p>}
      <TypedConfirm open={c.state.kind === "confirm" || (busy && c.off.length > 0)} nets={c.offFields} version={1} busy={busy}
        onConfirm={c.confirm} onKeep={c.keepOn} onClose={c.cancel} />
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ the dashboard

export function CustomDashboard() {
  const { id: raw } = useParams();
  const id = Number(raw);
  const caps = useCaps();
  const prof = useQuery({ queryKey: profileKey(id), queryFn: () => profilesRpc.profile(id), enabled: Number.isInteger(id) && id > 0 });
  if (!Number.isInteger(id) || id <= 0) return <section className="card" role="alert">This profile does not exist.</section>;
  if (caps.isPending || prof.isPending) return <Skeleton />;
  if (caps.isError) return <ErrorState what="The profile settings" error={caps.error} retry={() => void caps.refetch()} />;
  if (prof.isError) return <ErrorState what="The profile" error={prof.error} retry={() => void prof.refetch()} />;
  if (!caps.data || !prof.data) return <Missing />;
  if (prof.data.kind !== "custom") return <section className="card" role="status">{prof.data.name} is not a Custom profile: its settings are set on its own page.</section>;
  return <Dashboard key={`${prof.data.id}`} caps={caps.data} p={prof.data} />;
}

const fmtDay = (iso: string) => {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
};

function Dashboard({ caps, p }: { caps: Capabilities; p: ProfileDetail }) {
  const qc = useQueryClient();
  const loc = useLocation();
  const layout = useLayout();
  const wide = layout === "wide";
  const [saved, setSaved] = useState<{ settings: Settings; version: number; at: string }>({ settings: p.settings, version: p.version, at: p.updated_at });
  const [open, setOpen] = useState<Record<string, boolean>>({ nets: true });
  const [sel, setSel] = useState<string>("nets");
  const [sheet, setSheet] = useState(false);
  const onSaved = (r: SaveResult) => {
    if (r.saved) setSaved({ settings: r.settings, version: r.version, at: r.updated_at });
    c.reset(r.settings);
    setSheet(false);
    qc.setQueryData(profileKey(r.id), (old: ProfileDetail | undefined) => ({ ...(old ?? p), ...r }));
    void qc.invalidateQueries({ queryKey: ["profiles"], refetchType: "none" });
  };
  const c = useCustom(caps, p.settings, { id: p.id, name: p.name, baseVersion: saved.version, onSaved });
  const base = effective(caps, saved.settings);
  const busy = c.state.kind === "saving";
  const ctx: RowCtx = { caps, eff: c.eff, base, busy, errors: c.errors, set: c.set, invalid: c.invalid };
  const nChanged = changed(caps, base, c.eff).length;
  const nOff = c.off.length;
  const tally = `${nChanged} change${nChanged === 1 ? "" : "s"} · ${nOff} net${nOff === 1 ? "" : "s"} off`;
  const next = saved.version + 1;
  const justSaved = (loc.state as { saved?: number } | null)?.saved;
  const firstLine: SaveState = c.state.kind === "idle" && justSaved ? { kind: "saved", version: justSaved, changed: true } : c.state;

  // A refused setting scrolls into view (profiles_v1.md section 4: "Refused by the server").
  useEffect(() => {
    if (c.state.kind !== "refused" || !c.state.key) return;
    const g = GROUPS.find((x) => x.keys.includes((c.state as { key: string }).key));
    if (g) { setOpen((o) => ({ ...o, [g.id]: true })); setSel(g.id); }
    requestAnimationFrame(() => document.querySelector(`[data-key="${(c.state as { key: string }).key}"]`)?.scrollIntoView?.({ block: "center" }));
  }, [c.state]);

  const saveBtn = (
    <button type="button" className="primary cp-save" disabled={busy || c.blocked} onClick={c.save}>
      {busy ? "Saving and testing…" : `Save as version ${next}`}
    </button>
  );
  const summaryCard = (
    <>
      <h2>What this run does</h2>
      <p className="muted">{summary(caps, c.eff)}</p>
      <NetsOff c={c} />
      <span className="cp-tally num">{tally}</span>
      <span className="muted cp-sent num">Version {saved.version} · saved {fmtDay(saved.at)}</span>
      {saveBtn}
      {c.blocked && <p className="cp-err" role="alert">Fix the values marked in red first.</p>}
      <p className="muted cp-sent">{TESTED}</p>
    </>
  );

  return (
    <div className={`cp-page cp-dash pf-k-custom${wide ? " is-wide" : ""}`}>
      <div className="cp-dash-head">
        <h1 className="page-title">{p.name}</h1>
        <span className="tag cp-tag pf-kind-tag">Custom</span>
        <span className="tag pf-paper-tag">Paper only</span>
        {nOff > 0 && <span className="cp-badge pf-net-badge">Safety nets off · {nOff}</span>}
      </div>
      <SaveLine state={firstLine} />

      {wide ? (
        <div className="cp-cols">
          <nav aria-label="Groups" className="cp-rail">
            {GROUPS.map((g) => (
              <button key={g.id} type="button" aria-current={sel === g.id ? "true" : undefined} onClick={() => setSel(g.id)}>
                <b>{g.title}</b><Count caps={caps} g={g} eff={c.eff} />
              </button>
            ))}
            <button type="button" aria-current={sel === "always" ? "true" : undefined} onClick={() => setSel("always")}>
              <b>Always on</b><span className="cp-count">{caps.always_on.length} locked</span>
            </button>
          </nav>
          <section className="card cp-mid" aria-label={GROUPS.find((g) => g.id === sel)?.title ?? "Always on"}>
            {sel === "always"
              ? <><h2>Always on</h2><AlwaysOnList items={caps.always_on} /></>
              : GROUPS.filter((g) => g.id === sel).map((g) => <div key={g.id}><h2>{g.title}</h2><GroupRows g={g} ctx={ctx} /></div>)}
          </section>
          <aside className="card cp-sum" aria-label="Summary">{summaryCard}</aside>
        </div>
      ) : (
        <>
          <div className="cp-accs">
            {GROUPS.map((g) => <Acc key={g.id} title={g.title} hint={<Count caps={caps} g={g} eff={c.eff} />} open={!!open[g.id]}
              onToggle={() => setOpen((o) => ({ ...o, [g.id]: !o[g.id] }))}><GroupRows g={g} ctx={ctx} /></Acc>)}
            <Acc title="Always on" hint={<span className="cp-count">{caps.always_on.length} locked</span>} open={!!open.always}
              onToggle={() => setOpen((o) => ({ ...o, always: !o.always }))}><AlwaysOnList items={caps.always_on} /></Acc>
          </div>
          <div className="cp-bar">
            <span className="num">{tally}</span>
            <button type="button" className="primary" onClick={() => setSheet(true)}>Review and save</button>
          </div>
          <Sheet open={sheet && c.state.kind !== "confirm"} onClose={() => setSheet(false)} title="Review and save">
            <div className="cp-sheetsum">{summaryCard}</div>
          </Sheet>
        </>
      )}
      <TypedConfirm open={c.state.kind === "confirm" || (busy && nOff > 0)} nets={c.offFields} version={next} busy={busy}
        onConfirm={c.confirm} onKeep={c.keepOn} onClose={c.cancel} />
    </div>
  );
}

/** A group on the phone: a button with aria-expanded and aria-controls over its rows (profiles_v1.md section 6). */
function Acc({ title, hint, open, onToggle, children }: { title: string; hint: ReactNode; open: boolean; onToggle: () => void; children: ReactNode }) {
  const id = useId();
  return (
    <section className="cp-acc">
      <h2 className="cp-acc-h">
        <button type="button" aria-expanded={open} aria-controls={id} onClick={onToggle}>
          <span className="cp-acc-t">{title}</span>{hint}<span className="cp-chev" aria-hidden="true">›</span>
        </button>
      </h2>
      <div id={id} className="cp-acc-body" hidden={!open}>{open ? children : null}</div>
    </section>
  );
}
