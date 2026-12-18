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
import { freeze, freezeError, library, saveDraft } from "../lib/rulesApi";
import { rulesRpc } from "../lib/rulesRpc";
import { applyDraft, keyOfEdit, type Draft, type DraftKey } from "../lib/ruleDraft";
import { TEMPLATE_KEYS, type Template } from "../lib/ruleTemplates";
import { TEMPLATES_NOTE, TemplateCards } from "../components/RuleTemplates";
import {
  DEFAULT_FIELDS, ENTER_MIN, LIST_MIN, LOCKED_WHY, fitToList, holdsMax, NAME_MAX, SIGNALS, STAY_MAX, WEEKDAYS, WHY_MAX, autoName, budgetLine, freezeBlocker,
  lockedRows, readBack, ruleFrom, sentence, sentenceParts, toggleSignal, withEnter, withStay, type Budget, type RuleFields, type StoredRule, type Weekday,
} from "../lib/rules";
import { clock } from "../lib/fmt";
import { oneLine, plainLineWords } from "../lib/plainLine";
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

/** Whether the drafter's use is in the saved rule's test plan yet (R9). */
type Link_ = { kind: "none" } | { kind: "pending"; loggedId: string } | { kind: "linked" } | { kind: "off"; loggedId: string } | { kind: "error"; loggedId: string };

type Save = { kind: "idle" } | { kind: "saving" } | { kind: "saved"; at: number; local: boolean } | { kind: "error"; text: string };
const STEPS = ["Picks from", "Looks for", "Holds", "Decides", "Stays out when", "Why, and your rule in words"] as const;

