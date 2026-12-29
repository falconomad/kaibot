// A saved rule (approved designs, 23 Dec 2026): start it on paper, change it, copy it; what its test said, what it does, its
// earlier versions, and deleting it. "Go back" opens an earlier version's settings at the last step: saving them makes the
// next version, so nothing is ever overwritten and a net that was off then is asked about again.
import "../profiles.css";
import "../custom/custom.css";
import "../../pages/rules.css";
import "../../components/ruleresult/ruleresult.css";
import "./builder.css";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { Back } from "../../components/Back";
import { usePageName, useRunCtx } from "../../components/Shell";
import { Sheet } from "../../components/Sheet";
import { Skeleton } from "../../components/Skeleton";
import { ErrorState } from "../../components/States";
import { clock, dateWord } from "../../lib/fmt";
import { DELETE_WORDS, useProfileList } from "../useProfileList";
import type { Capabilities, ProfileDetail } from "../custom/contract";
import { Icon } from "../custom/icons";
import { effective, netsOff } from "../custom/model";
import { PastTest } from "../custom/PastTest";
import { CURVE_TITLE, hasTest, testOn, useTestCurve } from "../custom/usePastTest";
import { ResultChart } from "../../components/ResultChart";
import { Missing, SaveLine } from "../custom/parts";
import { profileKey } from "../custom/useCaps";
import { profilesRpc } from "../custom/profilesRpc";
import { RULE_GONE, ruleGone } from "../errors";
import { StartCustom } from "../custom/StartCustom";
import { useLists } from "../custom/useUniverse";
import { runOver } from "../../lib/endline";
import { ownRuleNow } from "../../lib/rulesview";
import { useLayout } from "../../lib/useLayout";
import { useBuilderCaps } from "./Builder";
import { useDrafts } from "./drafts";
import { NetWord, StepRows, Would } from "./Frame";
import { openSettings, unfinished } from "./idea";
import { ICONS, lines } from "./model";
import { asSaved } from "../custom/universe";
import { Card, Mark } from "./Parts";
import { RULES_HOME, editPath, savedPath } from "./paths";
import { GO_BACK, notUsed, versionWords } from "./words";

export function SavedRule() {
  const id = Number(useParams().id), ok = Number.isInteger(id) && id > 0, caps = useBuilderCaps();
  const prof = useQuery({ queryKey: profileKey(id), queryFn: () => profilesRpc.profile(id), enabled: ok });
  if (!ok) return <section className="card" role="alert">This rule does not exist.</section>;
  if (caps.wait) return caps.wait;
  if (prof.isPending) return <Skeleton />;
  if (ruleGone(prof.error) && !prof.data) return <section className="card" role="alert">{RULE_GONE}</section>;
  if (prof.isError && !prof.data) return <ErrorState what="The rule" error={prof.error} retry={() => void prof.refetch()} />;
  if (!prof.data) return <Missing />;
  if (prof.data.kind !== "custom") return <section className="card" role="status">{prof.data.name} is not a rule of your own: its settings are set on its own page.</section>;
  return <Saved key={id} caps={caps.data} p={prof.data} gone={ruleGone(prof.error)} />;
}

function TestCurve({ caps, id, version }: { caps: Capabilities; id: number; version: number }) {
  const c = useTestCurve(caps, id, version);
  return c && <Card title={CURVE_TITLE}><ResultChart series={c} /></Card>;
}

