// M5 S69 (#97): 'My lists', built to the approved board 10 / 10m (design canvas, docs/design/v3/gen/mylists.py), now the
// one copy in Rules › Lists (#1601, #1602: the retired Strategy page's copy is gone). The owner types or pastes any US
// tickers; each one is checked by kb_check_ticker and shows accepted or refused with the server's reason. Only accepted
// tickers are saved. Server text (reasons, names) is always rendered as plain text.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useAnnounce } from "../lib/a11y";
import { ListCard, ListLoading, ListRow, SectionHead, StateCard } from "../components/Cards";
import { HueIcon } from "../components/HueIcon";
import { Sheet } from "../components/Sheet";
import { StockBadge } from "../components/StockBadge";
import { TileStack } from "../components/TileStack";
import { groupLook, hueOf } from "../lib/hues";
import { companyName, searchCompanies } from "../lib/companies";
import { Link } from "react-router-dom";
import { StockSummary } from "../components/StockSummary";
import { api } from "../lib/api";
import {
  DB_UPDATE, MAX_NAME, MAX_TICKERS, NOT_A_TICKER, POLL_LIMIT_MS, POLL_MS, addable, isMissingFunction, itemFromCheck, checkGate,
  itemFromSaved, listWords, looksLikeTicker, needsCheck, parseTickers, rpcErrorText, saveBlocker, savedSymbols, tally,
  type Item, type SavedList,
} from "../lib/tickers";
import { ListHistory } from "./ListHistory";
import { NAME } from "../brand/brand";
import { VIEW_ICON } from "../lib/rulesview";
import { ENTER_MAX, LIST_MIN as RULE_LIST_MIN, listFit, usedByLine } from "../lib/rules";
import { library } from "../lib/rulesApi";
import "./lists.css";

const NEW = "\u0000new";
/** Set once kb_delete_ticker_list answered "does not exist" (database update not applied yet); kept for the session. */
let deleteMissing = false;
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
/** B7-12 (#1629): how long "Removed AAPL · Undo" stays. */
export const UNDO_MS = 5000;

/** B7-10 (#1627): a company typed by name ("Nvidia", "general motors") becomes its ticker when the shipped names know it
 *  and the words are not already a known ticker; anything else is kept as typed, for the ticker check. */
export function resolveTyped(raw: string): string | null {
  const t = raw.trim().replace(/^\$/, "");
  if (!t) return null;
  if (companyName(t.toUpperCase()) !== t.toUpperCase()) return t.toUpperCase(); // a shipped ticker
  if (t.length <= 4 && looksLikeTicker(t.toUpperCase())) return null; // short and ticker-shaped: a ticker, kept as typed
  const hit = searchCompanies(t, 1)[0];
  return hit && hit.name.toLowerCase().includes(t.toLowerCase()) ? hit.symbol : null;
}
/** B7-11 (#1628): a list's fit for a rule, in a few words for its row. */
export const fitShort = (n: number) => (n < RULE_LIST_MIN ? `needs ${RULE_LIST_MIN - n} more for a rule` : `ready for a rule (up to ${Math.min(n, ENTER_MAX)})`);

export type ListEditor = ReturnType<typeof useListEditor>;

/** All of the list editor's state (My lists, /rule/lists). N7-4 (#1603): it edits the owner's saved lists only
 *  (kb_save_ticker_list, kb_delete_ticker_list); the retired day rules' draft it once also wrote into is gone. */
