// The rule builder's state, for the web and the native app alike (decision 29; it was pages/RuleBuilder.tsx): the five fields,
// the name and the reason, what the drafter suggested, the save by itself (one at a time, the newest last), the drafter's
// link into the test plan, the list's fit, and the one reason a rule cannot be locked yet. React only: each app gives its
// calls, its device store and what to do when a new rule gets its number. Never a component, never the DOM.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { plainLineWords } from "../plainLine";
import { applyDraft, keyOfEdit, type Draft, type DraftKey } from "../ruleDraft";
import { TEMPLATE_KEYS, type Template } from "../ruleTemplates";
import {
  DEFAULT_FIELDS, LIST_MIN, SIGNALS, autoName, fitToList, freezeBlocker, holdsMax, readBack, ruleFrom, type ListInfo, type RuleFields, type StoredRule,
} from "../rules";
import type { KeyValue, Library, RulesStore } from "../rulesCore";
import { savedSymbols, type Item, type SavedList } from "../tickers";

/** Whether the drafter's use is in the saved rule's test plan yet (R9). */
export type DraftLink = { kind: "none" } | { kind: "pending"; loggedId: string } | { kind: "linked" } | { kind: "off"; loggedId: string } | { kind: "error"; loggedId: string };

export type DraftSave = { kind: "idle" } | { kind: "saving" } | { kind: "saved"; at: number; local: boolean } | { kind: "error"; text: string };
/** B7-18 (#1677): a save's time in the viewer's own clock only (New York time has no use for a save). */
export const saveClock = (at: number | Date) =>
  new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(new Date(at));

/** W6-27 (#1599): the drafter's log id waiting to be written into a draft's test plan, kept with the draft on this
 *  device (by rule id), so leaving and opening the draft again retries the link instead of forgetting it. */
const PENDING = "kb.rules.drafterPending.v1";
function pendingOf(kv: KeyValue, ruleId: string | null): string | null {
  if (!ruleId) return null;
  try { const m = JSON.parse(kv.get(PENDING) ?? "{}") as Record<string, unknown>; const v = m[ruleId]; return typeof v === "string" && v ? v : null; }
  catch { return null; }
}
function setPending(kv: KeyValue, ruleId: string, loggedId: string | null) {
  try {
    const m = JSON.parse(kv.get(PENDING) ?? "{}") as Record<string, string>;
    if (loggedId) m[ruleId] = loggedId; else delete m[ruleId];
    kv.set(PENDING, JSON.stringify(m));
  } catch { /* private mode: the page still blocks the lock while the link is pending */ }
}
/** The read-back's five lines, in order, as the drafter's keys (for the "suggested" marks on the summary). */
export const FIELD_KEYS: DraftKey[] = ["universe", "signals", "holds", "cadence", "filter"];

export interface RuleDraftDeps {
  store: Pick<RulesStore, "library" | "saveDraft">;
  linkDraft: (ruleId: string, loggedId: string) => Promise<unknown>;
  kv: KeyValue;
  useSavedList: (name: string | null) => SavedList | null;
  useListCheck: (list: SavedList | null) => { items: Item[]; info: ListInfo | null; retry: (s: string) => void };
}
export type RuleDraft = ReturnType<ReturnType<typeof makeUseRuleDraft>>;

export function makeUseRuleDraft({ store, linkDraft, kv, useSavedList, useListCheck }: RuleDraftDeps) {
  /** `onBorn`: a new rule was stored for the first time; the screen's address follows it. */
  return function useRuleDraft({ rule, draft = null, template = null, startList = null, onBorn }: { rule: StoredRule | null; draft?: Draft | null; template?: Template | null;
    startList?: string | null; onBorn: (r: StoredRule) => void }) {
    const qc = useQueryClient();
    const lib = useQuery({ queryKey: ["rules"], queryFn: () => store.library(), staleTime: 30_000 });
    const [fields, setFields] = useState<RuleFields>(() => (draft ? applyDraft(rule?.fields ?? DEFAULT_FIELDS, draft) : template ? template.fields
      : rule?.fields ?? (startList ? { ...DEFAULT_FIELDS, universe: "list", list: startList, listId: null } : DEFAULT_FIELDS)));
    const [name, setName] = useState(draft?.name ?? template?.title ?? rule?.name ?? "");
    const [why, setWhy] = useState(draft?.why ?? rule?.why ?? "");
    // R9: the fields the drafter filled (tagged "suggested" until changed), the owner's words, and the plan link
    const [suggested, setSuggested] = useState<DraftKey[]>(draft?.suggested ?? (template ? TEMPLATE_KEYS : []));
    // C7-2 (#1611): the example this draft started from (its name)
    const [from, setFrom] = useState<string | null>(template?.title ?? null);
    const [drafted, setDrafted] = useState<string | null>(draft?.text ?? null);
    const [link, setLink] = useState<DraftLink>(() => {
      const lid = draft?.loggedId ?? pendingOf(kv, rule?.id ?? null);
      return lid ? { kind: "pending", loggedId: lid } : { kind: "none" };
    });
    const prevFields = useRef(fields);
    useEffect(() => {
      const ks = keyOfEdit(prevFields.current, fields);
      prevFields.current = fields;
      if (ks.length) setSuggested((s) => s.filter((k) => !ks.includes(k)));
    }, [fields]);
    const sug = (k: DraftKey) => suggested.includes(k);
    const done = [fields.universe === "sp500" || !!fields.list, fields.signals.length > 0, true, true, true, !!why.trim()];
    const [save, setSave] = useState<DraftSave>({ kind: "idle" });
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
      setPending(kv, ruleId, lid);
      try {
        const raw = await linkDraft(ruleId, lid);
        const after = raw === null ? null : ruleFrom(raw);
        if (raw === null) setLink({ kind: "off", loggedId: lid });
        else { if (after) setSaved(after); setLink({ kind: "linked" }); setPending(kv, ruleId, null); }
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
      if (d.loggedId) { setLink({ kind: "pending", loggedId: d.loggedId }); if (id.current) setPending(kv, id.current, d.loggedId); }
      setFrom(null);
    };
    const takeTemplate = (t: Template) => {
      prevFields.current = t.fields;
      edit(() => { setFields(t.fields); setName(t.title); });
      setSuggested(TEMPLATE_KEYS);
      setFrom(t.title);
      setDrafted(null);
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
            const got = await store.saveDraft(id.current, snap.name.trim() || autoName(snap.fields), snap.fields, snap.why);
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
            if (fresh) { qc.setQueryData(["rule", got.id], got); onBorn(got); }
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
    const forget = () => { if (id.current) { setPending(kv, id.current, null); qc.removeQueries({ queryKey: ["rule", id.current] }); } };
    return { lib, fields, setFields, name, setName, why, setWhy, suggested, setSuggested, sug, from, drafted, link, save, saved, done, list, check, listSize, maxN, listNote, fittedNote,
      edit, takeDraft, takeTemplate, putInLibrary, storage, blocker, menu, words: readBack(fields, check.info), id, forget };
  };
}
