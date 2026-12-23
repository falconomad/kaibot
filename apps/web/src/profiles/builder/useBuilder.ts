// The builder's state, without the DOM, for both apps: which step is open, the draft kept on this device after every change,
// the name, the save and what follows it. Each app draws it and gives it its address (`s`, `add`) and its ways to move.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import type { Capabilities, ProfileDetail, SaveResult, Settings } from "../custom/contract";
import { effective } from "../custom/model";
import type { RowCtx } from "../custom/rowstate";
import type { ListRef } from "../custom/universe";
import { testOn, trialsKey } from "../custom/usePastTest";
import { profileKey, useCaps } from "../custom/useCaps";
import { NO_ANSWER_SAVE, takeNewer, useCustom } from "../custom/useCustom";
import { useLists } from "../custom/useUniverse";
import { PK, profilesRpc as profiles } from "../rpc";
import { freeName } from "../useStart";
import { draftOf, dropDraft, keepDraft, type Draft } from "./drafts";
import { withBuilder } from "./fields";
import { STEPS, autoName, lines, stepIndex, stepOfKey } from "./model";

/** What every step gets. `wide`: two columns and the rail (a computer). */
export interface B { caps: Capabilities; c: ReturnType<typeof useCustom>; ctx: RowCtx; busy: boolean; lists: ListRef[]; listsState: "loading" | "failed" | "ready"; wide: boolean; editing: boolean }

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
export function useBuilder({ caps, draftKey, now, s, add, wide, move, done }: BuilderIn) {
  // the version this page started from: a newer one read later is only taken over when nothing here is lost by it (W10-2)
  const [saved, setSaved] = useState(now), qc = useQueryClient();
  const [old] = useState<Draft | null>(() => { const d = draftOf(draftKey); return d && d.id === (saved?.id ?? null) && d.base === (saved?.version ?? null) ? d : null; });
  const all = s === "all" && !wide, was = useRef(stepIndex(old?.step ?? null)), at = s && s !== "all" ? stepIndex(s) : was.current, adding = at === 1 && add === "1", step = STEPS[at], last = at === STEPS.length - 1;
  was.current = at; // the list of steps goes back to the step it was opened from
  const [seen, setSeen] = useState(Math.max(old?.seen ?? 0, saved ? STEPS.length : at + 1));
  const [typed, setTyped] = useState<string | null>(old?.name ?? saved?.name ?? null);
  const [touched, setTouched] = useState(old !== null);
  const [stepOf, setStepOf] = useState<"fwd" | "back" | null>(null);
  const gone = useRef(false);
  const list = useQuery({ queryKey: PK.list, queryFn: profiles.list, retry: false, staleTime: 60_000 }), lists = useLists();
  const start: Settings = old?.settings ?? saved?.settings ?? {};
  const onSaved = (r: SaveResult, mine: boolean) => {
    gone.current = true; dropDraft(draftKey);
    qc.setQueryData(profileKey(r.id), (o: ProfileDetail | undefined) => ({ ...(o ?? saved ?? {}), ...r, versions: o?.versions ?? saved?.versions ?? [] } as ProfileDetail));
    void qc.invalidateQueries({ queryKey: profileKey(r.id) }); void qc.invalidateQueries({ queryKey: trialsKey(r.id) }); void qc.invalidateQueries({ queryKey: PK.list });
    done(r, mine);
  };
  const auto = useRef("");
  const c = useCustom(caps, start, { id: saved?.id ?? null, name: typed ?? auto.current, baseVersion: saved?.version ?? null, onSaved });
  // a save without an answer: the rule is read again, and when it holds this save the page goes on as after a normal one
  const newer = now && saved ? takeNewer(caps, now, saved, c) : null, lost = c.state.kind === "refused" && c.state.text === NO_ANSWER_SAVE;
  if (newer) setSaved(now);
  useEffect(() => { if (lost && saved) void qc.invalidateQueries({ queryKey: profileKey(saved.id) }); }, [lost]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (c.state.kind === "saved" && now && !gone.current) onSaved({ ...now, saved: true, level_change_queued: false } as SaveResult, true); }, [c.state]); // eslint-disable-line react-hooks/exhaustive-deps
  auto.current = freeName(autoName(c.eff), list.data ?? []);
  const shown = typed ?? auto.current, busy = c.state.kind === "saving";
  const base = useMemo(() => (saved ? effective(caps, saved.settings) : null), [caps, saved]);
  const ctx: RowCtx = { caps, eff: c.eff, base, busy, errors: c.errors, set: (k, v) => { setTouched(true); c.set(k, v); }, invalid: c.invalid };
  const b: B = { caps, ctx, busy, wide, editing: !!saved, lists: lists.data ?? [], listsState: lists.isPending ? "loading" : lists.isError ? "failed" : "ready",
    c: { ...c, set: ctx.set, setMany: (v) => { setTouched(true); c.setMany(v); } } };

  const put = (to: Record<string, string>) => move({ ...(saved ? {} : { d: draftKey }), ...to });
  const go = (i: number, more?: Record<string, string>) => {
    const to = Math.max(0, Math.min(STEPS.length - 1, i));
    setStepOf(to >= at ? "fwd" : "back"); setSeen((n) => Math.max(n, to + 1)); if (to !== at) setTouched(true);
    put({ s: STEPS[to].id, ...more });
  };
  // every change is kept on this device; nothing is written for a rule that was only opened
  useEffect(() => { if (touched && !gone.current) keepDraft({ key: draftKey, id: saved?.id ?? null, base: saved?.version ?? null, name: typed, settings: c.draft, step: step.id, seen }); }, [touched, c.draft, typed, step.id, seen]); // eslint-disable-line react-hooks/exhaustive-deps
  // a setting the server refused opens on its own step
  useEffect(() => { if (c.state.kind === "refused" && c.state.key && c.state.key !== "name") { const i = stepOfKey(c.state.key); if (i >= 0) go(i); } }, [c.state]); // eslint-disable-line react-hooks/exhaustive-deps

  return {
    b, c, saved, busy, at, all, adding, step, last, seen, stepOf, touched, go, words: lines(caps, c.eff, b.lists), off: c.offFields.length, tests: testOn(caps, c.eff),
    title: all ? "All steps" : adding ? "Add a signal" : step.title,
    /** the phone's list of the twelve steps, and back from it */ toggleAll: () => (all ? go(at) : put({ s: "all" })),
    /** one step back; false: the builder is left */ back: () => { if (adding) go(1); else if (at) go(at - 1); else return false; return true; },
    name: shown, rename: (x: string) => { setTouched(true); setTyped(x); }, nameBad: c.state.kind === "refused" && c.state.key === "name",
    /** the example of what it would pick stands on these steps */ picks: !last && !all && (wide || at === 1 || at === 4),
    /** a refusal of the save, said on the step it opened */ why: c.state.kind === "refused" && !last ? c.state.text : null,
    cannotSave: busy || c.blocked || !shown.trim(), fix: c.blocked ? `Fix the values marked in red first. ${Object.values(c.errors).join(" ")}`.trim() : null,
  };
}
