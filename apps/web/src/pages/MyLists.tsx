// M5 S69 (#97): 'My lists', built to the approved board 10 / 10m (design canvas, docs/design/v3/gen/mylists.py), now the
// one copy in Rules › Lists (#1601, #1602: the retired Strategy page's copy is gone). The owner types or pastes any US
// tickers; each one is checked by kb_check_ticker and shows accepted or refused with the server's reason. Only accepted
// tickers are saved. Server text (reasons, names) is always rendered as plain text.
import { listAsNewRule } from "../profiles/builder/paths";
import { Cross, Go } from "../components/Signs";
import { Back } from "../components/Back";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { useAnnounce } from "../lib/a11y";
import { ListCard, ListLoading, ListRow, SectionHead, StateCard } from "../components/Cards";
import { HueIcon } from "../components/HueIcon";
import { Sheet } from "../components/Sheet";
import { StockBadge } from "../components/StockBadge";
import { TileStack } from "../components/TileStack";
import { groupLook, hueOf } from "../lib/hues";
import { companyName, searchCompanies } from "../lib/companies";
import { outside, outsideWords } from "../profiles/custom/universe";
import { checkWords, fitLine, fitShort, historySymbols, type ListEditor } from "../lib/hooks/useLists";
import { Link } from "react-router-dom";
import { StockSummary } from "../components/StockSummary";
import { MAX_NAME, MAX_TICKERS, isMissingFunction, rpcErrorText, saveBlocker, savedSymbols, type Item } from "../lib/tickers";
import { ListHistory } from "./ListHistory";
import { FILTERS_ON, LIST_EDIT_NOTE } from "../lib/ruleWords";
import { NAME } from "../brand/brand";
import { VIEW_ICON } from "../lib/rulesview";
import { LIST_MIN as RULE_LIST_MIN } from "../lib/rules";
import "./lists.css";

