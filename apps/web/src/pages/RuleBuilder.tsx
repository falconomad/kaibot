// R4 New rule (the five fields of decision 25) and R5 Freeze and test (#1341; audit5 6.7).
// - Five fields from a fixed grammar, the locked panel "kaibo sets these", the required "Why should this work?" line
//   and the live "Your rule in words". There is NO field for price, size, stop or exit, NO Run button and NO number
//   about the future on this screen (no estimated return, no trade count): a draft costs nothing and shows nothing.
// - Desktop: the field cards on the left, the read-back on the right. Phone: one field per step, the read-back last.
// - Drafts save by themselves (the server's storage when it is there, else this device, said so).
// - Freezing is the server's: it writes the written test plan, spends one test of the month's three and makes the
//   rule read-only. The sheet reads the rule back and asks for two ticks first.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useRunCtx } from "../components/Shell";
import { Sheet } from "../components/Sheet";
import { RadioGroup } from "../components/ConfigControls";
import { ListCheck, ListPicker, listHref, useListCheck, useSavedList } from "../components/RuleListPick";
import { ThemeLists } from "../components/ThemePick";
import { freeze, freezeError, library, saveDraft } from "../lib/rulesApi";
import {
  DEFAULT_FIELDS, ENTER_MAX, ENTER_MIN, LIST_MIN, LOCKED_WHY, NAME_MAX, SIGNALS, STAY_MAX, WEEKDAYS, WHY_MAX, autoName, budgetLine, freezeBlocker,
  lockedRows, readBack, sentence, toggleSignal, withEnter, withStay, type Budget, type RuleFields, type StoredRule, type Weekday,
} from "../lib/rules";
import { clock } from "../lib/fmt";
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

type Save = { kind: "idle" } | { kind: "saving" } | { kind: "saved"; at: number; local: boolean } | { kind: "error"; text: string };
const STEPS = ["Picks from", "Looks for", "Holds", "Decides", "Stays out when", "Why, and your rule in words"] as const;

