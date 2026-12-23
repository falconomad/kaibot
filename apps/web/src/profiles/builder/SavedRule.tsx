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
import { usePageName } from "../../components/Shell";
import { Sheet } from "../../components/Sheet";
import { Skeleton } from "../../components/Skeleton";
import { ErrorState } from "../../components/States";
import { clock, dateWord } from "../../lib/fmt";
import { newKey } from "../../lib/intentkey";
import { DELETE_WORDS, useProfileList } from "../useProfileList";
import type { Capabilities, ProfileDetail } from "../custom/contract";
import { Icon } from "../custom/icons";
import { changed, effective, fieldMap, label, netsOff, show } from "../custom/model";
import { PastTest, hasTest, testOn, trialsKey } from "../custom/PastTest";
import { ResultChart } from "../../components/ResultChart";
import { Missing, SaveLine, profileKey } from "../custom/parts";
import { profilesRpc } from "../custom/profilesRpc";
import { StartCustom } from "../custom/StartCustom";
import { useLists } from "../custom/UniversePicker";
import { useLayout } from "../../lib/useLayout";
import { RULES_HOME, draftPath, savedPath, useBuilderCaps } from "./Builder";
import { draftOf, editKey, keepDraft } from "./drafts";
import { NetWord, StepRows, Would } from "./Frame";
import { ICONS, STEPS, lines } from "./model";
import { Card, Mark } from "./Parts";

export function SavedRule() {
  const id = Number(useParams().id), ok = Number.isInteger(id) && id > 0, caps = useBuilderCaps();
  const prof = useQuery({ queryKey: profileKey(id), queryFn: () => profilesRpc.profile(id), enabled: ok });
  if (!ok) return <section className="card" role="alert">This rule does not exist.</section>;
  if (caps.wait) return caps.wait;
  if (prof.isPending) return <Skeleton />;
  if (prof.isError && !prof.data) return <ErrorState what="The rule" error={prof.error} retry={() => void prof.refetch()} />;
  if (!prof.data) return <Missing />;
  if (prof.data.kind !== "custom") return <section className="card" role="status">{prof.data.name} is not a rule of your own: its settings are set on its own page.</section>;
  return <Saved key={id} caps={caps.data} p={prof.data} />;
}

/** "Stop loss 10% to 8%, Take profit off to 25%": what one version changed of the one before it. */
export function versionWords(caps: Capabilities, now: ProfileDetail["settings"], before: ProfileDetail["settings"] | null): string {
  if (!before) return "first save";
  const a = effective(caps, before), b = effective(caps, now), m = fieldMap(caps), keys = changed(caps, a, b);
  const say = keys.slice(0, 2).map((k) => { const f = m.get(k)!; return `${label(f)} ${show(f, a[k])} to ${show(f, b[k])}`; });
  return keys.length ? `${say.join(", ")}${keys.length > 2 ? ` and ${keys.length - 2} more` : ""}` : "the same settings";
}

/** What the test's money did, beside the same amount in the S&P 500: the test's own series, only when it sent one (0120). */
function TestCurve({ caps, id, version }: { caps: Capabilities; id: number; version: number }) {
  const q = useQuery({ queryKey: trialsKey(id), queryFn: () => profilesRpc.trials(id), enabled: hasTest(caps), retry: false });
  const c = q.data?.find((t) => t.version === version)?.result?.curve;
  if (!c || c.length < 3) return null;
  return <Card title="The test, month by month"><ResultChart series={c.map((x) => ({ d: x.date, rule: x.rule, spy: x.spy_same_amount }))} /></Card>;
}