const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : "s"}`;

const NotRead = ({ ed }: { ed: ListEditor }) => (
  <StateCard icon="warn" tone="amber" title="Couldn't load your saved lists" action={<button type="button" onClick={() => { void ed.lists.refetch(); }}>Try again</button>}>{rpcErrorText(ed.lists.error)}</StateCard>);
/** Rules › Lists: New list, then each saved list as a row that opens its editor (clean-up of 22 Dec 2026). */
export function ListsPage({ ed }: { ed: ListEditor }) {
  const [filters, setFilters] = useState(false);
  const missing = ed.lists.isError && isMissingFunction(ed.lists.error);
  return (
    <>
      <Link to="/rule/lists?new=1" className="btn rules-btn primary rv-main"><svg className="lc-ic" width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5 V19 M5 12 H19" /></svg>New list</Link>
      <SectionHead count={ed.saved.length || undefined}>My lists</SectionHead>
      {ed.lists.isPending ? <ListLoading rows={2} label="Loading your lists" />
        : missing ? <StateCard title="Saved lists are not ready yet">Saved lists need a database update that isn't applied yet. You can still check tickers and use them.</StateCard>
        : ed.lists.isError && !ed.saved.length ? <NotRead ed={ed} />
        : !ed.saved.length ? <StateCard title="No lists yet">Your own tickers. A rule may buy only from the list it picks. Type a stock and {NAME} checks it.</StateCard>
        : <ListCard label="Saved lists">{ed.saved.map((l) => {
          const syms = savedSymbols(l), look = groupLook("", syms), used = ed.usedBy?.(l.name) ?? null;
          return <ListRow key={l.name} to={`/rule/lists?list=${encodeURIComponent(l.name)}`} testID="saved-list" title={l.name}
            lead={<span className={`lc-chip rv-hue ${look.hue}`} aria-hidden="true"><HueIcon name={look.icon} size={20} /></span>}
            sub={<><span className="num">{plural(syms.length, "stock")} · {fitShort(syms)}</span>{used && <span className="rv-used">{used}</span>}<span className="sr-only">. {syms.join(", ")}</span>
              {syms.length > 0 && <TileStack symbols={syms} className="kb-lstack" />}</>} />;
        })}</ListCard>}
      <ListCard label="Safety filters">
        <ListRow icon={VIEW_ICON.lock} tone="green" title="Safety filters always on" sub="Tradable, enough volume, $5 or more" onPress={() => setFilters(true)} />
      </ListCard>
      <Sheet open={filters} onClose={() => setFilters(false)} title="Safety filters always on"><p style={{ margin: 0 }}>{FILTERS_ON}</p></Sheet>
    </>
  );
}

/** One list's editor, a step of its own; the same editor as before, without the lists above it. `name`: the list the address
 *  asks for; `onGone`: it was deleted. */
export function ListEditorPage({ ed, name, onGone }: { ed: ListEditor; name: string | null; onGone: () => void }) {
  const { t } = ed;
  const blocker = saveBlocker(ed.name, ed.items);
  const canSave = !blocker && !ed.same && ed.save.kind !== "saving";
  const listsMissing = ed.lists.isError && isMissingFunction(ed.lists.error);
  const saveNote = ed.save.kind === "error" ? ed.save.text
    : ed.save.kind === "saved" ? (ed.same ? "Saved. Refused tickers were left out." : "Saved.")
    : ed.same ? "Saved lists stay here for next time."
    : blocker ?? (t.refused.length ? `Saves the ${t.accepted.length} accepted. Refused tickers are left out.` : `Saves ${plural(t.accepted.length, "ticker")}.`);
  const good = t.accepted.map((i) => i.symbol), never = outside(good);
  const [about, setAbout] = useState<string | null>(null);
  const said = useAnnounce(ed.items, checkWords);
  const have = new Set(ed.items.map((i) => i.symbol));
  const q = ed.draft.trim();
  const hits = q.length >= 2 && !t.full && !/[,;|]/.test(q) ? searchCompanies(q, 6).filter((h) => !have.has(h.symbol)) : [];
  const waiting = name !== null && ed.cur?.name !== name && ed.landed === null;
  const had = useRef(false);
  useEffect(() => { if (ed.cur) had.current = true; else if (had.current && ed.isNew && name !== null) { had.current = false; onGone(); } }, [ed.cur, ed.isNew]); // eslint-disable-line react-hooks/exhaustive-deps
  const back = (title?: ReactNode) => <Back to="/rule/lists" label="My lists">{title}</Back>;
  if (waiting && ed.lists.isPending) return <>{back()}<ListLoading rows={4} label="Loading your lists" /></>;
  if (waiting && ed.lists.isError && !listsMissing && !ed.saved.some((l) => l.name === name)) return <>{back(<h1 className="page-title">{name}</h1>)}<NotRead ed={ed} /></>;
  if (waiting && !ed.saved.some((l) => l.name === name)) return <>{back(<h1 className="page-title">{name}</h1>)}<StateCard title="This list is not saved here">It may have been renamed or deleted.</StateCard></>;
  return (
    <section aria-labelledby="ml-h" className="kb-ml">
      {back(<h1 id="ml-h" className="page-title">{ed.isNew ? "New list" : ed.cur?.name ?? ed.name}</h1>)}
      {listsMissing && <span className="muted" style={{ fontSize: "var(--t-sm)" }}>Saved lists need a database update that isn't applied yet. You can still check tickers and use them.</span>}
      {ed.lists.isError && !listsMissing && <span className="loss" role="alert" style={{ fontSize: "var(--t-sm)" }}>Couldn't load your saved lists: {rpcErrorText(ed.lists.error)}</span>}

      {/* B7-11 (#1628): the editor says which list it edits; #1943: in the list's own hue, with how full it is */}
      <div className={`kb-ml-edit ${t.total ? hueOf(ed.items.map((i) => i.symbol)) : ""}`}>
      <div className="kb-ml-edithead">
        <b className="kb-ml-editing">{ed.isNew ? "Not saved yet" : "Its stocks"}</b>
        <span className={`num kb-ml-count${t.full ? " kb-warn" : ""}`} aria-live="polite">{t.total} of {MAX_TICKERS} tickers</span>
      </div>
      <span className="kb-ml-bar" aria-hidden="true"><i style={{ transform: `scaleX(${Math.min(1, t.total / MAX_TICKERS)})` }} /></span>
      <div className="kb-ml-field">
        <label htmlFor="ml-name" className="kb-ml-label">List name</label>
        <span className="kb-search"><input id="ml-name" type="text" value={ed.name} maxLength={MAX_NAME} placeholder="e.g. AI infrastructure" autoComplete="off"
          onChange={(e) => ed.setName(e.target.value)} /></span>
      </div>
      {ed.cur && ed.usedBy?.(ed.cur.name) && <p className="muted kb-ml-used" style={{ margin: 0, fontSize: "var(--t-sm)" }}>{ed.usedBy(ed.cur.name)}. {LIST_EDIT_NOTE}</p>}

      <div className="kb-ml-field">
        <label htmlFor="ml-add" className="kb-ml-label">Add stocks</label>
        <div className="kb-row kb-ml-addrow">
          <span className="kb-search"><input id="ml-add" type="text" value={ed.draft} disabled={t.full} autoCapitalize="none" autoComplete="off" spellCheck={false}
            aria-describedby="ml-help" aria-controls={hits.length ? "ml-sugg" : undefined} placeholder={t.full ? `Full: ${MAX_TICKERS} tickers` : "A company or ticker, or paste: NVDA, PLTR"}
            onChange={(e) => ed.setDraft(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); ed.commit(); } }} /></span>
          <button type="button" onClick={ed.commit} disabled={t.full || !ed.draft.trim()}>Add</button>
        </div>
        {/* B7-10 / C7-8 (#1627, #1616): names and tickers that match, to tap; anything else still goes to the check */}
        {hits.length > 0 && (
          <ul id="ml-sugg" className="kb-sugg" aria-label="Matching companies">
            {hits.map((h) => (
              <li key={h.symbol}><button type="button" className="kb-sugg-row" onClick={() => ed.addSymbol(h.symbol)} aria-label={`Add ${h.symbol}, ${h.name}`}>
                <StockBadge symbol={h.symbol} size={28} /><span className="num kb-chip-sym">{h.symbol}</span><span className="muted kb-sugg-name">{h.name}</span>
                <span aria-hidden="true" className="kb-sugg-add">+</span></button></li>
            ))}
          </ul>
        )}
        <span id="ml-help" className={t.full || ed.msg ? "kb-warn" : "muted"} style={{ fontSize: "var(--t-cap)" }} role="status">
          {t.full ? `This list is full: ${MAX_TICKERS} tickers is the most ${NAME} can scan in time. Remove one to add another.`
            : ed.msg ?? "Type a company's name or its ticker and tap it, or paste many tickers at once. Each one is checked as you add it."}
        </span>
      </div>

      {ed.items.length > 0 ? (
        <ul className="kb-chips" aria-label="Tickers in this list">
          {ed.items.map((i) => <Chip key={i.symbol} item={i} onDrop={() => ed.drop(i.symbol)} onRetry={() => ed.retry(i.symbol)} onInfo={() => setAbout(i.symbol)} open={about === i.symbol} />)}
        </ul>
      ) : <span className="muted kb-ml-empty">{`No tickers yet. A rule's list needs at least as many stocks as the rule holds (${RULE_LIST_MIN} to 30).`}</span>}
      {ed.removed && (
        <div className="kb-undo" role="status">
          <span>Removed {ed.removed.item.symbol}</span>
          <button type="button" className="linkbtn" onClick={ed.undo}>Undo</button>
        </div>
      )}
      {/* Each check and its answer is said once, politely (#327); the tally below is for the eye. */}
      <span id="ml-said" className="sr-only" role="status">{said}</span>
      <span className="num muted" style={{ fontSize: "var(--t-sm)" }}>
        {!t.total ? "Nothing added yet" : `${t.accepted.length} accepted${t.refused.length ? ` · ${t.refused.length} refused` : ""}${t.checking.length ? ` · ${t.checking.length} checking` : ""}${!t.checking.length ? ` · ${fitLine(good)}` : ""}`}
      </span>

      {never.length > 0 && <span className="kb-warn" style={{ fontSize: "var(--t-sm)" }} role="status">{outsideWords(never)}</span>}

      <div className="kb-row">
        <button type="button" className={canSave ? "primary" : undefined} disabled={!canSave} onClick={() => void ed.saveList()}>
          {ed.save.kind === "saving" ? "Saving…" : ed.same ? "Saved" : ed.cur ? "Save changes" : "Save list"}
        </button>
        <span className={`swap ${ed.save.kind === "error" ? "loss" : "muted"}`} style={{ flex: "1 1 200px", fontSize: "var(--t-sm)" }} role={ed.save.kind === "error" ? "alert" : undefined}>{saveNote}</span>
        {ed.cur && !ed.deleteMissing() && ed.del.kind !== "confirm" && ed.del.kind !== "busy" && (
          <button type="button" className="linkbtn" style={{ fontSize: "var(--t-sm)" }} onClick={ed.askDelete}>Delete list</button>
        )}
        {ed.cur && (ed.del.kind === "confirm" || ed.del.kind === "busy") && (
          <span className="kb-row" style={{ gap: "var(--sp-2)", fontSize: "var(--t-sm)" }}>
            <span>Delete “{ed.cur.name}”? A rule already frozen for its test keeps its own copy.</span>
            <button type="button" onClick={() => void ed.deleteList()} disabled={ed.del.kind === "busy"}>{ed.del.kind === "busy" ? "Deleting…" : "Delete"}</button>
            <button type="button" className="linkbtn" onClick={ed.cancelDelete}>Keep it</button>
          </span>
        )}
      </div>
      {/* B7-11: after a save, the next step: a rule from this list (the builder opens with it chosen) */}
      {ed.save.kind === "saved" && ed.cur && !outside(savedSymbols(ed.cur)).length && (savedSymbols(ed.cur).length >= RULE_LIST_MIN
        ? <p className="kb-ml-next"><Link to={listAsNewRule(ed.cur.name)} className="btn rules-btn primary">Use in a new rule<Go /></Link></p>
        : <p className="kb-ml-next muted" role="status">Too small for a rule yet: add {RULE_LIST_MIN - savedSymbols(ed.cur).length} more.</p>)}
      {ed.cur && <ListHistory symbols={historySymbols(ed.cur).filter((s) => !outside([s]).length)} asked={ed.asked ?? null} />}
      {ed.cur && ed.deleteMissing() && <span className="muted" style={{ fontSize: "var(--t-sm)" }}>Deleting a list needs a database update that isn't applied yet. The list stays saved.</span>}
      {ed.del.kind === "error" && <span className="loss" role="alert" style={{ fontSize: "var(--t-sm)" }}>{ed.del.text}</span>}

      <Sheet hold="half" open={about !== null} onClose={() => setAbout(null)} title={about ?? ""}>
        {about && <>{companyName(about) !== about && <p className="muted" style={{ marginTop: 0 }}>{companyName(about)}</p>}<StockSummary symbol={about} /></>}
      </Sheet>

      </div>
      <div className="kb-ml-lock">
        <span style={{ flex: "none", marginTop: "var(--sp-hair)" }}><LockIcon /></span>
        <span><b style={{ color: "var(--ink)", fontWeight: 600 }}>Safety filters always on.</b> {FILTERS_ON}</span>
      </div>
    </section>
  );
}

