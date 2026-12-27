// The builder's state, without the DOM, for both apps: which step is open, the draft kept on this device after every change,
// the name, the save and what follows it. Each app draws it and gives it its address (`s`, `add`) and its ways to move.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { NAME } from "../../brand/brand";
import { api } from "../../lib/api";
import { bookLine } from "../../lib/bookline";
import { engineDetail, multiDayFrom } from "../../lib/experiment";
import type { Capabilities, ProfileDetail, SaveResult, Settings } from "../custom/contract";
import { changed, effective } from "../custom/model";
import type { RowCtx } from "../custom/rowstate";
import { testOn, trialsKey } from "../custom/usePastTest";
import { profileKey, useCaps } from "../custom/useCaps";
import { NO_ANSWER_SAVE, takeNewer, useCustom, type Sent } from "../custom/useCustom";
import { base as stocksOf, fromSettings, outside, outsideWords, type ListRef } from "../custom/universe";
import { useLists } from "../custom/useUniverse";
import { PK, profilesRpc as profiles } from "../rpc";
import { freeName, useWhileOpen } from "../useStart";
import { draftNow, draftOf, dropDraft, finishDraft, keepDraft, useDrafts, type Draft, type ListDraft } from "./drafts";
import { withBuilder } from "./fields";
import { STEPS, autoName, isBand, lines, ownRuleLive, stepIndex, stepOfKey, withRule } from "./model";
import { NEW_RUN, endsRun, inForce, notUsed, wholeIndex, type Running } from "./words";

/** What every step gets. `wide`: two columns and the rail (a computer). */
export interface B { caps: Capabilities; c: ReturnType<typeof useCustom>; ctx: RowCtx; busy: boolean; lists: ListRef[]; listsState: "loading" | "failed" | "ready"; wide: boolean; /** the stock list that is not saved yet */ list: ListDraft | null; keepList: (l: ListDraft | null) => void }

/** The server's settings with the builder's own. `data` null while they are read, when they failed (`error`), or when the
 *  server has none (`missing`). */
export function useBuilderCapsQuery() {
  const q = useCaps(), data = useMemo(() => (q.data ? withBuilder(q.data) : null), [q.data]);
  return { data, pending: q.isPending, error: q.isError && !q.data ? q.error : null, missing: !q.isPending && !q.isError && !data, refetch: () => { void q.refetch(); } };
}

export interface BuilderIn {
  caps: Capabilities; draftKey: string; /** the saved rule as last read; null for a new one */ now: ProfileDetail | null;
  /** the address: the step's id, "all", or nothing; and "1" on Add a signal */ s: string | null; add: string | null; wide: boolean;
  /** put this in the address (a draft's `d` is in it) */ move: (to: Record<string, string>) => void;
  /** saved: open the rule's page */ done: (r: SaveResult, /** false: what came back is a newer version from another device */ mine: boolean) => void;
}
/** The unfinished rule this page goes on with. Its changes may have been made to an older version (`from`): they stay, and the
 *  page says so; nothing is dropped without a word. A draft that is what was stored since is done. */