export function RuleBuilder({ rule, draft = null, template = null }: { rule: StoredRule | null; draft?: Draft | null; template?: Template | null }) {
  const { run } = useRunCtx();
  const nav = useNavigate();
  const qc = useQueryClient();
  const phone = usePhone();
  const lib = useQuery({ queryKey: ["rules"], queryFn: library, staleTime: 30_000 });
  const [fields, setFields] = useState<RuleFields>(() => (draft ? applyDraft(rule?.fields ?? DEFAULT_FIELDS, draft) : template ? template.fields : rule?.fields ?? DEFAULT_FIELDS));
  const [name, setName] = useState(draft?.name ?? template?.title ?? rule?.name ?? "");
  const [why, setWhy] = useState(draft?.why ?? rule?.why ?? "");
  // R9: the fields the drafter filled (tagged "suggested" until changed), the owner's words, and the plan link
  const [suggested, setSuggested] = useState<DraftKey[]>(draft?.suggested ?? (template ? TEMPLATE_KEYS : []));
  // C7-2 (#1611): the example this draft started from (its name), and the sheet of examples
  const [from, setFrom] = useState<string | null>(template?.title ?? null);
  const [starters, setStarters] = useState(false);
  const [drafted, setDrafted] = useState<string | null>(draft?.text ?? null);
  const [link, setLink] = useState<Link_>(draft?.loggedId ? { kind: "pending", loggedId: draft.loggedId } : { kind: "none" });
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
  const step = Number.isInteger(want) && want >= 1 && want <= STEPS.length ? want - 1 : 0;
  const setStep = (to: number | ((s: number) => number)) => {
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
  const [save, setSave] = useState<Save>({ kind: "idle" });
  const [sheet, setSheet] = useState(false);
  const id = useRef<string | null>(rule?.id ?? null);
  // the last answer of a save: its plan hash is what a freeze must quote (0073), its plan text what R5 reads back
  const [saved, setSaved] = useState<StoredRule | null>(rule);
  const dirty = useRef(false);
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
    : listSize < LIST_MIN ? `Your list “${list.name}” has ${listSize} stock${listSize === 1 ? "" : "s"}. A rule holds at least ${LIST_MIN}, so add stocks to it in Stock lists.`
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

  const edit = (fn: () => void) => { dirty.current = true; fn(); };
  // a draft from R3 (the address's state) is new to the storage: save it at once, like any change
  useEffect(() => { if (draft || template) dirty.current = true; }, []); // eslint-disable-line react-hooks/exhaustive-deps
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
    if (d.loggedId) setLink({ kind: "pending", loggedId: d.loggedId });
    setFrom(null);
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
    // X7-1 (#1671): a name or why the server refuses (0096) is said here and not sent
    const plain = plainLineWords("“Why should this work?”", why) ?? plainLineWords("The name", name.trim());
    if (plain) { setSave({ kind: "error", text: plain.replace(/\.$/, "") }); return; }
    const t = setTimeout(async () => {
      setSave({ kind: "saving" });
      try {
        const got = await saveDraft(id.current, name.trim() || autoName(fields), fields, why);
        const fresh = id.current !== got.id;
        id.current = got.id;
        setSaved(got);
        dirty.current = false;
        // R9: write the drafter's use into the saved rule's test plan (its plan text and hash change with it)
        const lid = link.kind === "pending" || link.kind === "error" || link.kind === "off" ? link.loggedId : null;
        if (lid && !got.local) {
          try {
            const raw = await rulesRpc.linkDraft(got.id, lid);
            const after = raw === null ? null : ruleFrom(raw);
            if (raw === null) setLink({ kind: "off", loggedId: lid });
            else { if (after) setSaved(after); setLink({ kind: "linked" }); }
          } catch { setLink({ kind: "error", loggedId: lid }); }
        }
        setSave({ kind: "saved", at: Date.now(), local: got.local === true });
        void qc.invalidateQueries({ queryKey: ["rules"] });
        // the address follows the first save; the same builder stays mounted (no reload, no focus lost while typing)
        if (fresh) { qc.setQueryData(["rule", got.id], got); nav({ pathname: ruleHref(got.id), search: search.current ? `?${search.current}` : "" }, { replace: true, state: { born: true } }); }
      } catch (e) { setSave({ kind: "error", text: e instanceof Error ? e.message : String(e) }); }
    }, 800);
    return () => clearTimeout(t);
  }, [fields, name, why]); // eslint-disable-line react-hooks/exhaustive-deps

  const storage = lib.data?.storage ?? false;
  // the builder's own check first (it is live), then the server's verdict on the saved draft, then a save in flight
  const blocker = freezeBlocker(fields, why, fields.universe === "list" ? check.info : null, lib.data?.budget ?? null, storage, name)
    ?? (saved && !saved.local && saved.canFreeze === false ? saved.blockedBy[0] ?? "The server does not allow freezing this draft yet." : null)
    ?? (save.kind === "saving" || dirty.current ? "Saving your last change…" : null)
    ?? (!saved?.planSha && storage ? "Waiting for the written test plan from the server…" : null)
    ?? (link.kind === "pending" ? "Writing into the test plan that the drafter was used…"
      : link.kind === "off" ? "The written test plan must say the drafter was used, and the server cannot record that yet. Your draft is kept."
      : link.kind === "error" ? "Couldn't write into the test plan that the drafter was used. It is tried again with your next change."
      : null);
  const menu = lib.data?.menu ?? SIGNALS;
  const words = readBack(fields, check.info);

  const cards: ReactNode[] = [
    <Field key="u" n={1} tag={sug("universe")} title="Picks from" hint="Which stocks the rule may buy. Nothing is bought until the rule passes its test and you confirm it.">
      <RadioGroup label="Picks from" className="rules-choices" optClass="rules-choice" value={pick}
        onChange={(v) => {
          setPick(v); setFromTheme(null);
          if (v !== pick) themeKeys[1]([]);
          // choosing a theme starts from no list: the rule picks from the theme's list once it is saved
          edit(() => setFields((f) => (v === "sp500" ? { ...f, universe: "sp500", list: null, listId: null }
            : v === "theme" ? { ...f, universe: "list", list: null, listId: null } : { ...f, universe: "list" })));
        }}
        options={[{ value: "sp500" as const, label: "The S&P 500", content: <Choice title="The S&P 500" line="About 500 large US companies." /> },
          { value: "theme" as const, label: "A theme", content: <Choice title="A theme" line="Start from stocks grouped by theme; saved as one of your lists." /> },
          { value: "list" as const, label: "One of my lists", content: <Choice title="One of my lists" line="Every ticker must pass the ticker check. A list needs at least as many stocks as the rule holds (5 to 30)." /> }]} />
      {pick === "theme" && <ThemeLists idPrefix="rb-th" picked={themeKeys} onSaved={(nm) => {
        setPick("list"); setFromTheme(nm);
        edit(() => setFields((f) => ({ ...f, universe: "list", list: nm, listId: lib.data?.lists.find((l) => l.name === nm)?.id ?? null })));
      }} />}
      {pick === "list" && <>
        {fromTheme && fields.list === fromTheme && <p className="themes-done" role="status">Saved as your list “{fromTheme}”. <Link to={listHref(fromTheme)}>Edit it in Stock lists ›</Link></p>}
        <ListPicker value={fields.list} onChange={(v) => edit(() => setFields((f) => ({ ...f, list: v, listId: lib.data?.lists.find((l) => l.name === v)?.id ?? null })))} />
        {listNote && <p className="rules-note rules-fit" role="status">{listNote}{fittedNote}</p>}
        {check.info && <ListCheck items={check.items} info={check.info} retry={check.retry} holds={fields.enterN} />}
      </>}
    </Field>,
    <Field key="s" n={2} tag={sug("signals")} title="Looks for" hint="Choose one or two. With two, the rule ranks by the first and keeps only stocks that also pass the second.">
      <div className="rules-tiles" role="group" aria-label="Looks for">
        {menu.map((s) => {
          const at = fields.signals.indexOf(s.id);
          return (
            <button key={s.id} type="button" className="rules-tile" aria-pressed={at >= 0}
              onClick={() => edit(() => setFields((f) => ({ ...f, signals: toggleSignal(f.signals, s.id) })))}>
              <span className="rules-tile-in">
                <span className="rules-tile-top"><SignalPic id={s.id} /><span className={`rules-mark${at >= 0 ? " on" : ""}`} aria-hidden="true">{at >= 0 ? at + 1 : ""}</span></span>
                <b>{s.title}</b>
                <span className="muted rules-tile-meta">{s.sentence}</span>
                {at >= 0 && <span className="sr-only">{at === 0 ? "first: ranks by this" : "second: keeps only those that pass this"}</span>}
              </span>
            </button>
          );
        })}
      </div>
    </Field>,
    <Field key="h" n={3} tag={sug("holds")} title="Holds" hint="How many stocks it buys, and how long it keeps one.">
      <div className="rules-steppers">
        <Steps label="Buys from the top" value={fields.enterN} min={ENTER_MIN} max={maxN} unit="stocks" presets={[5, 10, 20, 30]}
          onChange={(v) => edit(() => setFields((f) => withEnter(f, v)))} />
        {listNote && <p className="rules-note rules-fit">{listNote}{fittedNote}</p>}
        <Steps label="Keeps a stock until it falls below rank" value={fields.stayM} min={fields.enterN} max={STAY_MAX} unit="" slider
          onChange={(v) => edit(() => setFields((f) => withStay(f, v)))} />
      </div>
      <p className="muted rules-note">The keep line is never above the buy line: a stock bought in the top {fields.enterN} stays until it falls below rank {fields.stayM}.</p>
    </Field>,
    <Field key="d" n={4} tag={sug("cadence")} title="Decides" hint="When the rule looks again.">
      <RadioGroup label="Decides" className="seg" value={fields.cadence}
        onChange={(v) => edit(() => setFields((f) => ({ ...f, cadence: v })))}
        options={[{ value: "weekly", label: "Weekly" }, { value: "monthly", label: "Monthly" }]} />
      {fields.cadence === "weekly" ? (
        <RadioGroup label="After the close of" className="chips rules-days" optClass="chip-btn rules-day" value={fields.weekday}
          onChange={(v) => edit(() => setFields((f) => ({ ...f, weekday: v as Weekday })))}
          options={WEEKDAYS.map((d) => ({ value: d.day, label: d.long, content: d.short }))} />
      ) : <p className="muted rules-note">After the close of the first session of each month.</p>}
      <p className="rules-locked-line"><Lock /> Orders always go out near the close of the next session. {NAME} sets this.</p>
    </Field>,
    <Field key="f" n={5} tag={sug("filter")} title="Stays out when" hint="A market filter for new buys.">
      <RadioGroup label="Stays out when" className="rules-choices" optClass="rules-choice" value={fields.filter}
        onChange={(v) => edit(() => setFields((f) => ({ ...f, filter: v })))}
        options={[{ value: "none", label: "Never", content: <Choice title="Never" line="It always picks, whatever the market does." /> },
          { value: "index_trend", label: "When the S&P 500 is below its long average", content: <Choice title="When the S&P 500 is below its long average"
            line="Below its 200-day average it buys nothing new and keeps what it holds." /> }]} />
    </Field>,
  ];
  const whyCard = (
    <Field key="w" n={6} tag={sug("why")} title="Why should this work?" hint="One line, in your words. It goes into the written test plan as the idea being tested; nothing reads it to set the rule.">
      <label className="sr-only" htmlFor="rule-why">Why should this work?</label>
      <textarea id="rule-why" className="rules-why-input" rows={2} maxLength={WHY_MAX} value={why} required aria-required="true"
        placeholder="e.g. Steady leaders keep leading for a few months."
        onKeyDown={(e) => { if (e.key === "Enter") e.preventDefault(); }}
        onChange={(e) => { setSuggested((s) => s.filter((k) => k !== "why")); edit(() => setWhy(oneLine(e.target.value))); }} />
      <span className="muted rules-note num">{why.length} of {WHY_MAX}</span>
    </Field>
  );
  const freezeCta = <button type="button" className="primary rules-cta" disabled={!!blocker} aria-describedby="freeze-why" onClick={() => setSheet(true)}>Freeze and test…</button>;
  const freezeNote = <p id="freeze-why" className="muted rules-note">{blocker ?? budgetLine(lib.data?.budget ?? null)}</p>;
  // on a phone the button sits in the sticky bar (always in view); the card keeps the line that says what blocks it
  const readCard = (
    <section className="card rules-read" aria-labelledby="rw-h">
      <h2 id="rw-h">Your rule in words</h2>
      <dl className="rule-lines">{words.map((l) => <div key={l.label}><dt>{l.label}</dt><dd>{l.text}</dd></div>)}</dl>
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
        : save.kind === "saved" ? (save.local ? `Draft saved on this device at ${clock(new Date(save.at))}. Rule storage is not ready yet.` : `Draft saved at ${clock(new Date(save.at))}.`)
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
  const draftedText = suggested.length ? "Each field marked suggested came from the drafter: check it, and change it if it is not what you meant. " : "You have changed every suggested field. ";
  const title = rule ? "Draft rule" : "New rule";
  const changeBox = drafted !== null && (
    <Suspense fallback={null}><ChangeIdea fields={fields} lists={lib.data?.lists ?? []} onDraft={takeDraft} before={drafted} /></Suspense>
  );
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
      {/* C7-4 (#1613): where a draft stands on the road; the next step is "Freeze and test" */}
      <RuleTrack state="draft" compact />
      {phone ? <p className="rules-tools">{startersBtn}<span aria-hidden="true"> · </span>{describeBtn}</p>
        : <p className="rules-describe">{startersBtn}<span aria-hidden="true"> · </span>{describeBtn}<span className="muted"> {NAME} drafts the fields from your words; you check and change them.</span></p>}
      {from !== null && drafted === null && (phone ? (
        <details className="banner rules-banner rules-drafted rules-drafted-sm rules-from">
          <summary>Started from the example “{from}”</summary>
          <p className="muted" style={{ margin: "6px 0 0" }}>{fromText}</p>
        </details>
      ) : <p className="banner rules-banner rules-drafted rules-from" role="status">Started from the example “{from}”. {fromText}</p>)}
      {(!phone || save.kind === "error") && status}
      {drafted !== null && (phone ? (
        <details className="banner rules-banner rules-drafted rules-drafted-sm">
          <summary>Drafted from your words{suggested.length ? ": check the fields marked suggested" : ""}</summary>
          <p style={{ margin: "6px 0 0" }}>“{drafted}”</p>
          <p className="muted" style={{ margin: "4px 0 0" }}>{draftedText}The written test plan says the drafter was used. Nothing is tested until you freeze the rule.</p>
        </details>
      ) : null)}
      {drafted !== null && phone && changeBox}
      {drafted !== null && !phone && (
        <section className="banner rules-banner rules-drafted" aria-label="Drafted from your words">
          <p style={{ margin: 0 }}>Drafted from your words: “{drafted}”</p>
          <p className="muted" style={{ margin: "4px 0 0" }}>
            {draftedText}The written test plan says the drafter was used. Nothing is tested until you freeze the rule.</p>
          {changeBox}
        </section>
      )}
      {phone ? (
        <div className="rules-phone" ref={phoneRef}>
          <div className="rules-progress">
            <p className="muted rules-step num" ref={stepHead} tabIndex={-1}>Step {step + 1} of {STEPS.length}: {STEPS[step]}</p>
            <ol className="rules-dots" aria-label="Steps">
              {STEPS.map((s, i) => (
                <li key={s}><button type="button" className={`rules-dotbtn${i === step ? " on" : i < step ? " done" : ""}`}
                  aria-current={i === step ? "step" : undefined} aria-label={`Step ${i + 1} of ${STEPS.length}: ${s}`} onClick={() => setStep(i)}>
                  <span aria-hidden="true" /></button></li>
              ))}
            </ol>
          </div>
          {/* C7-3 (#1612): the rule in one sentence on every step; each phrase opens its step */}
          <p className="rules-stepsentence" aria-label="Your rule so far">
            {sentenceParts(fields).map((p, i) => (p.step === null ? <span key={i}>{p.text}</span>
              : <Phrase key={i} on={p.step === step} label={STEPS[p.step]} go={() => setStep(p.step!)}>{p.text}</Phrase>))}
          </p>
          {step < 5 ? cards[step] : <>{nameField}{whyCard}{readCard}{preview}{locked}</>}
          <div className="rules-stepbar">
            <div className="rules-stepnav">
              <button type="button" disabled={step === 0} onClick={() => setStep((s) => Math.max(0, s - 1))}>Back</button>
              {step < 5 ? <button type="button" className="primary" onClick={() => setStep((s) => s + 1)}>Next: {STEPS[step + 1].split(",")[0]}</button> : freezeCta}
            </div>
          </div>
        </div>
      ) : (
        <div className="rules-cols">
          <div className="rules-col">{cards}{whyCard}</div>
          <div className="rules-col rules-side">{readCard}{preview}{locked}</div>
        </div>
      )}
      <Sheet open={starters} onClose={() => setStarters(false)} title="Start from an example">
        <p className="muted rules-starters-note" style={{ marginBottom: 12 }}>{TEMPLATES_NOTE} It replaces what is on the card now.</p>
        <div className="rules-sheet-starters"><TemplateCards onPick={takeTemplate} /></div>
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

function Field({ n, title, hint, children, tag = false }: { n: number; title: string; hint: string; children: ReactNode; tag?: boolean }) {
  return (
    <section className="card rules-field" aria-labelledby={`f${n}-h`}>
      <h2 id={`f${n}-h`}><span className="rules-n num" aria-hidden="true">{n}</span>{title}{tag && <Suggested />}</h2>
      <p className="muted rules-hint">{hint}</p>
      {children}
    </section>
  );
}
/** B7-3: the save state on a phone, as a dot and one word (the full sentence for screen readers). */
function SaveDot({ save, local }: { save: Save; local: boolean }) {
  const [cls, word, long] = save.kind === "saving" ? ["saving", "Saving", "Saving…"]
    : save.kind === "saved" ? (save.local ? ["local", "On device", `Draft saved on this device at ${clock(new Date(save.at))}. Rule storage is not ready yet.`]
      : ["saved", "Saved", `Draft saved at ${clock(new Date(save.at))}.`])
    : save.kind === "error" ? ["error", "Not saved", "Not saved."]
    : local ? ["local", "On device", "Draft · saved on this device only."] : ["idle", "Draft", "A draft saves by itself and costs nothing until you test it."];
  return <span className={`rules-savedot ${cls}`} role="status"><i aria-hidden="true" /><span aria-hidden="true">{word}</span><span className="sr-only">{long}</span></span>;
}
/** C7-3: one phrase of the rule's sentence. A <button> cannot wrap across lines, so this is a span with the button role
 *  (Enter and Space press it, as on a button); its name says which step it opens. */
function Phrase({ on, label, go, children }: { on: boolean; label: string; go: () => void; children: ReactNode }) {
  return (
    <span role="button" tabIndex={0} className={`rules-phrase${on ? " on" : ""}`} aria-current={on ? "step" : undefined} title={`Change: ${label}`}
      onClick={go} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } }}>{children}</span>
  );
}
/** R9: a field the drafter filled and the owner has not changed yet. */
const Suggested = () => <span className="tag rules-suggested">suggested</span>;
const Choice = ({ title, line }: { title: string; line: string }) => (
  <span className="rules-tile-in"><span className="rules-tile-top"><b>{title}</b><span className="rules-dot" aria-hidden="true" /></span><span className="muted rules-tile-meta">{line}</span></span>
);
export const Lock = () => (
  <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" className="rules-lock">
    <path d="M6 11 H18 V20 H6 Z M8.5 11 V8 A3.5 3.5 0 0 1 15.5 8 V11" /></svg>
);