export function RuleBuilder({ rule }: { rule: StoredRule | null }) {
  const { run } = useRunCtx();
  const nav = useNavigate();
  const qc = useQueryClient();
  const phone = usePhone();
  const lib = useQuery({ queryKey: ["rules"], queryFn: library, staleTime: 30_000 });
  const [fields, setFields] = useState<RuleFields>(rule?.fields ?? DEFAULT_FIELDS);
  const [name, setName] = useState(rule?.name ?? "");
  const [why, setWhy] = useState(rule?.why ?? "");
  const [step, setStep] = useState(0);
  const [save, setSave] = useState<Save>({ kind: "idle" });
  const [sheet, setSheet] = useState(false);
  const id = useRef<string | null>(rule?.id ?? null);
  // the last answer of a save: its plan hash is what a freeze must quote (0073), its plan text what R5 reads back
  const [saved, setSaved] = useState<StoredRule | null>(rule);
  const dirty = useRef(false);
  const list = useSavedList(fields.universe === "list" ? fields.list : null);
  const check = useListCheck(fields.universe === "list" ? list : null);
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
  // Saves by itself, 0.8 s after the last change.
  useEffect(() => {
    if (!dirty.current) return;
    // the server takes a list only by its id (0073): wait until the chosen list's id is known, then save
    if (lib.data?.storage && fields.universe === "list" && fields.listId === null) return;
    const t = setTimeout(async () => {
      setSave({ kind: "saving" });
      try {
        const got = await saveDraft(id.current, name.trim() || autoName(fields), fields, why);
        const fresh = id.current !== got.id;
        id.current = got.id;
        setSaved(got);
        dirty.current = false;
        setSave({ kind: "saved", at: Date.now(), local: got.local === true });
        void qc.invalidateQueries({ queryKey: ["rules"] });
        // the address follows the first save; the same builder stays mounted (no reload, no focus lost while typing)
        if (fresh) { qc.setQueryData(["rule", got.id], got); nav(ruleHref(got.id), { replace: true, state: { born: true } }); }
      } catch (e) { setSave({ kind: "error", text: e instanceof Error ? e.message : String(e) }); }
    }, 800);
    return () => clearTimeout(t);
  }, [fields, name, why]); // eslint-disable-line react-hooks/exhaustive-deps

  const storage = lib.data?.storage ?? false;
  // the builder's own check first (it is live), then the server's verdict on the saved draft, then a save in flight
  const blocker = freezeBlocker(fields, why, fields.universe === "list" ? check.info : null, lib.data?.budget ?? null, storage)
    ?? (saved && !saved.local && saved.canFreeze === false ? saved.blockedBy[0] ?? "The server does not allow freezing this draft yet." : null)
    ?? (save.kind === "saving" || dirty.current ? "Saving your last change…" : null)
    ?? (!saved?.planSha && storage ? "Waiting for the written test plan from the server…" : null);
  const menu = lib.data?.menu ?? SIGNALS;
  const words = readBack(fields, check.info);

  const cards: ReactNode[] = [
    <Field key="u" n={1} title="Picks from" hint="Which stocks the rule may buy. Nothing is bought until the rule passes its test and you confirm it.">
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
          { value: "list" as const, label: "One of my lists", content: <Choice title="One of my lists" line={`Every ticker must pass the ticker check; at least ${LIST_MIN} stocks.`} /> }]} />
      {pick === "theme" && <ThemeLists idPrefix="rb-th" picked={themeKeys} onSaved={(nm) => {
        setPick("list"); setFromTheme(nm);
        edit(() => setFields((f) => ({ ...f, universe: "list", list: nm, listId: lib.data?.lists.find((l) => l.name === nm)?.id ?? null })));
      }} />}
      {pick === "list" && <>
        {fromTheme && fields.list === fromTheme && <p className="themes-done" role="status">Saved as your list “{fromTheme}”. <Link to={listHref(fromTheme)}>Edit it in Stock lists ›</Link></p>}
        <ListPicker value={fields.list} onChange={(v) => edit(() => setFields((f) => ({ ...f, list: v, listId: lib.data?.lists.find((l) => l.name === v)?.id ?? null })))} />
        {check.info && <ListCheck items={check.items} info={check.info} retry={check.retry} />}
      </>}
    </Field>,
    <Field key="s" n={2} title="Looks for" hint="Choose one or two. With two, the rule ranks by the first and keeps only stocks that also pass the second.">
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
    <Field key="h" n={3} title="Holds" hint="How many stocks it buys, and how long it keeps one.">
      <div className="rules-steppers">
        <Steps label="Buys from the top" value={fields.enterN} min={ENTER_MIN} max={ENTER_MAX} unit="stocks"
          onChange={(v) => edit(() => setFields((f) => withEnter(f, v)))} />
        <Steps label="Keeps a stock until it falls below rank" value={fields.stayM} min={fields.enterN} max={STAY_MAX} unit=""
          onChange={(v) => edit(() => setFields((f) => withStay(f, v)))} />
      </div>
      <p className="muted rules-note">The keep line is never above the buy line: a stock bought in the top {fields.enterN} stays until it falls below rank {fields.stayM}.</p>
    </Field>,
    <Field key="d" n={4} title="Decides" hint="When the rule looks again.">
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
    <Field key="f" n={5} title="Stays out when" hint="A market filter for new buys.">
      <RadioGroup label="Stays out when" className="rules-choices" optClass="rules-choice" value={fields.filter}
        onChange={(v) => edit(() => setFields((f) => ({ ...f, filter: v })))}
        options={[{ value: "none", label: "Never", content: <Choice title="Never" line="It always picks, whatever the market does." /> },
          { value: "index_trend", label: "When the S&P 500 is below its long average", content: <Choice title="When the S&P 500 is below its long average"
            line="Below its 200-day average it buys nothing new and keeps what it holds." /> }]} />
    </Field>,
  ];
  const whyCard = (
    <Field key="w" n={6} title="Why should this work?" hint="One line, in your words. It goes into the written test plan as the idea being tested; nothing reads it to set the rule.">
      <label className="sr-only" htmlFor="rule-why">Why should this work?</label>
      <textarea id="rule-why" className="rules-why-input" rows={2} maxLength={WHY_MAX} value={why} required aria-required="true"
        placeholder="e.g. Steady leaders keep leading for a few months." onChange={(e) => edit(() => setWhy(e.target.value))} />
      <span className="muted rules-note num">{why.length} of {WHY_MAX}</span>
    </Field>
  );
  const freezeBtn = (
    <div className="rules-freeze">
      <button type="button" className="primary rules-cta" disabled={!!blocker} aria-describedby="freeze-why" onClick={() => setSheet(true)}>Freeze and test…</button>
      <p id="freeze-why" className="muted rules-note">{blocker ?? budgetLine(lib.data?.budget ?? null)}</p>
    </div>
  );
  const readCard = (
    <section className="card rules-read" aria-labelledby="rw-h">
      <h2 id="rw-h">Your rule in words</h2>
      <dl className="rule-lines">{words.map((l) => <div key={l.label}><dt>{l.label}</dt><dd>{l.text}</dd></div>)}</dl>
      {freezeBtn}
    </section>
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

  return (
    <>
      <p className="rules-back"><Link to={RULES}>‹ Rules</Link></p>
      <h1 className="page-title">{rule ? "Draft rule" : "New rule"}</h1>
      <div className="rules-name">
        <label htmlFor="rule-name" className="rules-label">Name</label>
        <input id="rule-name" type="text" value={name} maxLength={NAME_MAX} placeholder={autoName(fields)} autoComplete="off"
          onChange={(e) => edit(() => setName(e.target.value))} />
      </div>
      {status}
      {phone ? (
        <div className="rules-phone">
          <p className="muted rules-step num">Step {step + 1} of {STEPS.length}: {STEPS[step]}</p>
          {step < 5 ? cards[step] : <>{whyCard}{readCard}{locked}</>}
          <div className="rules-stepnav">
            <button type="button" disabled={step === 0} onClick={() => setStep((s) => Math.max(0, s - 1))}>Back</button>
            {step < 5 && <button type="button" className="primary" onClick={() => setStep((s) => s + 1)}>Next: {STEPS[step + 1].split(",")[0]}</button>}
          </div>
        </div>
      ) : (
        <div className="rules-cols">
          <div className="rules-col">{cards}{whyCard}</div>
          <div className="rules-col rules-side">{readCard}{locked}</div>
        </div>
      )}
      {id.current && (
        <FreezeSheet open={sheet} onClose={() => setSheet(false)} id={id.current} planSha={saved?.planSha ?? null} planText={saved?.planText ?? null}
          fields={fields} why={why} blocker={blocker}
          budget={lib.data?.budget ?? null} ideasTested={lib.data?.ideasTested ?? null} />
      )}
    </>
  );
}