export function useListEditor(active = true) {
  const qc = useQueryClient();
  const lists = useQuery({ queryKey: ["tickerLists"], queryFn: api.tickerLists, enabled: active, staleTime: 60_000, refetchOnWindowFocus: false,
    retry: (n, e) => !isMissingFunction(e) && n < 1 });
  // C7-13 (#1676): which rules pick from each list (the library is cached; the builder reads the same)
  const ruleLib = useQuery({ queryKey: ["rules"], queryFn: library, enabled: active, staleTime: 30_000, refetchOnWindowFocus: false });
  const [sel, setSel] = useState<string>(NEW);
  const [name, setName] = useState("");
  const [items, setItems] = useState<Item[]>([]);
  const [draft, setDraft] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [save, setSave] = useState<{ kind: "idle" | "saving" | "saved" } | { kind: "error"; text: string }>({ kind: "idle" });
  const [del, setDel] = useState<{ kind: "idle" | "confirm" | "busy" } | { kind: "error"; text: string }>({ kind: "idle" });
  // #1015: the tickers of the last save, so the history question is put once for that save
  const [asked, setAsked] = useState<{ at: number; symbols: string[] } | null>(null);
  // B7-12: the last ticker removed, for Undo
  const [removed, setRemoved] = useState<{ item: Item; at: number } | null>(null);
  useEffect(() => {
    if (!removed) return;
    const t = setTimeout(() => setRemoved(null), UNDO_MS);
    return () => clearTimeout(t);
  }, [removed]);
  const [, force] = useState(0);
  const touched = useRef(false);
  const alive = useRef(true);
  const started = useRef(new Set<string>());
  useEffect(() => () => { alive.current = false; }, []);

  const settle = (symbol: string, next: Item) =>
    alive.current && setItems((xs) => xs.map((x) => (x.symbol === symbol && (x.state === "checking" || x.state === "slow") ? next : x)));

  // Check every ticker that needs it: kb_check_ticker (owner-only; today's answer or a pending row), then, while
  // pending, the checker on Vercel. With no answer yet, ask kb_check_ticker again every 2 s (the Mac worker may answer);
  // after about 10 s say "Waiting for the checker", with Retry. At most 5 tickers are checked at once.
  async function check(symbol: string) {
    try {
      let c = await checkGate(async () => {
        const first = await api.checkTicker(symbol);
        if (first?.status !== "pending" || !alive.current) return first;
        return (await api.runTickerCheck(symbol).catch(() => null)) ?? first;
      });
      const t0 = Date.now();
      for (;;) {
        if (!alive.current) return;
        if (c?.status !== "pending") { settle(symbol, itemFromCheck({ ...c, symbol })); return; }
        if (Date.now() - t0 >= POLL_LIMIT_MS) { settle(symbol, { symbol, state: "slow" }); return; }
        await sleep(POLL_MS);
        c = await api.checkTicker(symbol);
      }
    } catch (e) {
      settle(symbol, { symbol, state: "error", reason: isMissingFunction(e) ? DB_UPDATE : rpcErrorText(e) });
    } finally { started.current.delete(symbol); }
  }
  useEffect(() => {
    for (const s of needsCheck(items)) if (!started.current.has(s)) { started.current.add(s); void check(s); }
  }, [items]); // eslint-disable-line react-hooks/exhaustive-deps

  const t = tally(items);

  const change = (fn: () => void) => { touched.current = true; setSave({ kind: "idle" }); setDel({ kind: "idle" }); fn(); };
  function add(raw: string) {
    const { add: fresh, overflow } = addable(items.map((i) => i.symbol), parseTickers(raw));
    setMsg(overflow ? `${overflow} left out: a list holds at most ${MAX_TICKERS} tickers.` : null);
    if (!fresh.length) return;
    change(() => setItems((xs) => [...xs, ...fresh.map((s): Item => (looksLikeTicker(s) ? { symbol: s, state: "checking" } : { symbol: s, state: "refused", reason: NOT_A_TICKER }))]));
  }
  const saved = lists.data?.lists ?? [];
  const cur = saved.find((l) => l.name === sel) ?? null;
  const okSyms = t.accepted.map((i) => i.symbol);
  const same = !!cur && cur.name === name.trim() && !t.refused.length && !t.checking.length
    && savedSymbols(cur).sort().join() === [...okSyms].sort().join();

  return {
    lists, saved, sel, cur, name, items, draft, msg, save, del, t, same, isNew: sel === NEW, asked, removed,
    /** C7-13: "Used by: 12-month leaders (draft)" for a saved list, or null */
    usedBy: (list: string) => usedByLine(ruleLib.data?.rules ?? [], list),
    deleteMissing: () => deleteMissing,
    pick(l: SavedList | null) {
      change(() => {
        started.current.clear();
        setSel(l ? l.name : NEW); setName(l ? l.name : ""); setDraft(""); setMsg(null); setAsked(null);
        setItems(l ? l.symbols.map(itemFromSaved) : []);
      });
    },
    setName: (v: string) => change(() => setName(v.slice(0, MAX_NAME))),
    setDraft(v: string) {
      // Typing a separator (or pasting a list) adds what came before it; the unfinished last word stays in the box.
      if (!/[\s,;|]/.test(v)) { setDraft(v); return; }
      // B7-10: a company name with spaces ("general motors") stays in the box while the shipped names match it
      if (!/[,;|]/.test(v) && v.trim().split(/\s+/).length <= 4 && nameHit(v) && !looksLikeList(v)) { setDraft(v); return; }
      const parts = v.split(/[\s,;|]+/);
      const tail = /[\s,;|]$/.test(v) ? "" : parts.pop() ?? "";
      add(parts.join(" "));
      setDraft(tail);
    },
    commit() {
      // B7-10: one name or ticker typed: the company it names, when the shipped names know it
      const one = !/[,;|]/.test(draft) ? resolveTyped(draft) : null;
      add(one ?? draft); setDraft("");
    },
    /** B7-10: a suggestion tapped */
    addSymbol(symbol: string) { add(symbol); setDraft(""); },
    drop: (symbol: string) => change(() => {
      const item = items.find((x) => x.symbol === symbol);
      if (item) setRemoved({ item, at: items.indexOf(item) });
      setItems((xs) => xs.filter((x) => x.symbol !== symbol));
    }),
    undo() {
      if (!removed) return;
      const { item, at } = removed;
      setRemoved(null);
      change(() => setItems((xs) => (xs.some((x) => x.symbol === item.symbol) ? xs : [...xs.slice(0, at), item, ...xs.slice(at)])));
    },
    retry: (symbol: string) => change(() => setItems((xs) => xs.map((x) => (x.symbol === symbol ? { symbol, state: "checking" } : x)))),
    async saveList() {
      if (saveBlocker(name, items)) return;
      const nm = name.trim();
      setSave({ kind: "saving" });
      try {
        await api.saveTickerList(nm, okSyms);
        if (!alive.current) return;
        touched.current = true;
        setSel(nm); setName(nm);
        setItems((xs) => xs.filter((x) => x.state === "accepted"));
        setSave({ kind: "saved" });
        setAsked({ at: Date.now(), symbols: t.accepted.filter((i) => !i.inCatalogue).map((i) => i.symbol) });
        await qc.invalidateQueries({ queryKey: ["tickerLists"] });
      } catch (e) { if (alive.current) setSave({ kind: "error", text: rpcErrorText(e) }); }
    },
    askDelete: () => setDel({ kind: "confirm" }),
    cancelDelete: () => setDel({ kind: "idle" }),
    async deleteList() {
      if (!cur) return;
      setDel({ kind: "busy" });
      try {
        await api.deleteTickerList(cur.name);
        if (!alive.current) return;
        setDel({ kind: "idle" });
        await qc.invalidateQueries({ queryKey: ["tickerLists"] });
        setSel(NEW);
      } catch (e) {
        if (isMissingFunction(e)) { deleteMissing = true; setDel({ kind: "idle" }); force((n) => n + 1); }
        else if (alive.current) setDel({ kind: "error", text: rpcErrorText(e) });
      }
    },
  };
}

