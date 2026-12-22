// R4 New rule (the five fields of decision 25) and R5 Freeze and test (#1341; audit5 6.7).
// - Five fields from a fixed grammar, the locked panel "kaibo sets these", the required "Why should this work?" line
//   and the live "Your rule in words". There is NO field for price, size, stop or exit, NO Run button and NO number
//   about the future on this screen (no estimated return, no trade count): a draft costs nothing and shows nothing.
// - Desktop: the field cards on the left, the read-back on the right. Phone: one field per step, the read-back last.
// - Drafts save by themselves (the server's storage when it is there, else this device, said so).
// - Freezing is the server's: it writes the written test plan, spends one test of the month's three and makes the
//   rule read-only. The sheet reads the rule back and asks for two ticks first.
// - R9 "Describe an idea" (#1457, decision 25 point 7): the drafter's sheet (lazy) fills the fields as a draft; each
//   filled field carries a "suggested" tag until the owner changes it. A drafted rule may be frozen only once the server
//   has written into its test plan that the drafter was used (kb_rule_draft_link). The drafter adds no Run button and no
//   figure, and it has no way to set price, size, stop or exit: the card has no field for them.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Suspense, lazy, useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useRunCtx } from "../components/Shell";
import { Sheet } from "../components/Sheet";
import { RuleTrack } from "../components/RuleTrack";
import { RadioGroup } from "../components/ConfigControls";
import { ListCheck, ListPicker, listHref, useListCheck, useSavedList } from "../components/RuleListPick";
import { ThemeLists } from "../components/ThemePick";
import { savedSymbols } from "../lib/tickers";
import { freeze, freezeError, getRule, library, retire, saveDraft, type Library } from "../lib/rulesApi";
import { rulesRpc } from "../lib/rulesRpc";
import { applyDraft, keyOfEdit, type Draft, type DraftKey } from "../lib/ruleDraft";
import { TEMPLATE_KEYS, type Template } from "../lib/ruleTemplates";
import { TEMPLATES_NOTE, TemplateCards } from "../components/RuleTemplates";
import {
  DEFAULT_FIELDS, ENTER_MIN, KEEP_FACTOR, LIST_MIN, LOCKED_WHY, SIGNALS_MAX, TWO_SIGNALS, copyName, editable, fitToList, holdsMax, holdsWords, NAME_MAX, SIGNALS, STAY_MAX,
  WHY_MAX, autoName, budgetLine, freezeBlocker, lockedRows, readBack, ruleFrom, sentence, toggleSignal, withEnter, withStay,
  nyDay, type Budget, type RuleFields, type StoredRule,
} from "../lib/rules";
import { oneLine, plainLineWords } from "../lib/plainLine";
import { SignalPic } from "../components/SignalPic";
import { HueIcon } from "../components/HueIcon";
import { Tick } from "../components/GroupCard";
import { BuilderPin } from "../components/builder/BuilderPin";
import { STEP_LOOK } from "../components/builder/fields";
import { StockWall } from "../components/builder/StockWall";
import { RankGrid } from "../components/builder/RankGrid";
import { MonthCard, WeekStrip } from "../components/builder/WhenPics";
import { MarketScene } from "../components/builder/MarketScene";
import "../components/builder/builder.css";
import { DualRange } from "../components/DualRange";
import "../components/hues.css";
import { serverNow } from "../lib/serverclock";
import { NAME } from "../brand/brand";
import { RULES, ruleHref } from "./Rules";

const PHONE = "(max-width: 760px)";
function usePhone(): boolean {
  // one MediaQueryList for the component's life, read again on subscribe, so no change between renders is missed
  const [q] = useState(() => (typeof window !== "undefined" && typeof window.matchMedia === "function" ? window.matchMedia(PHONE) : null));
  const [m, setM] = useState(q?.matches ?? false);
  useEffect(() => {
    if (!q) return;
    const on = () => setM(q.matches);
    on();
    q.addEventListener?.("change", on);
    return () => q.removeEventListener?.("change", on);
  }, [q]);
  return m;
}

const DescribeIdea = lazy(() => import("../components/DescribeIdea"));
// C7-9 (#1617): after a draft, "Change something…" sends the card and the change to the same drafter (same chunk)
const ChangeIdea = lazy(() => import("../components/DescribeIdea").then((m) => ({ default: m.ChangeIdea })));
// B7-2 (#1619): "What it would pick today" loads on demand, beside the rule in words
const RulePreview = lazy(() => import("../components/RulePreview"));
const RankStrip = lazy(() => import("../components/RulePreview").then((m) => ({ default: m.RankStrip })));

/** Whether the drafter's use is in the saved rule's test plan yet (R9). */
type Link_ = { kind: "none" } | { kind: "pending"; loggedId: string } | { kind: "linked" } | { kind: "off"; loggedId: string } | { kind: "error"; loggedId: string };

type Save = { kind: "idle" } | { kind: "saving" } | { kind: "saved"; at: number; local: boolean } | { kind: "error"; text: string };
/** B7-18 (#1677): a save's time in the viewer's own clock only (New York time has no use for a save). */
export const saveClock = (at: number | Date) =>
  new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(new Date(at));

/** W6-27 (#1599): the drafter's log id waiting to be written into a draft's test plan, kept with the draft on this
 *  device (by rule id), so leaving and opening the draft again retries the link instead of forgetting it. */
const PENDING = "kb.rules.drafterPending.v1";
function pendingOf(ruleId: string | null): string | null {
  if (!ruleId) return null;
  try { const m = JSON.parse(localStorage.getItem(PENDING) ?? "{}") as Record<string, unknown>; const v = m[ruleId]; return typeof v === "string" && v ? v : null; }
  catch { return null; }
}
function setPending(ruleId: string, loggedId: string | null) {
  try {
    const m = JSON.parse(localStorage.getItem(PENDING) ?? "{}") as Record<string, string>;
    if (loggedId) m[ruleId] = loggedId; else delete m[ruleId];
    localStorage.setItem(PENDING, JSON.stringify(m));
  } catch { /* private mode: the page still blocks the lock while the link is pending */ }
}
export const drafterPending = { of: pendingOf, set: setPending };
/** The read-back's five lines, in order, as the drafter's keys (for the "suggested" marks on the summary). */
const KEYS: DraftKey[] = ["universe", "signals", "holds", "cadence", "filter"];
const STEPS = ["Picks from", "Looks for", "Holds", "Decides", "Stays out when", "Why, and your rule in words"] as const;