/** B7-8 / B7-4: a number to choose. Quick choices (chips) or a slider for big moves, and - / + for one step. A choice
 *  above `max` (a list's size) is off, with the reason said beside the control by the caller. */
function Steps({ label, value, min, max, unit, onChange, presets, slider = false }: { label: string; value: number; min: number; max: number; unit: string;
  onChange: (v: number) => void; presets?: number[]; slider?: boolean }) {
  const id = `st-${label.replace(/\W+/g, "-").toLowerCase()}`;
  return (
    <div className="rules-stepper" role="group" aria-label={label}>
      <span className="rules-label" id={id}>{label}</span>
      {presets && (
        <span className="chips rules-presets">
          {presets.map((n) => (
            <button key={n} type="button" className="chip-btn rules-preset num" aria-pressed={value === n} disabled={n < min || n > max}
              aria-label={`${n}${unit ? ` ${unit}` : ""}`} onClick={() => onChange(n)}>{n}</button>
          ))}
        </span>
      )}
      <span className="rules-stepper-row">
        <span className="rules-stepper-ctl">
          <button type="button" aria-label={`Fewer: ${label}`} disabled={value <= min} onClick={() => onChange(value - 1)}>−</button>
          <output className="num" aria-live="polite">{value}{unit ? ` ${unit}` : ""}</output>
          <button type="button" aria-label={`More: ${label}`} disabled={value >= max} onClick={() => onChange(value + 1)}>+</button>
        </span>
      </span>
      {slider && min < max && (
        <span className="rules-slider">
          <input type="range" min={min} max={max} step={1} value={value} aria-labelledby={id} aria-valuetext={`${value}${unit ? ` ${unit}` : ""}`}
            onChange={(e) => onChange(Number(e.target.value))} />
          <span className="rules-slider-ends muted num" aria-hidden="true"><span>{min} · sells sooner</span><span>holds longer · {max}</span></span>
        </span>
      )}
    </div>
  );
}

