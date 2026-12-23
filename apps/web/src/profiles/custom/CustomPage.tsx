// The Custom profile (#1913, decision 31, profiles_v1.md 3.5, 3.6, 3.9; the owner-approved prototype of 22 Dec 2026):
// a six-step wizard (/profiles/custom) and the dashboard of a saved profile (/profiles/custom/:id). Its own lazy chunk
// with its own stylesheet (size budget). Every control comes from kb_profile_capabilities: a setting the engine does not
// read yet is greyed with "arrives with the next kaibo release". Every value starts at Kaibo default's, so every net
// starts on and Next is always allowed; the daily loss cap at the level's own figure.
import "../profiles.css";
import "./custom.css";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useState, type ReactNode } from "react";
import { useLocation, useParams } from "react-router-dom";
import { Sheet } from "../../components/Sheet";
import { ErrorState } from "../../components/States";
import { Skeleton } from "../../components/Skeleton";
import { useLayout } from "../../lib/useLayout";
import type { Capabilities, ProfileDetail, SaveResult, Settings } from "./contract";
import { SectionHead } from "../../components/Cards";
import { RunBadge } from "../Badge";
import { KIND_ICON } from "../colour";
import { GROUP_ICON } from "../NetRows";
import { NetList } from "./NetList";
import { changesWord, netsWord } from "./netlist";
import { AlwaysOnList, Chip, Count, GroupRows, NetChip, type RowCtx } from "./controls";
import { GROUPS, changed, effective, summary, type GroupId } from "./model";
import { PastTest, PastTestSwitch } from "./PastTest";
import { TEST_KEY, hasTest, testOn, trialsKey } from "./usePastTest";
import { StartCustom } from "./StartCustom";
import { TypedConfirm } from "./TypedConfirm";
import { WIZ, saveLabel, tally } from "./wizardwords";
import { profilesRpc } from "./profilesRpc";
import { NO_ANSWER_SAVE, useCustom, type SaveState } from "./useCustom";
import { Missing, NetsOff, SaveLine, Universe } from "./parts";
import { testedWords, profileKey, universeLive, useCaps } from "./useCaps";

const LOCK = "M6 11 H18 V20 H6 Z M8.5 11 V8 A3.5 3.5 0 0 1 15.5 8 V11";
const LIST = "M9 6 H20 M9 12 H20 M9 18 H20 M4.5 6 H5 M4.5 12 H5 M4.5 18 H5";
/** A group's chip (COLOURS.md 3c, the bolder pass): the group's icon in its own hue (custom.css .cp-g-<group>); Safety
 *  nets as the net-state shield; Always on as a green lock. */
function GroupChip({ id, netsOn }: { id: GroupId | "always"; netsOn: boolean }) {
  if (id === "nets") return <NetChip on={netsOn} />;
  if (id === "always") return <span className="pf-net"><Chip d={LOCK} /></span>;
  return <span className="cp-g"><Chip d={GROUP_ICON[id]} /></span>;
}
/** The group's hue class on its whole card (chip, sliders); Safety nets turn amber when one is off (COLOURS.md 3c). */
const hueOf = (id: GroupId | "always", nOff: number) => `cp-g-${id}${id === "nets" && nOff ? " cp-g-warn" : ""}`;

export { CustomWizard } from "./Wizard";

// ------------------------------------------------------------------------------------------------ the dashboard

