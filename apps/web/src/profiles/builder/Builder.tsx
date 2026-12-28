// The single rule builder (owner, 23 Dec 2026: "single builder"; approved designs of the same day): twelve steps on one set of
// settings, a Custom profile's (custom/useCustom.ts: the same draft, checks, typed confirmation and save as before).
//   /profiles/custom?d=<draft>&s=<step>   a new rule; the draft stays on this device until it is saved
//   /profiles/custom/:id/edit?s=<step>    a saved rule; saving makes its next version
// Next is always allowed: every value starts at a safe figure. `s=all` is the phone's list of steps, `add=1` "Add a signal".
import "../profiles.css";
import "../custom/custom.css";
import "./builder.css";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Navigate, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Back } from "../../components/Back";
import { Skeleton } from "../../components/Skeleton";
import { ErrorState } from "../../components/States";
import { newKey } from "../../lib/intentkey";
import { useLayout } from "../../lib/useLayout";
import type { Capabilities, ProfileDetail } from "../custom/contract";
import { Icon } from "../custom/icons";
import { Missing, SaveLine } from "../custom/parts";
import { profileKey, testedWords } from "../custom/useCaps";
import { profilesRpc } from "../custom/profilesRpc";
import { RULE_GONE, ruleGone } from "../errors";
import { TypedConfirm } from "../custom/TypedConfirm";
import { editKey, finishedAs } from "./drafts";
import { AllSteps, NetWord, Rail, StepBoard, StepRows, Would } from "./Frame";
import { ICONS, STEPS } from "./model";
import { Card, Rows } from "./Parts";
import { RULES_HOME, draftPath, savedPath } from "./paths";
import { StocksStep } from "./Stocks";
import { AddSignal, BuyingStep, ChecksStep, LossStep, MarketStep, NetsOffCard, NetsStep, ProfitStep, SignalsStep, SizeStep, StopStep, TestStep } from "./Steps";
import { SAVE_ENDS, afterSave } from "./words";
import { useBuilder, useBuilderCapsQuery } from "./useBuilder";

/** A new rule, or an unfinished one: its draft is named in the address. */
export function NewBuilder() {
  const [sp] = useSearchParams(), d = sp.get("d"), caps = useBuilderCaps(), rule = useMemo(() => (d ? finishedAs(d) : null), [d]); // looked up when it opens
  if (!d) return <><Navigate replace to={draftPath(newKey(), "stocks")} /><Skeleton /></>; // never an empty page between the two addresses
  if (rule !== null) return <><Navigate replace to={savedPath(rule)} /><Skeleton /></>; // saved meanwhile: Back is never an empty copy
  if (caps.wait) return caps.wait;
  return <Builder key={d} caps={caps.data} draftKey={d} saved={null} />;
}
/** A saved rule. A draft of it from an older version stays, and the page says so. */
export function EditBuilder() {
  const id = Number(useParams().id), caps = useBuilderCaps(), ok = Number.isInteger(id) && id > 0;
  const prof = useQuery({ queryKey: profileKey(id), queryFn: () => profilesRpc.profile(id), enabled: ok });
  if (!ok) return <section className="card" role="alert">This rule does not exist.</section>;
  if (caps.wait) return caps.wait;
  if (prof.isPending) return <Skeleton />;
  // a read that fails again keeps what is on the screen: a save without an answer would lose its key with it (W10-2)
  if (ruleGone(prof.error) && !prof.data) return <section className="card" role="alert">{RULE_GONE}</section>;
  if (prof.isError && !prof.data) return <ErrorState what="The rule" error={prof.error} retry={() => void prof.refetch()} />;
  if (!prof.data) return <Missing />;
  if (prof.data.kind !== "custom") return <section className="card" role="status">{prof.data.name} is not a rule of your own: its settings are set on its own page.</section>;
  return <Builder key={id} caps={caps.data} draftKey={editKey(id)} saved={prof.data} />;
}
type Ready = { wait: null; data: Capabilities } | { wait: React.JSX.Element; data: null };
export function useBuilderCaps(): Ready {
  const q = useBuilderCapsQuery();
  if (q.pending) return { wait: <Skeleton />, data: null };
  if (q.error) return { wait: <ErrorState what="The rule settings" error={q.error} retry={q.refetch} />, data: null };
  return q.data ? { wait: null, data: q.data } : { wait: <Missing />, data: null };
}