function Saved({ caps, p, gone }: { caps: Capabilities; p: ProfileDetail; /** the server says it was deleted, here or elsewhere: what was read before is not shown as a rule to start */ gone: boolean }) {
  const nav = useNavigate(), wide = useLayout() !== "phone", all = useLists().data, l = useProfileList();
  usePageName(savedPath(p.id), p.name);
  const just = (useLocation().state as { saved?: number } | null)?.saved, [start, setStart] = useState(false), [ask, setAsk] = useState<ProfileDetail["versions"][number] | null>(null);
  useDrafts(); const [left, setLeft] = useState(false);
  const eff = effective(caps, p.settings), lists = asSaved(eff, all ?? [], !!all), words = lines(caps, eff, lists), off = netsOff(caps, eff).length, unused = notUsed(caps, p.settings);
  const mine = l.list.find((x) => x.id === p.id), side = l.besides(p.id), main = p.active_run_id !== null, over = runOver(useRunCtx()?.overview, p.active_run_id);
  const earlier = [...p.versions].sort((a, b) => b.version - a.version), draft = unfinished(caps, p);
  const open = (settings: ProfileDetail["settings"], step: "stocks" | "review", copy: boolean) => nav(openSettings(p, settings, step, copy));
  const versions = (
    <Card title="Earlier versions">
      {earlier.length ? <ul className="bld-versions">{earlier.map((v, i) => (
        <li key={v.version}><Mark d={ICONS.doc} /><span className="bld-words"><b className="num">Version {v.version}{v.version === p.version ? ", now" : ""}</b><span className="muted">{dateWord(v.created_at)}, {clock(v.created_at)} · {versionWords(caps, v.settings, earlier[i + 1]?.settings ?? null, all ?? [])}</span></span>
          {v.version !== p.version && <button type="button" aria-label={`Go back to version ${v.version}`} onClick={() => (draft ? setAsk(v) : open(v.settings, "review", false))}>Go back</button>}</li>))}</ul>
        : <p className="muted">Version {p.version} is the only one.</p>}
    </Card>);
  const remove = <><button type="button" className="danger" disabled={!mine || !!(l.p ? l.why : null) || main || side !== false} onClick={() => { if (mine) { l.open(mine); l.ask(); } }}>Delete rule</button>
    {(main || side) && <p className="muted bld-cap">{main ? "Your main run uses it. You can delete it once that run has ended." : "A side run uses it. Stop that side run first."}</p>}</>;
  if (l.done) return <><Back to={RULES_HOME} label="Rules"><h1 className="page-title">{p.name}</h1></Back><p className="cp-status" role="status">{l.done}</p></>;
  if (gone && !left) setLeft(true); // a read that fails later does not bring it back
  if (gone || left) return <section className="card" role="alert">{RULE_GONE}</section>;
  return (
    <div className="bld bld-page">
      <Back to={RULES_HOME} label="Rules"><h1 className="page-title">{p.name}</h1></Back>
      <SaveLine state={just === p.version ? { kind: "saved", version: just, changed: true } : { kind: "idle" }} tests={hasTest(caps) ? testOn(caps, eff) : undefined} />
      <p className="bld-line bld-state"><span className="muted">{ownRuleNow(main, side, over)} · version {p.version}</span><NetWord off={off} /></p>
      {unused && <p className="bld-note muted">{unused}</p>}
      <div className="bld-acts">
        {!main && <button type="button" className="primary" onClick={() => setStart(true)}><Icon d={ICONS.play} size={18} /> Start on paper</button>}
        <Link className="btn" to={editPath(p.id, draft?.step ?? "stocks")}>{draft ? "Go on editing" : "Edit"}</Link>
        <button type="button" onClick={() => open(p.settings, "stocks", true)}>Copy</button>
      </div>
      <div className="bld-cols">
        <div><PastTest caps={caps} id={p.id} version={p.version} eff={eff} /><TestCurve caps={caps} id={p.id} version={p.version} /><Card title="What this rule does"><StepRows words={words} /></Card></div>
        <div><Would eff={eff} lists={lists} wide={wide} hold />{versions}{remove}</div>
      </div>
      <Sheet open={start} onClose={() => setStart(false)} title="Start on paper"><StartCustom id={p.id} version={p.version} dirty={!!draft} rule={String(eff.rule)} /></Sheet>
      <Sheet open={!!ask} onClose={() => setAsk(null)} title={GO_BACK.title(ask?.version ?? 0)}>
        <p style={{ marginTop: 0 }}>{GO_BACK.text}</p>
        <div className="bld-acts"><button type="button" onClick={() => setAsk(null)}>{GO_BACK.keep}</button><button type="button" className="destructive" onClick={() => { if (ask) open(ask.settings, "review", false); }}>{GO_BACK.go}</button></div>
      </Sheet>
      <Sheet open={!!l.p && l.asking} onClose={l.close} title={DELETE_WORDS.title(p.name)}>
        <p style={{ marginTop: 0 }}>Its past runs and results stay. The rule itself cannot be brought back.</p>
        {l.error && <p className="loss" role="alert">{l.error}</p>}
        <div className="bld-acts"><button type="button" onClick={l.close}>{DELETE_WORDS.keep}</button><button type="button" className="destructive" disabled={l.busy || !!l.why} onClick={l.remove}>{l.busy ? DELETE_WORDS.busy : "Delete rule"}</button></div>
      </Sheet>
    </div>
  );
}
