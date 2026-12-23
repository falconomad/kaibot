// The single rule builder (owner, 23 Dec 2026: "single builder"; approved designs of the same day): twelve steps on one set of
// settings, a Custom profile's (custom/useCustom.ts: the same draft, checks, typed confirmation and save as before).
//   /profiles/custom?d=<draft>&s=<step>   a new rule; the draft stays on this device until it is saved
//   /profiles/custom/:id/edit?s=<step>    a saved rule; saving makes its next version
// Next is always allowed: every value starts at a safe figure. `s=all` is the phone's list of steps, `add=1` "Add a signal".
import "../profiles.css";
import "../custom/custom.css";
import "./builder.css";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import { Navigate, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Back } from "../../components/Back";
import { Skeleton } from "../../components/Skeleton";
import { ErrorState } from "../../components/States";
import { newKey } from "../../lib/intentkey";
import { useLayout } from "../../lib/useLayout";
import { PK, profilesRpc as profiles } from "../rpc";
import { freeName } from "../useStart";
import type { Capabilities, ProfileDetail, SaveResult, Settings } from "../custom/contract";
import type { RowCtx } from "../custom/controls";
import { trialsKey } from "../custom/PastTest";
import { effective } from "../custom/model";
import { Missing, SaveLine, profileKey, testedWords, useCaps } from "../custom/parts";
import { profilesRpc } from "../custom/profilesRpc";
import { TypedConfirm } from "../custom/TypedConfirm";
import { useLists } from "../custom/UniversePicker";
import { testOn } from "../custom/PastTest";
import { NO_ANSWER_SAVE, takeNewer, useCustom } from "../custom/useCustom";
import { withBuilder } from "./fields";
import { draftOf, dropDraft, editKey, keepDraft, type Draft } from "./drafts";
import { AllSteps, NetWord, Rail, StepBoard, StepRows, Would } from "./Frame";
import { ICONS, STEPS, autoName, lines, stepIndex, stepOfKey } from "./model";
import { Card, Rows, type B } from "./Parts";
import { Icon } from "../custom/icons";
import { StocksStep } from "./Stocks";
import { AddSignal, BuyingStep, ChecksStep, LossStep, MarketStep, NetsOffCard, NetsStep, ProfitStep, SignalsStep, SizeStep, StopStep, TestStep } from "./Steps";

export const RULES_HOME = "/rule/rules";
export const savedPath = (id: number) => `/profiles/custom/${id}`;
export const draftPath = (key: string, s?: string) => `/profiles/custom?d=${encodeURIComponent(key)}${s ? `&s=${s}` : ""}`;

/** A new rule, or an unfinished one: its draft is named in the address. */
export function NewBuilder() {
  const [sp] = useSearchParams(), d = sp.get("d"), caps = useBuilderCaps();
  if (!d) return <Navigate replace to={draftPath(newKey())} />;
  if (caps.wait) return caps.wait;
  return <Builder key={d} caps={caps.data} draftKey={d} saved={null} />;
}
/** A saved rule. A draft of it from an older version is not used: its changes were made to other values. */
export function EditBuilder() {
  const id = Number(useParams().id), caps = useBuilderCaps(), ok = Number.isInteger(id) && id > 0;
  const prof = useQuery({ queryKey: profileKey(id), queryFn: () => profilesRpc.profile(id), enabled: ok });
  if (!ok) return <section className="card" role="alert">This rule does not exist.</section>;
  if (caps.wait) return caps.wait;
  if (prof.isPending) return <Skeleton />;
  if (prof.isError && !prof.data) return <ErrorState what="The rule" error={prof.error} retry={() => void prof.refetch()} />;
  if (!prof.data) return <Missing />;
  if (prof.data.kind !== "custom") return <section className="card" role="status">{prof.data.name} is not a rule of your own: its settings are set on its own page.</section>;
  return <Builder key={id} caps={caps.data} draftKey={editKey(id)} saved={prof.data} />;
}
type Ready = { wait: null; data: Capabilities } | { wait: React.JSX.Element; data: null };
export function useBuilderCaps(): Ready {
  const q = useCaps(), data = useMemo(() => (q.data ? withBuilder(q.data) : null), [q.data]);
  if (q.isPending) return { wait: <Skeleton />, data: null };
  if (q.isError && !data) return { wait: <ErrorState what="The rule settings" error={q.error} retry={() => void q.refetch()} />, data: null };
  return data ? { wait: null, data } : { wait: <Missing />, data: null };
}