function Builder({ caps, draftKey, saved: now }: { caps: Capabilities; draftKey: string; saved: ProfileDetail | null }) {
  const nav = useNavigate(), wide = useLayout() !== "phone", nameId = useId(), [sp, setSp] = useSearchParams(), head = useRef<HTMLHeadingElement>(null), first = useRef(true);
  // every step is an entry in the browser's history, counted from the one the builder was opened on (`n`): once saved, the steps
  // are left behind, so that one Back leaves the saved rule
  const loc = useLocation(), n = (loc.state as { n?: number } | null)?.n ?? 0, moved = useRef(""), [to, setTo] = useState<{ path: string; state: { saved: number } | null } | null>(null);
  useEffect(() => { moved.current = ""; }, [loc.key]);
  const move = (p: Record<string, string>) => { const k = JSON.stringify(p); if (moved.current === k) return; moved.current = k; setSp(p, { state: { n: n + 1 } }); }; // two clicks in one moment are one step
  const x = useBuilder({ caps, draftKey, now, s: sp.get("s"), add: sp.get("add"), wide, move, done: (r, mine) => { setTo({ path: savedPath(r.id), state: mine ? { saved: r.version } : null }); if (n) nav(-n); } });
  useLayoutEffect(() => {
    if (!to) return;
    const open = () => nav(to.path, { replace: true, state: to.state });
    if (!n) { open(); return; }
    const id = setTimeout(open, 1_000); // the browser no longer has that entry (it keeps about fifty)
    return () => clearTimeout(id);
  }, [to, n]); // eslint-disable-line react-hooks/exhaustive-deps
  const { b, c, saved, at, all, adding, step, last, seen, stepOf, touched, go, words, off, busy, name: shown } = x;
  useEffect(() => { if (first.current) { first.current = false; return; } window.scrollTo?.(0, 0); head.current?.focus({ preventScroll: true }); }, [at, all, adding]);

  const review = () => {
    const nameCard = <Card><label className="bld-lab" htmlFor={nameId}>Name</label><input id={nameId} type="text" value={shown} maxLength={40} disabled={busy} aria-invalid={x.nameBad || undefined} onChange={(e) => x.rename(e.currentTarget.value)} /></Card>;
    const tell = <Card><Rows b={b} keys={["notify_trades"]} /></Card>, would = <Would eff={c.eff} lists={b.lists} wide={false} />;
    return (
      <>
        {wide ? <div className="bld-cols"><div>{nameCard}</div><div>{tell}</div></div> : nameCard}
        {off > 0 && <NetsOffCard b={b} />}
        {wide ? <StepBoard words={words} edit={go} /> : <Card><StepRows words={words} edit={go} /></Card>}
        {would}{!wide && tell}
        <p className="muted bld-cap">{testedWords(x.tests)} {afterSave(x.running)}</p>
        {x.ends && <p className="loss" role="alert">{x.ends}</p>}
        <SaveLine state={c.state} />
        {x.fix && <p className="cp-err" role="alert">{x.fix}</p>}
      </>
    );
  };
  const body = all ? <AllSteps words={words} go={go} /> : adding ? <AddSignal b={b} done={() => go(1)} />
    : [<StocksStep key="0" b={b} />, <SignalsStep key="1" b={b} add={() => go(1, { add: "1" })} />, <ChecksStep key="2" b={b} />, <MarketStep key="3" b={b} />, <BuyingStep key="4" b={b} />, <SizeStep key="5" b={b} />,
      <StopStep key="6" b={b} />, <ProfitStep key="7" b={b} />, <LossStep key="8" b={b} />, <NetsStep key="9" b={b} />, <TestStep key="10" b={b} />][at] ?? review();
  const back = () => { if (!x.back()) nav(saved ? savedPath(saved.id) : RULES_HOME); };

  return (
    <div className={`bld bld-h-${step.id}${wide ? " is-wide" : ""}`}>
      {!wide && <div className="bld-pin">
        <div className="bld-line"><button type="button" aria-expanded={all} onClick={x.toggleAll}><Icon d={ICONS.list} size={17} /> {all ? "All steps" : `Step ${at + 1} of ${STEPS.length}`}</button><NetWord off={off} /></div>
        <div className="bld-seg12" aria-hidden="true">{STEPS.map((y, i) => <i key={y.id} className={i <= at ? "on" : undefined} />)}</div></div>}
      {wide && <Rail at={at} seen={seen} words={words} go={go} />}
      <div className="bld-main">
        {all && <Back to={RULES_HOME} label="Rules" />}
        <h1 className="page-title" tabIndex={-1} ref={head}>{x.title}</h1>
        {x.why && <p className="cp-err" role="alert">{x.why}</p>}
        {x.notes.map((n) => <p key={n} className="bld-note muted" role="status">{n}</p>)}
        {x.older && <div className="bld-older" role="status"><p>{x.older.text}</p><button type="button" disabled={busy} onClick={x.older.drop}>{x.older.label}</button></div>}
        <div className="bld-flex">
          <div key={`${at}${adding}${all}`} className={`bld-body${stepOf ? ` cp-${stepOf}` : ""}`}>{body}{x.picks && !wide && !adding && <Would eff={c.eff} lists={b.lists} wide={false} />}</div>
          {x.picks && wide && <aside className="bld-aside"><Would eff={c.eff} lists={b.lists} wide /></aside>}
        </div>
      </div>
      {!all && <div className="bld-foot">
        {wide && <><b className="bld-foot-n">{shown}</b><span className="muted bld-cap">{touched ? "Saved as a draft on this device" : saved ? `Version ${saved.version}` : "Nothing saved yet"}</span><NetWord off={off} /><span className="bld-gap" /></>}
        <button type="button" disabled={busy} onClick={back}>Back</button>
        {wide && !last && <button type="button" onClick={() => go(STEPS.length - 1)}>Skip to review</button>}
        {last ? <button type="button" className={x.ends ? "destructive" : "primary"} disabled={x.cannotSave} onClick={c.save}>{busy ? "Saving…" : x.ends ? SAVE_ENDS : "Save rule"}</button>
          : <button type="button" className="primary" onClick={() => go(at + 1)}>Next: {STEPS[at + 1].name}</button>}
      </div>}
      <TypedConfirm open={c.state.kind === "confirm" || (busy && c.off.length > 0)} nets={c.offFields} busy={busy} onConfirm={c.confirm} onKeep={c.keepOn} onClose={c.cancel} />
    </div>
  );
}