/** Whether the shipped names have a company whose name contains these words ("general mo"). */
const nameHit = (v: string) => { const t = v.trim().toLowerCase(); return t.length >= 2 && searchCompanies(t, 3).some((h) => h.name.toLowerCase().includes(t)); };
/** Several tickers pasted at once ("NBIS CRWV FSLY"): every word looks like a ticker and none is a company's name. */
const looksLikeList = (v: string) => {
  const ws = v.trim().split(/\s+/);
  return ws.length > 1 && ws.every((w) => looksLikeTicker(w.toUpperCase()) && w.length <= 5) && !searchCompanies(v.trim(), 1).some((h) => h.name.toLowerCase().includes(v.trim().toLowerCase()));
};

const XIcon = () => (
  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" aria-hidden="true"><path d="M6 6 L18 18 M18 6 L6 18" strokeLinecap="round" /></svg>
);
/** #1015: a saved list's tickers that need their own history download (catalogue stocks come with the index). */
export const historySymbols = (l: SavedList) =>
  l.symbols.filter((s) => typeof s === "string" || !s.in_catalogue).map((s) => String(typeof s === "string" ? s : s.symbol).toUpperCase());
const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : "s"}`;

/** Rules › Lists: New list, then each saved list as a row that opens its editor (clean-up of 22 Dec 2026). */
export function ListsPage({ ed }: { ed: ListEditor }) {
  const [filters, setFilters] = useState(false);
  const missing = ed.lists.isError && isMissingFunction(ed.lists.error);
  return (
    <>
      <Link to="/rule/lists?new=1" className="btn rules-btn primary rv-main"><span aria-hidden="true">+</span>New list</Link>
      <SectionHead count={ed.saved.length || undefined}>My lists</SectionHead>
      {ed.lists.isPending ? <ListLoading rows={2} label="Loading your lists" />
        : missing ? <StateCard title="Saved lists are not ready yet">Saved lists need a database update that isn't applied yet. You can still check tickers and use them.</StateCard>
        : ed.lists.isError && !ed.saved.length ? <StateCard icon="warn" tone="amber" title="Couldn't load your saved lists" action={<button type="button" onClick={() => { void ed.lists.refetch(); }}>Try again</button>}>{rpcErrorText(ed.lists.error)}</StateCard>
        : !ed.saved.length ? <StateCard title="No lists yet">Your own tickers. A rule may buy only from the list it picks. Type any US stock and {NAME} checks it.</StateCard>
        : <ListCard label="Saved lists">{ed.saved.map((l) => {
          const syms = savedSymbols(l), look = groupLook("", syms), used = ed.usedBy?.(l.name) ?? null;
          return <ListRow key={l.name} to={`/rule/lists?list=${encodeURIComponent(l.name)}`} testID="saved-list" title={l.name}
            lead={<span className={`lc-chip rv-hue ${look.hue}`} aria-hidden="true"><HueIcon name={look.icon} size={20} /></span>}
            sub={<><span className="num">{plural(syms.length, "stock")} · {fitShort(syms.length)}</span>{used && <span className="rv-used">{used}</span>}<span className="sr-only">. {syms.join(", ")}</span>
              {syms.length > 0 && <TileStack symbols={syms} className="kb-lstack" />}</>} />;
        })}</ListCard>}
      <ListCard label="Safety filters">
        <ListRow icon={VIEW_ICON.lock} tone="green" title="Safety filters always on" sub="Tradable, enough volume, $5 or more" onPress={() => setFilters(true)} />
      </ListCard>
      <Sheet open={filters} onClose={() => setFilters(false)} title="Safety filters always on"><p style={{ margin: 0 }}>{FILTERS}</p></Sheet>
    </>
  );
}
const FILTERS = "Every ticker must be tradable at the broker, trade enough each day, have a tight spread, cost $5 or more and have enough history. These cannot be switched off.";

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
  const [about, setAbout] = useState<string | null>(null);
  const said = useAnnounce(ed.items, checkWords);
  const have = new Set(ed.items.map((i) => i.symbol));
  const q = ed.draft.trim();
  const hits = q.length >= 2 && !t.full && !/[,;|]/.test(q) ? searchCompanies(q, 6).filter((h) => !have.has(h.symbol)) : [];
  const waiting = name !== null && ed.cur?.name !== name && ed.save.kind !== "saved";
  const had = useRef(false);
  useEffect(() => { if (ed.cur) had.current = true; else if (had.current && ed.isNew && name !== null) { had.current = false; onGone(); } }, [ed.cur, ed.isNew]); // eslint-disable-line react-hooks/exhaustive-deps
  const back = <p className="rules-back"><Link to="/rule/lists">‹ My lists</Link></p>;
  if (waiting && ed.lists.isPending) return <>{back}<ListLoading rows={4} label="Loading your lists" /></>;
  if (waiting && !ed.saved.some((l) => l.name === name)) return <>{back}<h1 className="page-title">{name}</h1><StateCard title="This list is not saved here">It may have been renamed or deleted.</StateCard></>;
  return (
    <section aria-labelledby="ml-h" className="kb-ml">
      {back}
      <h1 id="ml-h" className="page-title">{ed.isNew ? "New list" : ed.cur?.name ?? ed.name}</h1>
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
      {ed.cur && ed.usedBy?.(ed.cur.name) && <p className="muted kb-ml-used" style={{ margin: 0, fontSize: "var(--t-sm)" }}>{ed.usedBy(ed.cur.name)}. A change here reaches a draft; a frozen rule keeps the list it was tested with.</p>}

      <div className="kb-ml-field">
        <label htmlFor="ml-add" className="kb-ml-label">Add stocks</label>
        <div className="kb-row kb-ml-addrow">
          <span className="kb-search"><input id="ml-add" type="text" value={ed.draft} disabled={t.full} autoCapitalize="none" autoComplete="off" spellCheck={false}
            aria-describedby="ml-help" aria-controls={hits.length ? "ml-sugg" : undefined} placeholder={t.full ? `Full: ${MAX_TICKERS} tickers` : "A company or ticker, or paste: NBIS, CRWV"}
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
        {!t.total ? "Nothing added yet" : `${t.accepted.length} accepted${t.refused.length ? ` · ${t.refused.length} refused` : ""}${t.checking.length ? ` · ${t.checking.length} checking` : ""}${!t.checking.length ? ` · ${listFit(t.accepted.length)}` : ""}`}
      </span>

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
      {ed.save.kind === "saved" && ed.cur && (savedSymbols(ed.cur).length >= RULE_LIST_MIN
        ? <p className="kb-ml-next"><Link to={`/rule/rules/new?list=${encodeURIComponent(ed.cur.name)}`} className="btn rules-btn primary">Use in a new rule ›</Link></p>
        : <p className="kb-ml-next muted" role="status">Too small for a rule yet: add {RULE_LIST_MIN - savedSymbols(ed.cur).length} more.</p>)}
      {ed.cur && <ListHistory symbols={historySymbols(ed.cur)} asked={ed.asked ?? null} />}
      {ed.cur && ed.deleteMissing() && <span className="muted" style={{ fontSize: "var(--t-sm)" }}>Deleting a list needs a database update that isn't applied yet. The list stays saved.</span>}
      {ed.del.kind === "error" && <span className="loss" role="alert" style={{ fontSize: "var(--t-sm)" }}>{ed.del.text}</span>}

      <Sheet open={about !== null} onClose={() => setAbout(null)} title={about ?? ""}>
        {about && <>{companyName(about) !== about && <p className="muted" style={{ marginTop: 0 }}>{companyName(about)}</p>}<StockSummary symbol={about} /></>}
      </Sheet>

      </div>
      <div className="kb-ml-lock">
        <span style={{ flex: "none", marginTop: "var(--sp-hair)" }}><LockIcon /></span>
        <span><b style={{ color: "var(--ink)", fontWeight: 600 }}>Safety filters always on.</b> {FILTERS}</span>
      </div>
    </section>
  );
}

/** What is said when tickers are added or a check is answered (#327). */
function checkWords(changed: Item[]): string {
  const started = changed.filter((i) => i.state === "checking").map((i) => i.symbol);
  const answers = changed.filter((i) => i.state !== "checking").map((i) =>
    i.state === "accepted" ? `${i.symbol} accepted.`
    : i.state === "slow" ? `${i.symbol}: no checker has answered yet. Try again in a minute.`
    : i.state === "error" ? `${i.symbol} not checked: ${i.reason ?? ""}`.trim()
    : `${i.symbol} refused: ${i.reason ?? ""}`.trim());
  return [...(started.length ? [`Checking ${listWords(started)}.`] : []), ...answers].join(" ");
}

function Chip({ item: i, onDrop, onRetry, onInfo, open = false }: { item: Item; onDrop: () => void; onRetry: () => void; onInfo?: () => void; open?: boolean }) {
  const remove = (
    <button type="button" className="kb-chip-x" aria-label={`Remove ${i.symbol}`} onClick={onDrop}><XIcon /></button>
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