function goOn(caps: Capabilities, key: string, now: ProfileDetail | null): { old: Draft | null; from: number | null; done?: boolean } {
  const d = draftOf(key);
  if (!d || d.id !== (now?.id ?? null)) return { old: null, from: null };
  if (!now || d.base === now.version) return { old: d, from: d.from ?? null };
  const stored = (a: Settings) => changed(caps, effective(caps, a), effective(caps, now.settings)).length === 0;
  if (stored(d.settings) && (d.name ?? now.name) === now.name) return { old: null, from: null, done: true };
  return { old: d, from: d.from ?? (d.sent && stored(d.sent.settings) ? null : d.base) };
}
/** What a draft holds apart from the step it is at. */
type Content = Pick<Draft, "settings" | "name" | "list">;
export function useBuilder({ caps, draftKey, now, s, add, wide, move, done }: BuilderIn) {
  // the version this page started from: a newer one read later is only taken over when nothing here is lost by it (W10-2)
  const [saved, setSaved] = useState(now), qc = useQueryClient();
  const [first] = useState(() => goOn(caps, draftKey, now)), old = first.old, [from, setFrom] = useState(first.from);
  const all = s === "all" && !wide, opened = useRef(stepIndex(old?.step ?? null)), was = useRef(opened.current),
    at = s && s !== "all" ? stepIndex(s) : s ? was.current : opened.current, adding = at === 1 && add === "1" && ownRuleLive(caps), step = STEPS[at], last = at === STEPS.length - 1;
  was.current = at; // the list of steps goes back to the step it was opened from; an address without a step is the one the page opened on (R21-APP-2)
  useEffect(() => { if (first.done) dropDraft(draftKey); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const [seen, setSeen] = useState(Math.max(old?.seen ?? 0, saved ? STEPS.length : at + 1));
  const [typed, setTyped] = useState<string | null>(old?.name ?? saved?.name ?? null);
  const [touched, setTouched] = useState(old !== null);
  const [stepOf, setStepOf] = useState<"fwd" | "back" | null>(null);
  const gone = useRef(false);
  const list = useQuery({ queryKey: PK.list, queryFn: profiles.list, retry: false, staleTime: 60_000 }), lists = useLists();
  const start: Settings = old?.settings ?? saved?.settings ?? {};
  const leave = useWhileOpen(done); // left meanwhile: saved all the same, and the owner stays where they are
  const onSaved = (r: SaveResult, mine: boolean) => {
    gone.current = true; dropDraft(draftKey); if (!saved) finishDraft(draftKey, r.id);
    qc.setQueryData(profileKey(r.id), (o: ProfileDetail | undefined) => ({ ...(o ?? saved ?? {}), ...r, versions: o?.versions ?? saved?.versions ?? [] } as ProfileDetail));
    void qc.invalidateQueries({ queryKey: profileKey(r.id) }); void qc.invalidateQueries({ queryKey: trialsKey(r.id) }); void qc.invalidateQueries({ queryKey: PK.list });
    // the pages of the run that plays this rule name its version, its nets and its limits (R32-APP-2)
    void qc.invalidateQueries({ queryKey: ["runProfile"] }); void qc.invalidateQueries({ queryKey: ["overview"] });
    void qc.invalidateQueries({ queryKey: PK.sides }); void qc.invalidateQueries({ queryKey: ["sideRun"] });
    leave(r, mine);
  };
  const sent = useRef<Sent | null>(old?.sent ?? null), keep = useRef((_answered?: string) => {}), missed = old?.missed ?? [], left = old?.left ?? [], card = old?.card ?? false;
  const [list1, setList1] = useState<ListDraft | null>(old?.list ?? null);
  // the save is kept with the draft before it leaves: after a reload, or in another tab, Save sends that same save again. The
  // name that leaves is the rule's name from then on (a list read again must not make it another save), until it is refused
  const froze = useRef(false);
  const c = useCustom(caps, start, { id: saved?.id ?? null, name: (eff) => typed ?? freeName(autoName(eff), list.data ?? []), baseVersion: saved?.version ?? null, onSaved,
    sent: sent.current, sentElsewhere: () => draftNow(draftKey)?.sent ?? null, onSent: (x) => {
      const was = sent.current; sent.current = x;
      if (x) { froze.current ||= typed === null; setTouched(true); if (typed === null) setTyped(x.name); }
      else if (froze.current) { froze.current = false; setTyped(null); void qc.invalidateQueries({ queryKey: PK.list }); }
      keep.current(x ? undefined : was?.key);
    } });
  // a save without an answer: the rule is read again, and when it holds this save the page goes on as after a normal one
  const newer = now && saved ? takeNewer(caps, now, saved, c) : null, lost = c.state.kind === "refused" && c.state.text === NO_ANSWER_SAVE;
  if (newer) setSaved(now);
  useEffect(() => { if (lost && saved) void qc.invalidateQueries({ queryKey: profileKey(saved.id) }); }, [lost]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (c.state.kind === "saved" && now && !gone.current) onSaved({ ...now, saved: true, level_change_queued: false } as SaveResult, true); }, [c.state]); // eslint-disable-line react-hooks/exhaustive-deps
  const shown = c.title, busy = c.state.kind === "saving";
  const base = useMemo(() => (saved ? effective(caps, saved.settings) : null), [caps, saved]);
  // R32-APP-1: a run end that the pot's fall has already passed ends the running paper run and sells everything, as the Rule page's
  // level sheet says of a level; here it is said before Save, and Save says it too
  const runId = saved?.active_run_id ?? null, ov = useQuery({ queryKey: ["overview", runId ?? 0], queryFn: () => api.overview(runId!), enabled: runId !== null, retry: false, staleTime: 60_000 });
  const rp = useQuery({ queryKey: PK.run(runId ?? 0), queryFn: () => profiles.runProfile(runId!), enabled: runId !== null, retry: false, staleTime: 60_000 }),
    md = multiDayFrom(engineDetail(ov.data?.heartbeat)), book = runId === null ? null : bookLine(md?.raw, runId),
    plays = saved && runId !== null ? inForce(caps, saved, rp.data?.profile?.started_version ?? null, book && md?.rules.length === 1 ? md.rules[0].rule : null) : null;
  const over = book?.ended === true, other = !!plays && c.eff.rule !== effective(caps, plays).rule,
    // another rule is refused while the run owns stocks (engine/core.py _judge_profile): the saved run end holds then, or the new level's
    end = !other ? c.eff.run_end_pct : plays!.run_end_pct !== undefined ? plays!.run_end_pct : effective(caps, { level: c.eff.level }).run_end_pct,
    ends = book && !over ? endsRun(book.drawdownPct, end) : null;
  const change = (vals: Settings) => { setTouched(true); c.setMany(withRule(caps, c.eff, vals, base?.rule)); };
  const ctx: RowCtx = { caps, eff: c.eff, base, busy, errors: c.errors, set: (k, v) => change({ [k]: v }), invalid: c.invalid };
  const b: B = { caps, ctx, busy, wide, list: list1, keepList: (l) => { if (l) setTouched(true); setList1(l); }, lists: lists.data ?? [], listsState: lists.isPending ? "loading" : lists.isError ? "failed" : "ready",
    c: { ...c, set: ctx.set, setMany: change } };

  const put = (to: Record<string, string>) => move({ ...(saved ? {} : { d: draftKey }), ...to });
  const go = (i: number, more?: Record<string, string>) => {
    const to = Math.max(0, Math.min(STEPS.length - 1, i));
    setStepOf(to >= at ? "fwd" : "back"); setSeen((n) => Math.max(n, to + 1)); if (to !== at) setTouched(true);
    put({ s: STEPS[to].id, ...more });
  };
  const here = useDrafts().some((d) => d.key === draftKey), had = useRef(false);
  if (here) had.current = true;
  // R3-APP-8: another tab may write the same draft. `agreed`: the content this tab last wrote or took over; `own`: something in
  // it was changed here. What another tab wrote since is taken over while nothing here is lost by it, else said (`older`).
  const mine: Content = { settings: c.draft, name: typed, list: list1 }, agreed = useRef(mine), own = useRef(old?.sent != null);
  const alike = (a: Content, x: Content) => (a.name ?? auto) === (x.name ?? auto) && JSON.stringify(a.list ?? null) === JSON.stringify(x.list ?? null) && changed(caps, effective(caps, a.settings), effective(caps, x.settings)).length === 0;
  const auto = typed === null ? c.title : freeName(autoName(c.eff), list.data ?? []), named = (d: Draft): Content => ({ settings: d.settings, name: d.name ?? saved?.name ?? null, list: d.list ?? null });
  // a saved rule's draft that is gone was set back to the saved one, or saved, in another tab: the rule as stored stands for it
  const stored = now ?? saved, back: Draft | null = stored && { key: draftKey, id: stored.id, base: stored.version, name: stored.name, settings: stored.settings, step: step.id, seen, at: "" };
  const written = (kept: Draft | null | undefined, d = kept ?? (sent.current || !had.current ? null : back)) => (d && !gone.current && !alike(named(d), agreed.current) && !alike(named(d), mine) ? d : null);
  const take = (d: Draft) => {
    agreed.current = named(d); own.current = false; froze.current = false;
    if (now && d.base === now.version) setSaved(now);
    if (!d.at) void qc.invalidateQueries({ queryKey: profileKey(d.id!) }); // a save there made a newer version
    c.reset(d.settings); setTyped(agreed.current.name); setList1(agreed.current.list ?? null); setTouched(true);
    setFrom(d.from ?? (now && d.base !== null && d.base < now.version ? d.base : null));
  };
  // every change is kept on this device; nothing is written for a rule that was only opened
  keep.current = (answered) => {
    if (gone.current) return;
    if (!alike(mine, agreed.current)) own.current = true;
    else if (answered === undefined && !sent.current && written(draftNow(draftKey))) return; // only a step was opened here
    agreed.current = mine;
    // a save that another tab is waiting for stays with the draft; only its own answer takes it away
    const out = sent.current ?? draftNow(draftKey)?.sent ?? null, wait = out && out.key !== answered ? out : null;
    if (saved && !wait && !list1 && typed === saved.name && changed(caps, c.eff, effective(caps, saved.settings)).length === 0) { dropDraft(draftKey); return; }
    keepDraft({ key: draftKey, id: saved?.id ?? null, base: saved?.version ?? null, name: typed ?? wait?.name ?? null, settings: c.draft, step: step.id, seen, from, sent: wait, missed, left, card, list: list1 });
  };
  useEffect(() => { if (touched) keep.current(); }, [touched, c.draft, typed, step.id, seen, from, list1]); // eslint-disable-line react-hooks/exhaustive-deps
  const theirs = written(useDrafts().find((d) => d.key === draftKey)), idle = c.state.kind !== "confirm" && c.state.kind !== "saving" && !sent.current;
  useEffect(() => { if (theirs && !own.current && idle) take(theirs); }, [theirs?.at, idle]); // eslint-disable-line react-hooks/exhaustive-deps
  // a setting the server refused opens on its own step
  useEffect(() => { if (c.state.kind === "refused" && c.state.key && c.state.key !== "name") { const i = stepOfKey(c.state.key); if (i >= 0) go(i); } }, [c.state]); // eslint-disable-line react-hooks/exhaustive-deps

  const builtIn = !!base && base.rule !== "own_rule" && ownRuleLive(caps); // its run needs a new start for other signals or checks
  const unused = at === 0 || last ? notUsed(caps, c.draft, true) : null;
  const u = fromSettings(c.eff), never = outside(stocksOf(u, b.lists) ?? []).filter((x) => !u.exclude.includes(x)); // the server refuses them at Save (0119)
  const notes = [
    ...(never.length && (at === 0 || last) ? [outsideWords(never)] : []),
    ...(unused ? [unused] : []),
    ...(((builtIn && (at === 1 || at === 2 || last)) || (other && !over && last)) && !adding ? [NEW_RUN] : []),
    ...(missed.length && (at === 0 || last) ? [`Not in this rule yet: ${missed.join(", ")}. ${missed.length > 1 ? "They arrive" : "It arrives"} with the next ${NAME} release.${wholeIndex(missed)}`] : []),
    ...(card && !isBand(c.eff) && c.eff.trend_exit !== false && (at === 0 || last) ? ["Your old card sold a stock by its place only. This rule also sells one whose trend breaks, and does not buy it: switch Trend breaks off on the step Take profit to go by place only."] : []),
    ...(left.length && (at === 0 || last) ? [`Not taken from your words: ${left.join(", ")}. Set ${left.length > 1 ? "them" : "it"} on the steps, or leave the safe values.`] : []),
    ...(list1?.open && last ? [`Your stock list${list1.name.trim() ? ` “${list1.name.trim()}”` : ""} is not used yet: go to Stocks and press “Save list and use it”.`] : []),
    ...(!saved && touched && had.current && !here && !gone.current ? ["This draft was saved or deleted in another tab. Saving it here makes another rule."] : []),
  ];

  return {
    b, c, saved, /** saving this ends the running paper run: the words for it */ ends, /** what the paper run that plays this rule does with the change */ running: (runId === null ? "none" : over ? "over" : other ? "other" : "takes") as Running, /** what the page says above the step */ notes,
    /** the changes were made to an older version than the saved one: said, with the way to drop them */
    older: theirs && (own.current || !idle) ? { text: "This rule was changed in another tab. Changing or saving it here puts what you see in its place.", label: "Use the other tab's changes", drop: () => take(theirs) }
      : from !== null && saved ? { text: `These changes were made to version ${from}. Version ${saved.version} was saved after that: saving here puts what you see in its place.`, label: `Use version ${saved.version} instead`,
      drop: () => { sent.current = null; c.forget(); dropDraft(draftKey); had.current = false; c.reset(saved.settings); setList1(null); setTyped(saved.name); setFrom(null); setTouched(false); } } : null,
    busy, at, all, adding, step, last, seen, stepOf, touched, go, words: lines(caps, c.eff, b.lists), off: c.offFields.length, tests: testOn(caps, c.eff),
    title: all ? "All steps" : adding ? "Add a signal" : step.title,
    /** the phone's list of the twelve steps, and back from it */ toggleAll: () => (all ? go(at) : put({ s: "all" })),
    /** one step back; false: the builder is left */ back: () => { if (adding) go(1); else if (at) go(at - 1); else return false; return true; },
    name: shown, rename: (x: string) => { froze.current = false; setTouched(true); setTyped(x); }, nameBad: c.state.kind === "refused" && c.state.key === "name",
    /** the example of what it would pick stands on these steps */ picks: !last && !all && (wide || at === 1 || at === 4),
    /** a refusal of the save, said on the step it opened */ why: c.state.kind === "refused" && !last ? c.state.text : null,
    cannotSave: busy || gone.current || c.blocked || !shown.trim(), fix: c.blocked ? `Fix the values marked in red first. ${Object.values(c.errors).join(" ")}`.trim() : null,
  };
}