export function RuleBuilder({ rule, draft = null, template = null, startList = null }: { rule: StoredRule | null; draft?: Draft | null; template?: Template | null;
  startList?: string | null }) {
  const { run } = useRunCtx();
  const nav = useNavigate();
  const qc = useQueryClient();
  const phone = usePhone();
  const lib = useQuery({ queryKey: ["rules"], queryFn: library, staleTime: 30_000 });
  const [fields, setFields] = useState<RuleFields>(() => (draft ? applyDraft(rule?.fields ?? DEFAULT_FIELDS, draft) : template ? template.fields
    : rule?.fields ?? (startList ? { ...DEFAULT_FIELDS, universe: "list", list: startList, listId: null } : DEFAULT_FIELDS)));
  const [name, setName] = useState(draft?.name ?? template?.title ?? rule?.name ?? "");
  const [why, setWhy] = useState(draft?.why ?? rule?.why ?? "");
  // R9: the fields the drafter filled (tagged "suggested" until changed), the owner's words, and the plan link
  const [suggested, setSuggested] = useState<DraftKey[]>(draft?.suggested ?? (template ? TEMPLATE_KEYS : []));
  // C7-2 (#1611): the example this draft started from (its name), and the sheet of examples
  const [from, setFrom] = useState<string | null>(template?.title ?? null);
  const [starters, setStarters] = useState(false);
  const [drafted, setDrafted] = useState<string | null>(draft?.text ?? null);
  const [link, setLink] = useState<Link_>(() => {
    const lid = draft?.loggedId ?? pendingOf(rule?.id ?? null);
    return lid ? { kind: "pending", loggedId: lid } : { kind: "none" };
  });
  const [describe, setDescribe] = useState(false);
  const prevFields = useRef(fields);
  useEffect(() => {
    const ks = keyOfEdit(prevFields.current, fields);
    prevFields.current = fields;
    if (ks.length) setSuggested((s) => s.filter((k) => !ks.includes(k)));
  }, [fields]);
  const sug = (k: DraftKey) => suggested.includes(k);
  // N7-10 (#1609): the phone step is in the address (?step=2), so the back swipe goes one step back and a reload keeps
  // the place. A saved rule adds a history entry per step; a rule not yet saved (/rule/rules/new) replaces it, because
  // its first save moves it to its own address and the earlier entries would open an empty new rule.
  const [params, setParams] = useSearchParams();
  const want = Number(params.get("step"));
  const search = useRef("");
  search.current = params.toString();
  // B7-13 (#1630): on a phone a drafted rule opens on the summary (the last step), not on step 1 of 6
  const openOnSummary = useRef(Boolean(draft && phone));
  const step = Number.isInteger(want) && want >= 1 && want <= STEPS.length ? want - 1 : openOnSummary.current ? STEPS.length - 1 : 0;
  const setStep = (to: number | ((s: number) => number)) => {
    openOnSummary.current = false;
    const n = Math.min(STEPS.length - 1, Math.max(0, typeof to === "function" ? to(step) : to));
    if (n === step) return;
    setParams((p) => { const q = new URLSearchParams(p); if (n === 0) q.delete("step"); else q.set("step", String(n + 1)); return q; },
      { replace: id.current === null, preventScrollReset: true });
  };
  // B7-3 (#1620): on a phone each step opens at its top, under the sticky header, with its heading focused
  const phoneRef = useRef<HTMLDivElement>(null);
  const stepHead = useRef<HTMLParagraphElement>(null);
  const stepMoved = useRef(false);
  useEffect(() => {
    if (!stepMoved.current) { stepMoved.current = true; return; }
    const el = phoneRef.current;
    if (!el) return;
    const cover = Math.max(0, ...[...document.querySelectorAll("header.top, .haltbar-wrap")].map((e) => e.getBoundingClientRect().bottom));
    try { window.scrollTo({ top: Math.max(0, el.getBoundingClientRect().top + window.scrollY - cover - 8) }); } catch { /* no layout (tests) */ }
    stepHead.current?.focus({ preventScroll: true });
  }, [step]);
  // #1943: which way the step's content slides in
  const slide = useRef({ step, way: "" });
  if (slide.current.step !== step) slide.current = { step, way: step < slide.current.step ? " back" : " fwd" };
  const done = [fields.universe === "sp500" || !!fields.list, fields.signals.length > 0, true, true, true, !!why.trim()];
  const [save, setSave] = useState<Save>({ kind: "idle" });
  const [sheet, setSheet] = useState(false);
  const [aboutLock, setAboutLock] = useState(false);
  const [discard, setDiscard] = useState(false);
  const id = useRef<string | null>(rule?.id ?? null);
  // the last answer of a save: its plan hash is what a freeze must quote (0073), its plan text what R5 reads back
  const [saved, setSaved] = useState<StoredRule | null>(rule);
  const dirty = useRef(false);
  // W6-22 (#1584): one save at a time. A change made while a save is in flight waits behind it (only the latest one),
  // so a new rule never gets two drafts and an older save can never land after a newer one. `onServer` is what the
  // server's last answer was for; the freeze needs it to be exactly what is on screen.
  const inFlight = useRef(false);
  const queued = useRef<{ fields: RuleFields; name: string; why: string; gen: number } | null>(null);
  const edits = useRef(0);
  const onServer = useRef<{ fields: RuleFields; name: string; why: string } | null>(rule ? { fields: rule.fields, name: rule.name, why: rule.why } : null);
  const list = useSavedList(fields.universe === "list" ? fields.list : null);
  const check = useListCheck(fields.universe === "list" ? list : null);
  // B7-4 (#1621): a list needs at least as many stocks as the rule holds (the server's rule). When the chosen list is
  // smaller than "Buys from the top", that number comes down to the list's size at once, and the screen says so here,
  // not at the end.
  const listSize = fields.universe === "list" && list ? savedSymbols(list).length : null;
  const [fitted, setFitted] = useState<{ list: string; from: number; to: number } | null>(null);
  useEffect(() => {
    if (listSize === null || !list) return;
    const next = fitToList(fields, listSize);
    if (next === fields) return;
    setFitted({ list: list.name, from: fields.enterN, to: next.enterN });
    edit(() => setFields(next));
  }, [listSize, list?.name, fields.enterN]); // eslint-disable-line react-hooks/exhaustive-deps
  const maxN = holdsMax(listSize);
  const listNote = listSize === null || !list ? null
    : listSize < LIST_MIN ? `Your list “${list.name}” has ${listSize} stock${listSize === 1 ? "" : "s"}. A rule holds at least ${LIST_MIN}, so add stocks to it in My lists.`
    : `Your list “${list.name}” has ${listSize} stocks, so the rule can hold at most ${maxN}.`;
  const fittedNote = fitted && list && fitted.list === list.name ? ` “Buys from the top” went from ${fitted.from} to ${fitted.to} to fit it.` : "";
  const level = run.level ?? "balanced";
  // Field 1 offers three choices; a theme is saved as one of the owner's lists, so the stored universe stays sp500 | list.
  const [pick, setPick] = useState<"sp500" | "theme" | "list">(fields.universe);
  const [fromTheme, setFromTheme] = useState<string | null>(null);
  // the themes picked in field 1, kept here: on a phone "Next" unmounts field 1, and crossing 760 px swaps the layout
  const themeKeys = useState<string[]>([]);
  // a list chosen or saved before the library knew it: fill in its id once the library has it (0073 stores list_id)
  useEffect(() => {
    if (fields.universe !== "list" || !fields.list || fields.listId !== null) return;
    const id = lib.data?.lists.find((l) => l.name === fields.list)?.id;
    if (id !== undefined) edit(() => setFields((f) => (f.list === fields.list && f.listId === null ? { ...f, listId: id } : f)));
  }, [lib.data, fields.universe, fields.list, fields.listId]); // eslint-disable-line react-hooks/exhaustive-deps

  const edit = (fn: () => void) => { dirty.current = true; edits.current += 1; fn(); };
  // a draft from R3 (the address's state) is new to the storage: save it at once, like any change
  useEffect(() => { if (draft || template) dirty.current = true; }, []); // eslint-disable-line react-hooks/exhaustive-deps
  // R9 / W6-27: tie the drafter's log row to the saved rule; remembered on the device until the server has it
  const tryLink = async (ruleId: string, lid: string) => {
    setPending(ruleId, lid);
    try {
      const raw = await rulesRpc.linkDraft(ruleId, lid);
      const after = raw === null ? null : ruleFrom(raw);
      if (raw === null) setLink({ kind: "off", loggedId: lid });
      else { if (after) setSaved(after); setLink({ kind: "linked" }); setPending(ruleId, null); }
    } catch { setLink({ kind: "error", loggedId: lid }); }
  };
  // a draft opened again with a link still owed: try it at once (W6-27)
  useEffect(() => {
    if (rule && !rule.local && !draft && link.kind === "pending") void tryLink(rule.id, link.loggedId);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  // B7-17 (#1677): a save updates the cached library in place; the library is asked again once, on leaving
  const putInLibrary = (got: StoredRule) => qc.setQueryData<Library>(["rules"], (l) => (l ? { ...l, rules: [...l.rules.filter((x) => x.id !== got.id), got] } : l));
  useEffect(() => () => { void qc.invalidateQueries({ queryKey: ["rules"] }); }, [qc]);
  const takeDraft = (d: Draft) => {
    const next = applyDraft(fields, d);
    prevFields.current = next;
    edit(() => {
      setFields(next);
      if (d.name) setName(d.name);
      if (d.why) setWhy(d.why);
    });
    setSuggested(d.suggested);
    setDrafted(d.text);
    if (d.loggedId) { setLink({ kind: "pending", loggedId: d.loggedId }); if (id.current) setPending(id.current, d.loggedId); }
    setFrom(null);
    if (phone) setStep(5); // B7-13: the answer opens the summary
  };
  const takeTemplate = (t: Template) => {
    prevFields.current = t.fields;
    edit(() => { setFields(t.fields); setName(t.title); });
    setSuggested(TEMPLATE_KEYS);
    setFrom(t.title);
    setDrafted(null);
    setStarters(false);
  };
  // Saves by itself, 0.8 s after the last change.
  useEffect(() => {
    if (!dirty.current) return;
    // the server takes a list only by its id (0073): wait until the chosen list's id is known, then save
    if (lib.data?.storage && fields.universe === "list" && fields.listId === null) return;
    // B7-12 (#1629): a new rule is stored only once it says what it looks for (a look and one tap leave nothing behind)
    if (!id.current && !fields.signals.length) return;
    // X7-1 (#1671): a name or why the server refuses (0096) is said here and not sent
    const plain = plainLineWords("“Why should this work?”", why) ?? plainLineWords("The name", name.trim());
    if (plain) { setSave({ kind: "error", text: plain.replace(/\.$/, "") }); return; }
    const t = setTimeout(() => {
      queued.current = { fields, name, why, gen: edits.current };
      void saveQueued();
    }, 800);
    return () => clearTimeout(t);
  }, [fields, name, why]); // eslint-disable-line react-hooks/exhaustive-deps
  // the drafter's link as it is now (a save loop that waited sees the latest one)
  const linkNow = useRef(link);
  linkNow.current = link;
  const saveQueued = async () => {
    if (inFlight.current) return; // the save in flight picks up the queued change when it ends
    inFlight.current = true;
    try {
      for (let snap = queued.current; snap; snap = queued.current) {
        queued.current = null;
        setSave({ kind: "saving" });
        try {
          const got = await saveDraft(id.current, snap.name.trim() || autoName(snap.fields), snap.fields, snap.why);
          const fresh = id.current !== got.id;
          id.current = got.id;
          setSaved(got);
          onServer.current = { fields: snap.fields, name: snap.name, why: snap.why };
          if (edits.current === snap.gen && !queued.current) dirty.current = false;
          // R9: write the drafter's use into the saved rule's test plan (its plan text and hash change with it)
          const lk = linkNow.current;
          const lid = lk.kind === "pending" || lk.kind === "error" || lk.kind === "off" ? lk.loggedId : null;
          if (lid && !got.local) await tryLink(got.id, lid);
          setSave({ kind: "saved", at: Date.now(), local: got.local === true });
          putInLibrary(got);
          // the address follows the first save; the same builder stays mounted (no reload, no focus lost while typing)
          if (fresh) { qc.setQueryData(["rule", got.id], got); nav({ pathname: ruleHref(got.id), search: search.current ? `?${search.current}` : "" }, { replace: true, state: { born: true } }); }
        } catch (e) {
          setSave({ kind: "error", text: e instanceof Error ? e.message : String(e) });
          // a change queued behind a failed save is still tried; with none, the next change tries again
        }
      }
    } finally { inFlight.current = false; }
  };

  const storage = lib.data?.storage ?? false;
  // the builder's own check first (it is live), then the server's verdict on the saved draft, then a save in flight
  const blocker = freezeBlocker(fields, why, fields.universe === "list" ? check.info : null, lib.data?.budget ?? null, storage, name)
    ?? (saved && !saved.local && saved.canFreeze === false ? saved.blockedBy[0] ?? "The server does not allow freezing this draft yet." : null)
    ?? (save.kind === "saving" || dirty.current || inFlight.current ? "Saving your last change…" : null)
    // W6-22: the server's last answer must be for exactly the rule on screen, or the freeze would lock another version
    ?? (storage && (!onServer.current || onServer.current.fields !== fields || onServer.current.name !== name || onServer.current.why !== why)
      ? "Saving your last change…" : null)
    ?? (!saved?.planSha && storage ? "Waiting for the written test plan from the server…" : null)
    ?? (link.kind === "pending" ? "Writing into the test plan that the drafter was used…"
      : link.kind === "off" ? "The written test plan must say the drafter was used, and the server cannot record that yet. Your draft is kept."
      : link.kind === "error" ? "Couldn't write into the test plan that the drafter was used. It is tried again with your next change, or when you open this draft again."
      : null);
  const menu = lib.data?.menu ?? SIGNALS;
  const [sigFull, setSigFull] = useState(false);
  const words = readBack(fields, check.info);

  const cards: ReactNode[] = [
    <Field key="u" n={1} hue="from" tag={sug("universe")} title="Picks from" hint="Which stocks the rule may buy. Nothing is bought until the rule passes its test and you confirm it.">
      <RadioGroup label="Picks from" className="rules-choices three" optClass="rules-choice" value={pick}
        onChange={(v) => {
          setPick(v); setFromTheme(null);
          if (v !== pick) themeKeys[1]([]);
          // choosing a theme starts from no list: the rule picks from the theme's list once it is saved
          edit(() => setFields((f) => (v === "sp500" ? { ...f, universe: "sp500", list: null, listId: null }
            : v === "theme" ? { ...f, universe: "list", list: null, listId: null } : { ...f, universe: "list" })));
        }}
        options={[{ value: "sp500" as const, label: "The S&P 500", content: <Choice pic="wall" on={pick === "sp500"} title="The S&P 500" line="About 500 large US companies." /> },
          { value: "theme" as const, label: "A theme", content: <Choice pic="theme" on={pick === "theme"} title="A theme" line="Start from stocks grouped by theme; saved as one of your lists." /> },
          { value: "list" as const, label: "One of my lists", content: <Choice pic="list" on={pick === "list"} title="One of my lists" line="Every ticker must pass the ticker check. A list needs at least as many stocks as the rule holds (5 to 30)." /> }]} />
      {pick === "sp500" && <StockWall />}
      {pick === "theme" && <ThemeLists idPrefix="rb-th" picked={themeKeys} onSaved={(nm) => {
        setPick("list"); setFromTheme(nm);
        edit(() => setFields((f) => ({ ...f, universe: "list", list: nm, listId: lib.data?.lists.find((l) => l.name === nm)?.id ?? null })));
      }} />}
      {pick === "list" && <>
        {fromTheme && fields.list === fromTheme && <p className="themes-done" role="status">Saved as your list “{fromTheme}”. <Link to={listHref(fromTheme)}>Edit it in My lists ›</Link></p>}
        <ListPicker value={fields.list} onChange={(v) => edit(() => setFields((f) => ({ ...f, list: v, listId: lib.data?.lists.find((l) => l.name === v)?.id ?? null })))} />
        {listNote && <p className="rules-note rules-fit" role="status">{listNote}{fittedNote}</p>}
        {check.info && <ListCheck items={check.items} info={check.info} retry={check.retry} holds={fields.enterN} />}
        <p className="muted rules-note">A rule on a hand-picked list is exploratory only: its test shows what happened, but it cannot pass.</p>
      </>}
    </Field>,
    <Field key="s" n={2} hue="look" tag={sug("signals")} title="Looks for" hint={`Choose one or two. ${TWO_SIGNALS}`}>
      <div className="rb-slots">
        {Array.from({ length: SIGNALS_MAX }, (_, i) => {
          const id = fields.signals[i], s = id ? menu.find((x) => x.id === id) : null;
          return id ? (
            <button key={i} type="button" className="full" aria-label={`Remove ${s?.title ?? id}`} onClick={() => { setSigFull(false); edit(() => setFields((f) => ({ ...f, signals: toggleSignal(f.signals, id) }))); }}>
              <i aria-hidden="true">{i + 1}</i><span>{s?.title ?? id}</span><span aria-hidden="true">×</span></button>
          ) : <span key={i}><i aria-hidden="true">{i + 1}</i><span>{i === 0 ? "tap a card below" : "add one more, if you like"}</span></span>;
        })}
      </div>
      {phone && <Suspense fallback={null}><RankStrip fields={fields} /></Suspense>}
      <div className="rules-tiles two" role="group" aria-label="Looks for" aria-describedby="sig-full">
        {menu.map((s) => {
          const on = fields.signals.includes(s.id);
          // B7-7 (#1624): at two, the others are off and say why; a third tap never swaps one out
          const full = !on && fields.signals.length >= SIGNALS_MAX;
          return (
            <button key={s.id} type="button" className={`rules-tile${full ? " full" : ""}`} aria-pressed={on} aria-disabled={full || undefined}
              onClick={() => { if (full) { setSigFull(true); return; } setSigFull(false); edit(() => setFields((f) => ({ ...f, signals: toggleSignal(f.signals, s.id) }))); }}>
              <span className="rules-tile-in">
                <span key={String(on)} className={`rb-sig${on ? " draw" : ""}`}><SignalPic id={s.id} /></span>
                <span className="rules-tile-top"><b>{s.title}</b><span className={`gc-tick${on ? " on" : ""}`} aria-hidden="true">{on ? fields.signals.indexOf(s.id) + 1 : ""}</span></span>
                <span className="muted rules-tile-meta">{s.sentence}</span>
              </span>
            </button>
          );
        })}
      </div>
      <p id="sig-full" className={`rules-note${sigFull ? " kb-warn" : " muted"}`} role="status">
        {fields.signals.length >= SIGNALS_MAX ? `Two at most: remove one first to choose another.` : fields.signals.length === 1 ? "You can add one more." : ""}</p>
    </Field>,
    <Field key="h" n={3} hue="hold" tag={sug("holds")} title="Holds" hint="How many stocks it buys, and how long it keeps one.">
      {listNote && <p className="rules-note rules-fit">{listNote}{fittedNote}</p>}
      <RankGrid n={fields.enterN} m={fields.stayM} size={listSize} />
      <DualRange from={1} to={STAY_MAX}
        lo={{ label: "Buys from the top", value: fields.enterN, min: ENTER_MIN, max: maxN, say: `${fields.enterN} stocks`,
          fewer: "Fewer: Buys from the top", more: "More: Buys from the top", onChange: (v) => edit(() => setFields((f) => withEnter(f, v))) }}
        hi={{ label: "Keeps it until rank", value: fields.stayM, min: fields.enterN, max: STAY_MAX, say: `rank ${fields.stayM}`,
          fewer: "Sells sooner: Keeps it until rank", more: "Holds longer: Keeps it until rank", onChange: (v) => edit(() => setFields((f) => withStay(f, v))) }} />
      {/* the server takes any sell line from N to 100 (0073), also past a short list's end: say what that means */}
      {listSize !== null && listSize >= LIST_MIN && fields.stayM >= listSize && <p className="rules-note rules-never" role="status">Your list has {listSize} stocks, so a line at rank {fields.stayM} never sells one.</p>}
      {fields.stayM !== Math.min(STAY_MAX, fields.enterN * KEEP_FACTOR) && <p style={{ margin: "var(--sp-3) 0 0" }}>
        <button type="button" onClick={() => edit(() => setFields((f) => withStay(f, f.enterN * KEEP_FACTOR)))}>Keep twice as many as it buys</button></p>}
      {/* B7-9 (#1626): in plain words, and why the sell line starts where it does */}
      <p className="muted rules-note">Every decision day {NAME} ranks the stocks from best (1) down. It buys {holdsWords(fields).replace(/^up to \d+ stocks: it buys /, "")}.
          {" "}A new rule starts its sell line at {KEEP_FACTOR} times the number it buys, so a small slip in the ranking does not sell a stock at once.</p>
    </Field>,
    <Field key="d" n={4} hue="when" tag={sug("cadence")} title="Decides" hint="When the rule looks again.">
      <RadioGroup label="Decides" className="seg rb-seg" value={fields.cadence}
        onChange={(v) => edit(() => setFields((f) => ({ ...f, cadence: v })))}
        options={[{ value: "weekly", label: "Weekly" }, { value: "monthly", label: "Monthly" }]} />
      {fields.cadence === "weekly" ? (
        <WeekStrip key="w" day={fields.weekday} onChange={(v) => edit(() => setFields((f) => ({ ...f, weekday: v })))} />
      ) : <><MonthCard key="m" today={nyDay(new Date(serverNow()))} />
        <p className="rules-locked-line"><Lock /> After the close of the first trading day of each month. {NAME} sets this day.</p></>}
      <p className="rules-locked-line"><Lock /> Orders always go out near the close of the next session. {NAME} sets this.</p>
    </Field>,
    <Field key="f" n={5} hue="out" tag={sug("filter")} title="Stays out when" hint="A market filter for new buys.">
      <RadioGroup label="Stays out when" className="rules-choices" optClass="rules-choice" value={fields.filter}
        onChange={(v) => edit(() => setFields((f) => ({ ...f, filter: v })))}
        options={[{ value: "none", label: "Never", content: <Choice icon="bolt" on={fields.filter === "none"} title="Never" line="It always picks, whatever the market does." /> },
          { value: "index_trend", label: "When the S&P 500 is below its long average", content: <Choice icon="umb" on={fields.filter === "index_trend"} title="When the S&P 500 is below its long average"
            line="Below its 200-day average it buys nothing new and keeps what it holds." /> }]} />
      <MarketScene filter={fields.filter} />
    </Field>,
  ];
  const whyCard = (
    <Field key="w" n={6} hue="why" tag={sug("why")} title="Why should this work?" hint="One line, in your words. It goes into the written test plan as the idea being tested; nothing reads it to set the rule.">
      <label className="sr-only" htmlFor="rule-why">Why should this work?</label>
      <textarea id="rule-why" className="rules-why-input" rows={2} maxLength={WHY_MAX} value={why} required aria-required="true"
        placeholder="e.g. Steady leaders keep leading for a few months."
        onKeyDown={(e) => { if (e.key === "Enter") e.preventDefault(); }}
        onChange={(e) => { setSuggested((s) => s.filter((k) => k !== "why")); edit(() => setWhy(oneLine(e.target.value))); }} />
      <span className="rb-why"><span className="rb-meter" aria-hidden="true"><i style={{ transform: `scaleX(${why.length / WHY_MAX})` }} /></span><span className="muted num">{why.length} of {WHY_MAX}</span></span>
    </Field>
  );
  const freezeCta = <button type="button" className="primary rules-cta" disabled={!!blocker} aria-describedby="freeze-why" onClick={() => setSheet(true)}>Lock and test…</button>;
  const freezeNote = <p id="freeze-why" className="muted rules-note">{blocker ?? budgetLine(lib.data?.budget ?? null)}{" "}
    <button type="button" className="rules-i" aria-label="What locking means" aria-haspopup="dialog" onClick={() => setAboutLock(true)}>i</button></p>;
  // on a phone the button sits in the sticky bar (always in view); the card keeps the line that says what blocks it
  const readCard = (
    <section className="card rules-read" aria-labelledby="rw-h">
      <h2 id="rw-h">Your rule in words</h2>
      <dl className="rule-lines">{words.map((l, i) => (
        <div key={l.label} className={STEP_LOOK[i].hue}><dt><span className="rb-chip" aria-hidden="true"><HueIcon name={STEP_LOOK[i].icon} /></span><span>{l.label}</span>{sug(KEYS[i]) && <Suggested />}</dt><dd><span>{l.text}</span>
          {phone && <button type="button" className="rules-change" aria-label={`Change: ${l.label}`} onClick={() => setStep(i)}><HueIcon name="pen" /></button>}</dd></div>
      ))}</dl>
      <div className="rules-freeze">{phone ? null : freezeCta}{freezeNote}</div>
    </section>
  );
  const preview = (
    <Suspense fallback={<span className="sk sk-card rules-preview-sk" role="status" aria-label="Loading the picks" />}>
      <RulePreview fields={fields} />
    </Suspense>
  );
  const locked = (
    <section className="card" aria-labelledby="lk-h">
      <h2 id="lk-h">{NAME} sets these</h2>
      <ul className="rule-locked">
        {lockedRows(level).map((r) => <li key={r.label}><Lock /><span><span className="rule-locked-label">{r.label}</span><span className="muted">{r.value}</span></span></li>)}
      </ul>
      <p className="muted" style={{ marginBottom: 0, fontSize: "var(--t-sm)" }}>{LOCKED_WHY}</p>
    </section>
  );

  const status = (
    <p className="rules-save" role="status">
      {save.kind === "saving" ? "Saving…"
        : save.kind === "saved" ? (save.local ? `Draft saved on this device at ${saveClock(save.at)}. Rule storage is not ready yet.` : `✓ Saved ${saveClock(save.at)}`)
        : save.kind === "error" ? <span className="loss">Not saved: {save.text}. Your changes are still here; they are saved again with the next change.</span>
        : rule ? (rule.local ? "Draft · saved on this device only." : "Draft · saves by itself.") : "A draft saves by itself and costs nothing until you test it."}
    </p>
  );

  const nameField = (
    <div className="rules-name">
      <label htmlFor="rule-name" className="rules-label">Name</label>
      <input id="rule-name" type="text" value={name} maxLength={NAME_MAX} placeholder={autoName(fields)} autoComplete="off"
        onChange={(e) => { setSuggested((s) => s.filter((k) => k !== "name")); edit(() => setName(e.target.value)); }} />
      {sug("name") && <Suggested />}
    </div>
  );
  const describeBtn = <button type="button" className="linkbtn" aria-haspopup="dialog" onClick={() => setDescribe(true)}>Describe an idea…</button>;
  const startersBtn = <button type="button" className="linkbtn" aria-haspopup="dialog" onClick={() => setStarters(true)}>Start from an example…</button>;
  const draftedText = suggested.length ? "Each field marked suggested came from your description: check it, and change it if it is not what you meant. " : "You have changed every suggested field. ";
  // #1943: the fields the drafter filled and that are still its suggestion, each in its field's hue
  const filled = KEYS.flatMap((k, i) => (sug(k) ? [i] : []));
  const filledChips = filled.length > 0 && <ul className="rb-filled" aria-label="Filled in from your words">{filled.map((i) => (
    <li key={i} className={STEP_LOOK[i].hue}><HueIcon name={STEP_LOOK[i].icon} size={16} />{STEPS[i]}</li>))}</ul>;
  const title = rule ? "Draft rule" : "New rule";
  const changeBox = drafted !== null && (
    <Suspense fallback={null}><ChangeIdea fields={fields} lists={lib.data?.lists ?? []} onDraft={takeDraft} before={drafted} /></Suspense>
  );
  // B7-13: a new rule with nothing chosen and no draft or example yet
  const fresh = !rule && drafted === null && from === null && !fields.signals.length && !id.current;
  // B7-12 (#1629): a stored draft can be copied or discarded from here
  const dup = useMutation({ mutationFn: () => saveDraft(null, copyName(name.trim() || autoName(fields)), fields, why), onSuccess: (s) => {
    putInLibrary(s); qc.setQueryData(["rule", s.id], s); nav(ruleHref(s.id), { state: { born: true, copied: true } }); } });
  const drop = useMutation({ mutationFn: () => retire(id.current!), onSuccess: () => {
    if (id.current) { setPending(id.current, null); qc.removeQueries({ queryKey: ["rule", id.current] }); }
    setDiscard(false); nav(RULES, { replace: true, state: { discarded: name.trim() || autoName(fields) } }); } });
  const draftActs = id.current ? <><span aria-hidden="true"> · </span>
    <button type="button" className="linkbtn" disabled={dup.isPending} onClick={() => dup.mutate()}>{dup.isPending ? "Copying…" : "Duplicate"}</button>
    <span aria-hidden="true"> · </span>
    <button type="button" className="linkbtn" aria-haspopup="dialog" onClick={() => setDiscard(true)}>Discard draft…</button></> : null;
  const fromText = `${suggested.length ? "Each field marked suggested came from it: change any of them. " : ""}Write your own reason under “Why should this work?”. Testing it uses one of your tests, like any rule.`;

  return (
    <>
      {phone ? (
        // B7-3 (#1620): one line on a phone: back, the rule's name as the title, and the save state as a dot
        <div className="rules-top">
          <Link to={RULES} className="rules-top-back" aria-label="Back to Rules">‹</Link>
          <h1 className="page-title rules-top-title"><span className="sr-only">{title}: </span>{name.trim() || autoName(fields)}</h1>
          <SaveDot save={save} local={rule?.local === true} />
        </div>
      ) : <>
        <p className="rules-back"><Link to={RULES}>‹ Rules</Link></p>
        <h1 className="page-title">{title}</h1>
        {nameField}
      </>}
      {/* C7-4 (#1613): where a draft stands on the road; the next step is "Lock and test" */}
      <RuleTrack state="draft" compact />
      {fresh ? (
        // B7-13 (#1630): on a new, empty rule the idea box comes first; its answer opens the summary
        <section className="card rules-idea" aria-labelledby="idea-h">
          <h2 id="idea-h">Start from your words</h2>
          <p className="muted rules-hint">Describe the idea in a sentence. {NAME} fills in the five fields for you to check and change; it never sets a price, an amount, a stop or an exit.</p>
          <p className="rules-idea-acts">
            <button type="button" className="primary" aria-haspopup="dialog" onClick={() => setDescribe(true)}>Describe an idea…</button>
            <button type="button" aria-haspopup="dialog" onClick={() => setStarters(true)}>Start from an example…</button>
          </p>
          <p className="muted rules-note" style={{ marginBottom: 0 }}>Or fill in the fields yourself below.</p>
        </section>
      ) : phone ? null
        : <p className="rules-describe">{startersBtn}<span aria-hidden="true"> · </span>{describeBtn}<span className="muted"> {NAME} drafts the fields from your words; you check and change them.</span>{draftActs}</p>}
      {from !== null && drafted === null && (phone ? (
        <details className="banner rules-banner rules-drafted rules-drafted-sm rules-from">
          <summary>Started from the example “{from}”</summary>
          <p className="muted" style={{ margin: "var(--sp-2) 0 0" }}>{fromText}</p>
        </details>
      ) : <p className="banner rules-banner rules-drafted rules-from" role="status">Started from the example “{from}”. {fromText}</p>)}
      {(!phone || save.kind === "error") && status}
      {drafted !== null && (phone ? (
        <details className="banner rules-banner rules-drafted rules-drafted-sm">
          <summary>Drafted from your words{suggested.length ? ": check the fields marked suggested" : ""}</summary>
          <p style={{ margin: "var(--sp-2) 0 0" }}>“{drafted}”</p>
          {filledChips}
          <p className="muted" style={{ margin: "var(--sp-1) 0 0" }}>{draftedText}The written test plan says the idea helper was used. Nothing is tested until you lock the rule.</p>
        </details>
      ) : null)}
      {drafted !== null && phone && changeBox}
      {drafted !== null && !phone && (
        <section className="banner rules-banner rules-drafted" aria-label="Drafted from your words">
          <p style={{ margin: 0 }}>Drafted from your words: “{drafted}”</p>
          {filledChips}
          <p className="muted" style={{ margin: "var(--sp-1) 0 0" }}>
            {draftedText}The written test plan says the idea helper was used. Nothing is tested until you lock the rule.</p>
          {changeBox}
        </section>
      )}
      {phone ? (
        <div className="rules-phone" ref={phoneRef}>
          <BuilderPin fields={fields} steps={STEPS} step={step} done={done} go={setStep} />
          <p className="muted rules-step num" ref={stepHead} tabIndex={-1}>Step {step + 1} of {STEPS.length}: {STEPS[step]}</p>
          <div key={step} className={`rb-slide${slide.current.way}`}>
          {step < 5 ? cards[step] : <>{readCard}{nameField}{whyCard}{preview}{locked}</>}
          </div>
          {!fresh && <p className="rules-tools">{startersBtn}<span aria-hidden="true"> · </span>{describeBtn}{draftActs}</p>}
          <div className="rules-stepbar">
            <div className="rules-stepnav">
              <button type="button" disabled={step === 0} onClick={() => setStep((s) => Math.max(0, s - 1))}>Back</button>
              {step < 5 ? <button type="button" className={`primary ${STEP_LOOK[step + 1].hue}`} onClick={() => setStep((s) => s + 1)}><span className="rb-nexticon" aria-hidden="true"><HueIcon name={step === 4 ? "lock" : STEP_LOOK[step + 1].icon} size={16} /></span>Next: {STEPS[step + 1].split(",")[0]}</button> : freezeCta}
            </div>
          </div>
        </div>
      ) : (
        <div className="rules-cols">
          <div className="rules-col">{cards}{whyCard}</div>
          <div className="rules-col rules-side">{readCard}{preview}{locked}</div>
        </div>
      )}
      <Sheet open={aboutLock} onClose={() => setAboutLock(false)} title="What locking means">
        <p style={{ marginTop: 0 }}>Locking writes your rule and its test plan down so they cannot change afterwards. A test is fair only
          if the rule was fixed before anyone saw how it did.</p>
        <p>Then {NAME} tests it on ten years of past prices, after costs, against the same amount in SPY (an S&amp;P 500 fund). The last part of
          those years is kept unseen, for one final check.</p>
        <p style={{ marginBottom: 0 }}>Each lock uses one of your tests for the month. Each idea you test makes the bar for "more than luck" a little
          higher: with many tries, one of them looks good by chance.</p>
      </Sheet>
      <Sheet open={discard} onClose={() => setDiscard(false)} title="Discard this draft?">
        <p style={{ marginTop: 0 }}>“{name.trim() || autoName(fields)}” leaves your drafts. A draft has used no test, so nothing is lost but the draft.</p>
        {drop.isError && <p className="loss" role="alert">Not discarded: {String((drop.error as Error)?.message ?? drop.error)}. Try again.</p>}
        {drop.data === false && <p className="muted" role="status">Discarding needs the rule storage, which is not ready yet.</p>}
        <div className="rule-sheet-actions">
          <button type="button" onClick={() => setDiscard(false)} data-autofocus="">Keep it</button>
          <button type="button" className="danger" disabled={drop.isPending} onClick={() => drop.mutate()}>{drop.isPending ? "Discarding…" : "Discard draft"}</button>
        </div>
      </Sheet>
      {dup.isError && <p className="loss" role="alert">Not copied: {String((dup.error as Error)?.message ?? dup.error)}. Try again.</p>}
      <Sheet open={starters} onClose={() => setStarters(false)} title="Start from an example">
        <p className="muted rules-starters-note" style={{ marginBottom: "var(--sp-3)" }}>{TEMPLATES_NOTE} It replaces what is on the card now.</p>
        <TemplateCards onPick={takeTemplate} />
      </Sheet>
      {describe && (
        <Suspense fallback={null}>
          <DescribeIdea open={describe} onClose={() => setDescribe(false)} onDraft={takeDraft} lists={lib.data?.lists ?? []} />
        </Suspense>
      )}
      {id.current && (
        <FreezeSheet open={sheet} onClose={() => setSheet(false)} id={id.current} planSha={saved?.planSha ?? null} planText={saved?.planText ?? null}
          fields={fields} why={why} blocker={blocker}
          budget={lib.data?.budget ?? null} ideasTested={lib.data?.ideasTested ?? null} />
      )}
    </>
  );
}

function Field({ n, title, hint, children, tag = false, hue }: { n: number; title: string; hint: string; children: ReactNode; tag?: boolean; hue?: string }) {
  return (
    <section className={`card rules-field${hue ? ` hue-${hue}` : ""}`} aria-labelledby={`f${n}-h`}>
      <h2 id={`f${n}-h`}><span className="rules-n num" aria-hidden="true">{n}</span>{title}{tag && <Suggested />}</h2>
      <p className="muted rules-hint">{hint}</p>
      {children}
    </section>
  );
}
/** B7-3: the save state on a phone, as a dot and one word (the full sentence for screen readers). */
function SaveDot({ save, local }: { save: Save; local: boolean }) {
  const [cls, word, long] = save.kind === "saving" ? ["saving", "Saving", "Saving…"]
    : save.kind === "saved" ? (save.local ? ["local", "On device", `Draft saved on this device at ${saveClock(save.at)}. Rule storage is not ready yet.`]
      : ["saved", "Saved", `Draft saved at ${saveClock(save.at)}.`])
    : save.kind === "error" ? ["error", "Not saved", "Not saved."]
    : local ? ["local", "On device", "Draft · saved on this device only."] : ["idle", "Draft", "A draft saves by itself and costs nothing until you test it."];
  return <span className={`rules-savedot ${cls}`} role="status"><i aria-hidden="true" /><span aria-hidden="true">{word}</span><span className="sr-only">{long}</span></span>;
}
/** R9: a field the drafter filled and the owner has not changed yet. */
const Suggested = () => <span className="tag rules-suggested">suggested</span>;
const PICS = {
  wall: <span className="rb-cwall">{["from", "hold", "when", "why", "look", "XLB", "out", "XLF"].map((h) => <i key={h} className={`hue-${h}`} />)}</span>,
  theme: <span className="rb-cfan">{["XLB", "look", "why", "when"].map((h) => <i key={h} className={`hue-${h}`} />)}</span>,
  list: <span className="rb-clist">{["XLF", "out", "hold"].map((h) => <i key={h} className={`hue-${h}`} />)}</span>,
};
const Choice = ({ title, line, on, pic, icon }: { title: string; line: string; on: boolean; pic?: keyof typeof PICS; icon?: "bolt" | "umb" }) => (
  <span className="rules-tile-in">{pic && <span className="rb-cpic" aria-hidden="true">{PICS[pic]}</span>}{icon && <span className="rb-cicon"><HueIcon name={icon} size={24} /><Tick on={on} /></span>}
    <span className="rules-tile-top"><b>{title}</b>{!icon && <Tick on={on} />}</span><span className="muted rules-tile-meta">{line}</span></span>
);
export const Lock = () => (
  <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" className="rules-lock">
    <path d="M6 11 H18 V20 H6 Z M8.5 11 V8 A3.5 3.5 0 0 1 15.5 8 V11" /></svg>
);

// ---------------------------------------------------------------- R5

function FreezeSheet({ open, onClose, id, planSha, planText, fields, why, blocker, budget, ideasTested }: { open: boolean; onClose: () => void; id: string;
  planSha: string | null; planText: string | null;
  fields: RuleFields; why: string; blocker: string | null; budget: Budget | null; ideasTested: number | null }) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const [a, setA] = useState(false);
  const [b, setB] = useState(false);
  useEffect(() => { if (open) { setA(false); setB(false); } }, [open]);
  const bud = budget;
  const go = useMutation({
    mutationFn: async () => {
      try { return await freeze(id, planSha); }
      catch (e) {
        // W6-25 (#1599): "no longer a draft" after a lost answer: the first press locked it. Read it again and go there.
        if ((e as { code?: string })?.code === "55000") {
          const now = await getRule(id).catch(() => null);
          if (now && !editable(now)) return { rule: now, budget: null, already: true as const };
        }
        throw e;
      }
    },
    onSuccess: (r) => {
      if (!r) return;
      if (r.rule) qc.setQueryData(["rule", r.rule.id], r.rule);
      void qc.invalidateQueries({ queryKey: ["rules"] });
      void qc.invalidateQueries({ queryKey: ["rule", id] });
      onClose();
      nav(ruleHref(r.rule?.id ?? id), "already" in r ? { state: { alreadyLocked: true } } : undefined);
    },
  });
  const idea = ideasTested !== null ? `It is your idea number ${ideasTested + 1}. Each` : "Each";
  return (
    <Sheet open={open} onClose={onClose} title={`Before ${NAME} tests this`}>
      <p className="rules-label" style={{ marginTop: 0 }}>Your rule, as it will be written down</p>
      <blockquote className="rules-quote">“{sentence(fields)}”</blockquote>
      <p className="rules-label">The idea</p>
      <blockquote className="rules-quote">“{why.trim()}”</blockquote>
      {planText && <details className="acc rules-plan"><summary><span className="acc-title">The written test plan, as it will be locked</span></summary>
        <div className="acc-body"><pre className="rules-plantext">{planText}</pre></div></details>}
      <p className="rules-label">What the test will judge (fixed for every rule)</p>
      <p style={{ marginTop: "var(--sp-1)" }}>The result after costs against the same amount in SPY, on ten years of past prices. The last part of those years is kept unseen.</p>
      <fieldset className="rules-ticks">
        <legend className="rules-label">What you agree to</legend>
        <label><input type="checkbox" checked={a} onChange={(e) => setA(e.target.checked)} data-autofocus="" />
          <span>After the test this rule cannot be edited. A changed rule is a new rule and a new test.</span></label>
        <label><input type="checkbox" checked={b} onChange={(e) => setB(e.target.checked)} />
          <span>This uses 1 of my {bud?.limit ?? 3} tests this month{bud ? ` (${bud.left} left)` : ""}. {idea} idea tested makes the bar for “more than luck” a little higher for all my ideas.</span></label>
      </fieldset>
      {go.isError && <p className="loss" role="alert">Not locked: {freezeError(go.error)}. Nothing was used.</p>}
      {go.data === null && <p className="loss" role="alert">Locking needs the rule storage, which is not ready yet. Nothing was used; your draft is kept.</p>}
      {blocker && <p className="muted" role="status">{blocker}</p>}
      <div className="rule-sheet-actions">
        <button type="button" onClick={onClose}>Keep as draft</button>
        <button type="button" className="primary" disabled={!a || !b || !!blocker || go.isPending} onClick={() => go.mutate()}>
          {go.isPending ? "Locking…" : "Lock and run the test"}</button>
      </div>
      {(!a || !b) && !blocker && <p className="muted rules-note" style={{ textAlign: "right" }}>Tick both to lock.</p>}
    </Sheet>
  );
}