export function CustomDashboard() {
  const { id: raw } = useParams();
  const id = Number(raw);
  const caps = useCaps();
  const prof = useQuery({ queryKey: profileKey(id), queryFn: () => profilesRpc.profile(id), enabled: Number.isInteger(id) && id > 0 });
  if (!Number.isInteger(id) || id <= 0) return <section className="card" role="alert">This profile does not exist.</section>;
  if (caps.isPending || prof.isPending) return <Skeleton />;
  // a read that fails again keeps what is on the screen: an unsaved draft would go with it
  if (caps.isError && !caps.data) return <ErrorState what="The profile settings" error={caps.error} retry={() => void caps.refetch()} />;
  if (prof.isError && !prof.data) return <ErrorState what="The profile" error={prof.error} retry={() => void prof.refetch()} />;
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
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const [sel, setSel] = useState<string>("nets");
  const [sheet, setSheet] = useState(false);
  const onSaved = (r: SaveResult) => {
    if (r.saved || r.version > saved.version) setSaved({ settings: r.settings, version: r.version, at: r.updated_at });
    c.reset(r.settings);
    setSheet(false);
    qc.setQueryData(profileKey(r.id), (old: ProfileDetail | undefined) => ({ ...(old ?? p), ...r }));
    void qc.invalidateQueries({ queryKey: ["profiles"], refetchType: "none" });
    void qc.invalidateQueries({ queryKey: trialsKey(r.id) });
  };
  const c = useCustom(caps, p.settings, { id: p.id, name: p.name, baseVersion: saved.version, onSaved });
  // W10-2: the profile was read again and is newer than this page's: a save whose answer was lost, or one made elsewhere. It is
  // taken over when nothing here is lost by it: the draft is what was stored, or was not touched. Else the server's KB409 says so.
  if (p.version > saved.version && c.state.kind !== "saving") {
    const same = (a: Settings, b: Settings) => changed(caps, effective(caps, a), effective(caps, b)).length === 0;
    const stored = same(c.draft, p.settings);
    if (stored && c.state.kind === "refused") c.arrived(p.version);
    if (stored || same(c.draft, saved.settings)) { setSaved({ settings: p.settings, version: p.version, at: p.updated_at }); c.reset(p.settings); }
  }
  const base = effective(caps, saved.settings);
  const busy = c.state.kind === "saving";
  const [uni, setUni] = useState(false);
  const ctx: RowCtx = { caps, eff: c.eff, base, busy, errors: c.errors, set: c.set, invalid: c.invalid,
    openUniverse: universeLive(caps) ? () => setUni(true) : undefined };
  const nChanged = changed(caps, base, c.eff).length;
  const nOff = c.off.length;
  const tests = testOn(caps, c.eff);
  const count = tally(nChanged, nOff);
  const next = saved.version + 1;
  const justSaved = (loc.state as { saved?: number } | null)?.saved;
  const firstLine: SaveState = c.state.kind === "idle" && justSaved ? { kind: "saved", version: justSaved, changed: true } : c.state;

  // no answer to a save: read the profile again, so the page knows whether it is stored
  const lost = c.state.kind === "refused" && c.state.text === NO_ANSWER_SAVE;
  useEffect(() => { if (lost) void qc.invalidateQueries({ queryKey: profileKey(p.id) }); }, [lost, qc, p.id]);

  // A refused setting (or, with none named, the reason) scrolls into view (profiles_v1.md section 4: "Refused by the server").
  useEffect(() => {
    if (c.state.kind !== "refused") return;
    setSheet(false); // the phone's review sheet would cover the reason
    if (!c.state.key) { requestAnimationFrame(() => document.querySelector(".cp-dash > .cp-err")?.scrollIntoView?.({ block: "center" })); return; }
    const g = GROUPS.find((x) => x.keys.includes((c.state as { key: string }).key));
    if (g) { setOpen((o) => ({ ...o, [g.id]: true })); setSel(g.id); }
    requestAnimationFrame(() => document.querySelector(`[data-key="${(c.state as { key: string }).key}"]`)?.scrollIntoView?.({ block: "center" }));
  }, [c.state]);

  const saveBtn = (
    <button type="button" className="primary cp-save" disabled={busy || c.blocked} onClick={c.save}>
      {saveLabel(next, tests, busy)}
    </button>
  );
  // just saved, the start comes first (the wizard's last step); on a later visit it stands after the settings
  const fresh = !!justSaved || c.state.kind === "saved";
  const start = p.active_run_id === null ? <StartCustom id={p.id} version={saved.version} dirty={nChanged > 0} /> : null;
  const summaryCard = (
    <>
      <h2 className="cp-hdr"><Chip d={LIST} />{WIZ.does}</h2>
      <p className="muted">{summary(caps, c.eff)}</p>
      <NetsOff c={c} />
      <span className={`cp-tally num${nOff ? " warn" : ""}`}>{count}</span>
      <span className="muted cp-sent num">Version {saved.version} · saved {fmtDay(saved.at)}</span>
      {hasTest(caps) && <PastTestSwitch on={tests} busy={busy} onChange={(v) => c.set(TEST_KEY, v)} />}
      {saveBtn}
      {c.blocked && <p className="cp-err" role="alert">{WIZ.fix}.</p>}
      <p className="muted cp-sent">{testedWords(tests)}</p>
    </>
  );

  return (
    <div className={`cp-page cp-dash pf-k-custom${wide ? " is-wide" : ""}`}>
      <div className="cp-dash-head">
        <h1 className="page-title">{p.name}</h1>
        <span className="pf-kind"><svg width="13" height="13" viewBox="0 0 24 24" aria-hidden="true"><path d={KIND_ICON.custom} /></svg>Custom</span>
        <span className="cp-plain">Paper only</span>
        {nOff > 0 && <RunBadge kind="nets" count={nOff} />}
      </div>
      <SaveLine state={firstLine} tests={hasTest(caps) ? testOn(caps, base) : undefined} />
      <div className="cp-after">
        {fresh && start}
        <PastTest caps={caps} id={p.id} version={saved.version} />
      </div>

      {wide ? (
        <div className="cp-cols">
          <nav aria-label="Groups" className="cp-rail">
            {GROUPS.map((g) => (
              <button key={g.id} type="button" className={hueOf(g.id, nOff)} aria-current={sel === g.id ? "true" : undefined} onClick={() => setSel(g.id)}>
                <GroupChip id={g.id} netsOn={!nOff} /><span className="cp-rail-t"><b>{g.title}</b><Count caps={caps} g={g} eff={c.eff} /></span>
              </button>
            ))}
            <button type="button" className={hueOf("always", 0)} aria-current={sel === "always" ? "true" : undefined} onClick={() => setSel("always")}>
              <GroupChip id="always" netsOn /><span className="cp-rail-t"><b>Always on</b><span className="cp-count">{caps.always_on.length} locked</span></span>
            </button>
          </nav>
          <section className={`card cp-mid ${hueOf(sel as GroupId | "always", nOff)}`} aria-label={GROUPS.find((g) => g.id === sel)?.title ?? "Always on"}>
            {sel === "always"
              ? <><h2>Always on</h2><AlwaysOnList items={caps.always_on} /></>
              : GROUPS.filter((g) => g.id === sel).map((g) => <div key={g.id}><h2>{g.title}</h2><GroupRows g={g} ctx={ctx} /></div>)}
          </section>
          <aside className="card cp-sum" aria-label="Summary">{summaryCard}</aside>
        </div>
      ) : (
        <>
          <ul className="lc cp-accs" aria-label="Settings">
            {GROUPS.filter((g) => g.id !== "nets").map((g) => <Acc key={g.id} hue={hueOf(g.id, nOff)} chip={<GroupChip id={g.id} netsOn={!nOff} />} title={g.title} hint={<Count caps={caps} g={g} eff={c.eff} />} open={!!open[g.id]}
              onToggle={() => setOpen((o) => ({ ...o, [g.id]: !o[g.id] }))}><GroupRows g={g} ctx={ctx} /></Acc>)}
          </ul>
          <SectionHead count={netCount(caps, c.eff)}>Safety nets</SectionHead>
          <NetList ctx={ctx} />
          <ul className="lc cp-accs" aria-label="Always on">
            <Acc hue={hueOf("always", 0)} chip={<GroupChip id="always" netsOn />} title="Always on" hint={<span className="cp-count">{caps.always_on.length} locked</span>} open={!!open.always}
              onToggle={() => setOpen((o) => ({ ...o, always: !o.always }))}><AlwaysOnList items={caps.always_on} /></Acc>
          </ul>
          <div className="cp-bar">
            <span className="cp-bar-t num"><b>{changesWord(nChanged)}</b><span className={nOff ? "warn-text" : undefined}>{netsWord(nOff)}</span></span>
            <button type="button" className="primary" onClick={() => setSheet(true)}>{WIZ.review}</button>
          </div>
          <Sheet open={sheet && c.state.kind !== "confirm"} onClose={() => setSheet(false)} title={WIZ.review}>
            <div className="cp-sheetsum">{summaryCard}</div>
          </Sheet>
        </>
      )}
      <Universe c={c} caps={caps} open={uni} onClose={() => setUni(false)} />
      {!fresh && start && <div className="cp-after">{start}</div>}
      <TypedConfirm open={c.state.kind === "confirm" || (busy && nOff > 0)} nets={c.offFields} busy={busy}
        onConfirm={c.confirm} onKeep={c.keepOn} onClose={c.cancel} />
    </div>
  );
}

const netCount = (caps: Capabilities, eff: Settings) => <Count caps={caps} g={GROUPS.find((g) => g.id === "nets")!} eff={eff} />;

/** A group on the phone: a row with aria-expanded and aria-controls over its settings (profiles_v1.md section 6). */
function Acc({ hue, chip, title, hint, open, onToggle, children }: { hue: string; chip: ReactNode; title: string; hint: ReactNode; open: boolean; onToggle: () => void; children: ReactNode }) {
  const id = useId();
  return (
    <li className={`cp-acc ${hue}`}>
      <h2 className="cp-acc-h">
        <button type="button" className="lc-row" aria-expanded={open} aria-controls={id} onClick={onToggle}>
          {chip}<span className="lc-words"><b className="cp-acc-t">{title}</b>{" "}{hint}</span>
          <svg className="lc-ic lc-chev cp-chev" width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5 L16 12 L9 19" /></svg>
        </button>
      </h2>
      <div id={id} className="cp-acc-body" hidden={!open}>{open ? children : null}</div>
    </li>
  );
}