function Saved({ caps, p }: { caps: Capabilities; p: ProfileDetail }) {
  const nav = useNavigate(), wide = useLayout() !== "phone", lists = useLists().data ?? [], l = useProfileList();
  usePageName(savedPath(p.id), p.name);
  const just = (useLocation().state as { saved?: number } | null)?.saved, [start, setStart] = useState(false);
  const eff = effective(caps, p.settings), words = lines(caps, eff, lists), off = netsOff(caps, eff).length;
  const mine = l.list.find((x) => x.id === p.id), side = l.sides.some((s) => s.status === "active" && s.profile.id === p.id), main = p.active_run_id !== null;
  const earlier = [...p.versions].sort((a, b) => b.version - a.version), draft = draftOf(editKey(p.id));
  const open = (settings: ProfileDetail["settings"], step: "stocks" | "review", copy: boolean) => {
    const key = copy ? newKey() : editKey(p.id);
    keepDraft({ key, id: copy ? null : p.id, base: copy ? null : p.version, name: copy ? `${p.name} copy`.slice(0, 40) : p.name, settings, step, seen: STEPS.length });
    nav(copy ? draftPath(key, step) : `${savedPath(p.id)}/edit?s=${step}`);
  };
  const versions = (
    <Card title="Earlier versions">
      {earlier.length ? <ul className="bld-versions">{earlier.map((v, i) => (
        <li key={v.version}><Mark d={ICONS.doc} /><span className="bld-words"><b className="num">Version {v.version}{v.version === p.version ? ", now" : ""}</b><span className="muted">{dateWord(v.created_at)}, {clock(v.created_at)} · {versionWords(caps, v.settings, earlier[i + 1]?.settings ?? null)}</span></span>
          {v.version !== p.version && <button type="button" aria-label={`Go back to version ${v.version}`} onClick={() => open(v.settings, "review", false)}>Go back</button>}</li>))}</ul>
        : <p className="muted">Version {p.version} is the only one.</p>}
    </Card>);
  const remove = <><button type="button" className="danger" disabled={!mine || !!(l.p ? l.why : null) || main || side} onClick={() => { if (mine) { l.open(mine); l.ask(); } }}>Delete rule</button>
    {(main || side) && <p className="muted bld-cap">{main ? "Your main run uses it. You can delete it once that run has ended." : "A side run uses it. Stop that side run first."}</p>}</>;
  if (l.done) return <><Back to={RULES_HOME} label="Rules"><h1 className="page-title">{p.name}</h1></Back><p className="cp-status" role="status">{l.done}</p></>;
  return (
    <div className="bld bld-page">
      <Back to={RULES_HOME} label="Rules"><h1 className="page-title">{p.name}</h1></Back>
      <SaveLine state={just ? { kind: "saved", version: just, changed: true } : { kind: "idle" }} tests={hasTest(caps) ? testOn(caps, eff) : undefined} />
      <p className="bld-line bld-state"><span className="muted">{main ? "Running on paper" : side ? "On paper beside the main run" : "Not started"} · version {p.version}</span><NetWord off={off} /></p>
      <div className="bld-acts">
        {!main && <button type="button" className="primary" onClick={() => setStart(true)}><Icon d={ICONS.play} size={18} /> Start on paper</button>}
        <Link className="btn" to={`${savedPath(p.id)}/edit`}>{draft ? "Go on editing" : "Edit"}</Link>
        <button type="button" onClick={() => open(p.settings, "stocks", true)}>Copy</button>
      </div>
      <div className="bld-cols">
        <div><PastTest caps={caps} id={p.id} version={p.version} /><TestCurve caps={caps} id={p.id} version={p.version} /><Card title="What this rule does"><StepRows words={words} /></Card></div>
        <div><Would eff={eff} lists={lists} wide={wide} title="Could hold" />{versions}{remove}</div>
      </div>
      <Sheet open={start} onClose={() => setStart(false)} title="Start on paper"><StartCustom id={p.id} version={p.version} dirty={false} /></Sheet>
      <Sheet open={!!l.p && l.asking} onClose={l.close} title={DELETE_WORDS.title(p.name)}>
        <p style={{ marginTop: 0 }}>Its past runs and results stay. The rule itself cannot be brought back.</p>
        {l.error && <p className="loss" role="alert">{l.error}</p>}
        <div className="bld-acts"><button type="button" onClick={l.close}>{DELETE_WORDS.keep}</button><button type="button" className="destructive" disabled={l.busy || !!l.why} onClick={l.remove}>{l.busy ? DELETE_WORDS.busy : "Delete rule"}</button></div>
      </Sheet>
    </div>
  );
}