function Field({ n, title, hint, children }: { n: number; title: string; hint: string; children: ReactNode }) {
  return (
    <section className="card rules-field" aria-labelledby={`f${n}-h`}>
      <h2 id={`f${n}-h`}><span className="rules-n num" aria-hidden="true">{n}</span>{title}</h2>
      <p className="muted rules-hint">{hint}</p>
      {children}
    </section>
  );
}
const Choice = ({ title, line }: { title: string; line: string }) => (
  <span className="rules-tile-in"><span className="rules-tile-top"><b>{title}</b><span className="rules-dot" aria-hidden="true" /></span><span className="muted rules-tile-meta">{line}</span></span>
);
export const Lock = () => (
  <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" className="rules-lock">
    <path d="M6 11 H18 V20 H6 Z M8.5 11 V8 A3.5 3.5 0 0 1 15.5 8 V11" /></svg>
);

function Steps({ label, value, min, max, unit, onChange }: { label: string; value: number; min: number; max: number; unit: string; onChange: (v: number) => void }) {
  return (
    <div className="rules-stepper" role="group" aria-label={label}>
      <span className="rules-label">{label}</span>
      <span className="rules-stepper-ctl">
        <button type="button" aria-label={`Fewer: ${label}`} disabled={value <= min} onClick={() => onChange(value - 1)}>−</button>
        <output className="num" aria-live="polite">{value}{unit ? ` ${unit}` : ""}</output>
        <button type="button" aria-label={`More: ${label}`} disabled={value >= max} onClick={() => onChange(value + 1)}>+</button>
      </span>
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