function Builder({ caps, draftKey, saved }: { caps: Capabilities; draftKey: string; saved: ProfileDetail | null }) {
  const nav = useNavigate(), qc = useQueryClient(), wide = useLayout() !== "phone", nameId = useId();
  const [sp, setSp] = useSearchParams();
  const [old] = useState<Draft | null>(() => { const d = draftOf(draftKey); return d && d.id === (saved?.id ?? null) && d.base === (saved?.version ?? null) ? d : null; });
  const s = sp.get("s"), all = s === "all" && !wide, was = useRef(stepIndex(old?.step ?? null)), at = s && s !== "all" ? stepIndex(s) : was.current, adding = at === 1 && sp.get("add") === "1", step = STEPS[at], last = at === STEPS.length - 1;
  was.current = at; // the list of steps goes back to the step it was opened from
  const [seen, setSeen] = useState(Math.max(old?.seen ?? 0, saved ? STEPS.length : at + 1));
  const [typed, setTyped] = useState<string | null>(old?.name ?? saved?.name ?? null);
  const [touched, setTouched] = useState(old !== null);
  const [stepOf, setStepOf] = useState<"fwd" | "back" | null>(null);
  const gone = useRef(false), head = useRef<HTMLHeadingElement>(null), first = useRef(true);
  const list = useQuery({ queryKey: PK.list, queryFn: profiles.list, retry: false, staleTime: 60_000 }), lists = useLists();
  const start: Settings = old?.settings ?? saved?.settings ?? {};
  // the version this page builds on: a newer one read meanwhile is taken over only when nothing here is lost by it (takeNewer)
  const [held, setHeld] = useState(saved ? { settings: saved.settings, version: saved.version, at: saved.updated_at } : null);
  const onSaved = (r: SaveResult, mine: boolean) => {
    gone.current = true; dropDraft(draftKey);
    qc.setQueryData(profileKey(r.id), (o: ProfileDetail | undefined) => ({ ...(o ?? saved ?? {}), ...r, versions: o?.versions ?? saved?.versions ?? [] } as ProfileDetail));
    void qc.invalidateQueries({ queryKey: profileKey(r.id) }); void qc.invalidateQueries({ queryKey: trialsKey(r.id) }); void qc.invalidateQueries({ queryKey: PK.list });
    nav(savedPath(r.id), { replace: true, state: mine ? { saved: r.version } : null });
  };
  const auto = useRef("");
  const name = typed ?? auto.current;
  const c = useCustom(caps, start, { id: saved?.id ?? null, name, baseVersion: held?.version ?? null, onSaved });
  const newer = saved && held ? takeNewer(caps, saved, held, c) : null;
  if (newer) setHeld(newer);
  auto.current = freeName(autoName(c.eff), list.data ?? []);
  const shown = typed ?? auto.current, busy = c.state.kind === "saving";
  const base = useMemo(() => (held ? effective(caps, held.settings) : null), [caps, held]);
  const ctx: RowCtx = { caps, eff: c.eff, base, busy, errors: c.errors, set: (k, v) => { setTouched(true); c.set(k, v); }, invalid: c.invalid };
  const b: B = { caps, ctx, busy, wide, editing: !!saved, lists: lists.data ?? [], listsState: lists.isPending ? "loading" : lists.isError ? "failed" : "ready",
    c: { ...c, set: ctx.set, setMany: (v) => { setTouched(true); c.setMany(v); } } };
  const words = lines(caps, c.eff, b.lists);

  const go = (i: number, more?: Record<string, string>) => {
    const to = Math.max(0, Math.min(STEPS.length - 1, i));
    setStepOf(to >= at ? "fwd" : "back"); setSeen((n) => Math.max(n, to + 1)); if (to !== at) setTouched(true);
    setSp({ ...(saved ? {} : { d: draftKey }), s: STEPS[to].id, ...more });
  };
  // every change is kept on this device; nothing is written for a rule that was only opened
  useEffect(() => { if (touched && !gone.current) keepDraft({ key: draftKey, id: saved?.id ?? null, base: held?.version ?? null, name: typed, settings: c.draft, step: step.id, seen }); }, [touched, c.draft, typed, step.id, seen]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (first.current) { first.current = false; return; } window.scrollTo?.(0, 0); head.current?.focus({ preventScroll: true }); }, [at, all, adding]);
  // no answer to a save: read the rule again; when it is stored after all, this page is done
  const lost = c.state.kind === "refused" && c.state.text === NO_ANSWER_SAVE, stored = c.state.kind === "saved" ? c.state.version : 0;
  useEffect(() => { if (lost && saved) void qc.invalidateQueries({ queryKey: profileKey(saved.id) }); }, [lost]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (!stored || !saved || gone.current) return; gone.current = true; dropDraft(draftKey); nav(savedPath(saved.id), { replace: true, state: { saved: stored } }); }, [stored]); // eslint-disable-line react-hooks/exhaustive-deps
  // a setting the server refused opens on its own step
  useEffect(() => { if (c.state.kind === "refused" && c.state.key && c.state.key !== "name") { const i = stepOfKey(c.state.key); if (i >= 0) go(i); } }, [c.state]); // eslint-disable-line react-hooks/exhaustive-deps

  const off = c.offFields.length, tests = testOn(caps, c.eff), nameBad = c.state.kind === "refused" && c.state.key === "name";
  const review = () => {
    const nameCard = <Card><label className="bld-lab" htmlFor={nameId}>Name</label><input id={nameId} type="text" value={shown} maxLength={40} disabled={busy} aria-invalid={nameBad || undefined} onChange={(e) => { setTouched(true); setTyped(e.currentTarget.value); }} /></Card>;
    const tell = <Card><Rows b={b} keys={["notify_trades"]} /></Card>, would = <Would eff={c.eff} lists={b.lists} wide={false} />;
    return (
      <>
        {wide ? <div className="bld-cols"><div>{nameCard}</div><div>{tell}</div></div> : nameCard}
        {off > 0 && <NetsOffCard b={b} />}
        {wide ? <StepBoard words={words} edit={go} /> : <Card><StepRows words={words} edit={go} /></Card>}
        {would}{!wide && tell}
        <p className="muted bld-cap">{testedWords(tests)} You pick the pot and start it on the next page.</p>
        <SaveLine state={c.state} />
        {c.blocked && <p className="cp-err" role="alert">Fix the values marked in red first. {Object.values(c.errors).join(" ")}</p>}
      </>
    );
  };
  const body = all ? <AllSteps words={words} go={go} /> : adding ? <AddSignal b={b} done={() => go(1)} />
    : [<StocksStep key="0" b={b} />, <SignalsStep key="1" b={b} add={() => go(1, { add: "1" })} />, <ChecksStep key="2" b={b} />, <MarketStep key="3" b={b} />, <BuyingStep key="4" b={b} />, <SizeStep key="5" b={b} />,
      <StopStep key="6" b={b} />, <ProfitStep key="7" b={b} />, <LossStep key="8" b={b} />, <NetsStep key="9" b={b} />, <TestStep key="10" b={b} />][at] ?? review();
  const title = all ? "All steps" : adding ? "Add a signal" : step.title;
  const picks = !last && !all && (wide || at === 1 || at === 4);
  const back = () => (adding ? go(1) : at ? go(at - 1) : nav(saved ? savedPath(saved.id) : RULES_HOME));
  const why = c.state.kind === "refused" && !last ? c.state.text : null;

  return (
    <div className={`bld bld-h-${step.id}${wide ? " is-wide" : ""}`}>
      {!wide && <div className="bld-pin">
        <div className="bld-line"><button type="button" aria-expanded={all} onClick={() => (all ? go(at) : setSp({ ...(saved ? {} : { d: draftKey }), s: "all" }))}><Icon d={ICONS.list} size={17} /> {all ? "All steps" : `Step ${at + 1} of ${STEPS.length}`}</button><NetWord off={off} /></div>
        <div className="bld-seg12" aria-hidden="true">{STEPS.map((x, i) => <i key={x.id} className={i <= at ? "on" : undefined} />)}</div></div>}
      {wide && <Rail at={at} seen={seen} words={words} go={go} />}
      <div className="bld-main">
        {all && <Back to={RULES_HOME} label="Rules" />}
        <h1 className="page-title" tabIndex={-1} ref={head}>{title}</h1>
        {why && <p className="cp-err" role="alert">{why}</p>}
        <div className="bld-flex">
          <div key={`${at}${adding}${all}`} className={`bld-body${stepOf ? ` cp-${stepOf}` : ""}`}>{body}{picks && !wide && !adding && <Would eff={c.eff} lists={b.lists} wide={false} />}</div>
          {picks && wide && <aside className="bld-aside"><Would eff={c.eff} lists={b.lists} wide /></aside>}
        </div>
      </div>
      {!all && <div className="bld-foot">
        {wide && <><b className="bld-foot-n">{shown}</b><span className="muted bld-cap">{touched ? "Saved as a draft on this device" : saved ? `Version ${held?.version ?? saved.version}` : "Nothing saved yet"}</span><NetWord off={off} /><span className="bld-gap" /></>}
        <button type="button" disabled={busy} onClick={back}>Back</button>
        {wide && !last && <button type="button" onClick={() => go(STEPS.length - 1)}>Skip to review</button>}
        {last ? <button type="button" className="primary" disabled={busy || c.blocked || !shown.trim()} onClick={c.save}>{busy ? "Saving…" : "Save rule"}</button>
          : <button type="button" className="primary" onClick={() => go(at + 1)}>Next: {STEPS[at + 1].name}</button>}
      </div>}
      <TypedConfirm open={c.state.kind === "confirm" || (busy && c.off.length > 0)} nets={c.offFields} busy={busy} onConfirm={c.confirm} onKeep={c.keepOn} onClose={c.cancel} />
    </div>
  );
}