function Chip({ item: i, onDrop, onRetry, onInfo, open = false }: { item: Item; onDrop: () => void; onRetry: () => void; onInfo?: () => void; open?: boolean }) {
  const remove = (
    <button type="button" className="kb-chip-x" aria-label={`Remove ${i.symbol}`} onClick={onDrop}><Cross /></button>
  );
  if (i.state === "checking")
    return (
      <li className="kb-chip checking" aria-label={`${i.symbol}, checking`}>
        <span className="sk" aria-hidden="true" style={{ width: 28, height: 28, borderRadius: "var(--r-pill)", flex: "none" }} />
        <span className="num kb-chip-sym muted">{i.symbol}</span>
        <span className="sk" aria-hidden="true" style={{ width: 74, height: 12, borderRadius: "var(--r-tag)", flex: "none" }} />
        <span className="muted" style={{ fontSize: "var(--t-cap)" }}>checking</span>
      </li>
    );
  if (i.state === "accepted") {
    const nm = i.name || (companyName(i.symbol) !== i.symbol ? companyName(i.symbol) : "");
    return (
      <li className="kb-chip ok" aria-label={`${i.symbol}${nm ? `, ${nm}` : ""}, accepted`}>
        {/* Named by the words on it (ticker, company), then what it does: the name must contain the visible text. */}
        <button type="button" className="kb-chip-info" aria-haspopup="dialog" aria-expanded={open} onClick={onInfo}>
          <StockBadge symbol={i.symbol} size={44} whole />
          <span className="num kb-chip-sym">{i.symbol}</span>
          {nm && <span className="kb-chip-name muted">{nm}</span>}
          <span className="sr-only">, about this stock</span>
        </button>
        {remove}
      </li>
    );
  }
  const slow = i.state === "slow";
  const why = slow ? "No checker has answered yet. Try again in a minute." : i.reason ?? "";
  return (
    <li className={`kb-chip ${slow ? "slow" : "no"}`} aria-label={slow ? `${i.symbol}, waiting for the checker` : `${i.symbol}, refused: ${why}`}>
      {!slow && <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="var(--loss)" strokeWidth="2.2" aria-hidden="true" style={{ flex: "none" }}><circle cx="12" cy="12" r="8.5" /><path d="M6 18 L18 6" /></svg>}
      <span className="num kb-chip-sym">{i.symbol}</span>
      <span className="kb-chip-why" title={why}>{slow ? "Waiting for the checker" : i.state === "error" ? `Not checked · ${why}` : `Refused · ${why}`}</span>
      {(slow || i.state === "error") && <button type="button" className="linkbtn" style={{ fontSize: "var(--t-cap)" }} onClick={onRetry} aria-label={`Retry the check of ${i.symbol}`}>Retry</button>}
      {remove}
    </li>
  );
}

/** The padlock beside the safety-filter note. */
const LockIcon = () => (
  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="var(--gain)" strokeWidth="2" aria-hidden="true"><rect x="5" y="11" width="14" height="10" rx="2" /><path d="M8 11 V8 a4 4 0 0 1 8 0 V11" /></svg>
);