/** A small picture per signal (decoration; the words carry the meaning). Ink only, no colour. */
function SignalPic({ id }: { id: string }) {
  const p: Record<string, ReactNode> = {
    trend_12_1: <><path d="M3 18 L9 13 L13 15 L21 6" /><path d="M17 6 H21 V10" /></>,
    above_200d: <><path d="M3 15 C8 14 14 13 21 12" strokeDasharray="2 3" /><path d="M3 12 L8 8 L13 9 L21 4" /></>,
    near_52w_high: <><path d="M3 5 H21" strokeDasharray="2 3" /><path d="M3 18 L8 12 L12 14 L18 6 L21 6" /></>,
    calm: <path d="M3 12 C6 10 8 14 11 12 C14 10 16 14 19 12 L21 12" />,
  };
  return <svg width="40" height="28" viewBox="0 0 24 20" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">{p[id]}</svg>;
}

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
    mutationFn: () => freeze(id, planSha),
    onSuccess: (r) => {
      if (!r) return;
      void qc.invalidateQueries({ queryKey: ["rules"] });
      void qc.invalidateQueries({ queryKey: ["rule", id] });
      onClose();
      nav(ruleHref(r.rule?.id ?? id));
    },
  });
  const idea = ideasTested !== null ? `It is idea ${ideasTested + 1} of yours; every` : "Every";
  return (
    <Sheet open={open} onClose={onClose} title={`Before ${NAME} tests this`}>
      <p className="rules-label" style={{ marginTop: 0 }}>Your rule, as it will be written down</p>
      <blockquote className="rules-quote">“{sentence(fields)}”</blockquote>
      <p className="rules-label">The idea</p>
      <blockquote className="rules-quote">“{why.trim()}”</blockquote>
      {planText && <details className="acc rules-plan"><summary><span className="acc-title">The written test plan, as it will be frozen</span></summary>
        <div className="acc-body"><pre className="rules-plantext">{planText}</pre></div></details>}
      <p className="rules-label">What the test will judge (fixed for every rule)</p>
      <p style={{ marginTop: 4 }}>The result after costs against the same amount in SPY, on ten years of past prices. The last part of those years is kept unseen.</p>
      <fieldset className="rules-ticks">
        <legend className="rules-label">What you agree to</legend>
        <label><input type="checkbox" checked={a} onChange={(e) => setA(e.target.checked)} data-autofocus="" />
          <span>After the test this rule cannot be edited. A changed rule is a new rule and a new test.</span></label>
        <label><input type="checkbox" checked={b} onChange={(e) => setB(e.target.checked)} />
          <span>This uses 1 of my {bud?.limit ?? 3} tests this month{bud ? ` (${bud.left} left)` : ""}. {idea} test raises the pass mark for all my ideas.</span></label>
      </fieldset>
      {go.isError && <p className="loss" role="alert">Not frozen: {freezeError(go.error)}. Nothing was used.</p>}
      {go.data === null && <p className="loss" role="alert">Freezing needs the rule storage, which is not ready yet. Nothing was used; your draft is kept.</p>}
      {blocker && <p className="muted" role="status">{blocker}</p>}
      <div className="rule-sheet-actions">
        <button type="button" onClick={onClose}>Keep as draft</button>
        <button type="button" className="primary" disabled={!a || !b || !!blocker || go.isPending} onClick={() => go.mutate()}>
          {go.isPending ? "Freezing…" : "Freeze and run the test"}</button>
      </div>
      {(!a || !b) && !blocker && <p className="muted rules-note" style={{ textAlign: "right" }}>Tick both to freeze.</p>}
    </Sheet>
  );
}
