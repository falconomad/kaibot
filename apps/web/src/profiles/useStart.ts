// Starting a paper run from a profile (F1 #1911, F2 #1912): find or save the profile of that kind
// (kb_profile_save), then queue the run with it (kb_new_run with p_profile). On an older server without profiles
// (kb_profile_capabilities missing) only kaibo default can start, through the 3-argument kb_new_run at Balanced, as
// before profiles: that is exactly what kaibo default is. One idempotency key per intent (W6-2, #1576).
import { NAME } from "../brand/brand";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api, type Level } from "../lib/api";
import { intentKeys } from "../lib/intentkey";
import { holding, pendingNewRun, runInProgress } from "../lib/startover";
import { PK, profilesRpc } from "./rpc";
import type { Capabilities, Profile, ProfileKind, Settings } from "./types";
import { CARD } from "./Picker";
import { profileErrorWords } from "./errors";

export type RunRole = "main" | "side";
export interface StartIntent { kind: ProfileKind; settings: Settings; amount: number; role: RunRole;
  /** a profile already saved (the Custom wizard's Review, its dashboard): start it as it is, nothing is saved again */
  profileId?: number }

/** The settings a kind may send: exactly the keys it exposes (contract: default sends {}). */
export const ALLOWED: Record<ProfileKind, string[] | null> = { default: [], guided: ["level"], flexible: ["level", "market_filter"], custom: null };

/** Only the whitelisted keys of a kind (Custom: every key). */
export function onlyAllowed(kind: ProfileKind, s: Settings): Settings {
  const keys = ALLOWED[kind];
  if (!keys) return { ...s };
  return Object.fromEntries(Object.entries(s).filter(([k]) => keys.includes(k)));
}

const same = (a: Settings, b: Settings) => {
  const ka = Object.keys(a).sort(), kb = Object.keys(b).sort();
  return ka.length === kb.length && ka.every((k, i) => k === kb[i] && JSON.stringify(a[k]) === JSON.stringify(b[k]));
};

/** The profile a start of this kind reuses: the oldest one of that kind (kb_profile_list is oldest first). */
export const profileFor = (list: readonly Profile[] | null | undefined, kind: ProfileKind) => (list ?? []).find((p) => p.kind === kind) ?? null;

/** Whether side runs exist on this server (#1910 sets `side_runs: true`). */
export const sideRunsLive = (caps: Capabilities | null | undefined) => caps?.side_runs === true;

export function useProfileStart(onDone: () => void) {
  const qc = useQueryClient();
  const caps = useQuery({ queryKey: PK.caps, queryFn: profilesRpc.capabilities, retry: false, staleTime: 300_000 });
  const list = useQuery({ queryKey: PK.list, queryFn: profilesRpc.list, retry: false, enabled: !!caps.data });
  const runs = useQuery({ queryKey: ["runs"], queryFn: api.runs, retry: false });
  const current = runInProgress(runs.data);
  const book = useQuery({ queryKey: ["book", current?.id], queryFn: () => api.book(current!.id), enabled: !!current, retry: false });
  const held = book.data ? holding(book.data) : null;
  const health = useQuery({ queryKey: ["health"], queryFn: api.health, retry: false, staleTime: 60_000 });
  const waiting = pendingNewRun(health.data?.pending_commands);
  const keys = useRef(intentKeys()).current;

  // #1335 g: starting over, the pot starts from the current pot (rounded to $500), not $5,000
  const [amount, setAmount] = useState(5000);
  const [fromPot, setFromPot] = useState(false);
  useEffect(() => {
    if (fromPot || !held?.pot) return;
    setFromPot(true);
    setAmount(Math.min(100000, Math.max(1000, Math.round(held.pot / 500) * 500)));
  }, [held?.pot, fromPot]);

  const start = useMutation({
    mutationFn: async (v: StartIntent) => {
      const settings = onlyAllowed(v.kind, v.settings);
      const intent = { kind: v.kind, settings, amount: v.amount, profile: v.profileId ?? null } as Record<string, unknown>;
      if (v.role === "side" && !sideRunsLive(caps.data)) throw new Error("side runs are not available yet");
      if (!caps.data) {
        if (v.kind !== "default") throw new Error(`this profile arrives with the next ${NAME} release`);
        return api.newRun(v.amount, "balanced", keys.key("new_run", intent));
      }
      let p: { id: number } | null = v.profileId ? { id: v.profileId } : profileFor(list.data, v.kind);
      if (!v.profileId && (!p || !same((p as Profile).settings, settings))) {
        const old = p as Profile | null;
        const saved = await profilesRpc.save({ id: old?.id ?? null, kind: v.kind, name: old?.name ?? CARD[v.kind].title, settings,
          idem: keys.key("profile_save", intent), baseVersion: old?.version ?? null });
        if (!saved) throw new Error("the profiles are not in the database yet");
        p = saved;
      }
      if (!p) throw new Error("no profile to start");
      if (v.role === "side") {
        // a side run: simulated each evening next to the main run, never sent to Alpaca; the main run stays as it is
        const side = await profilesRpc.sideStart(p.id, v.amount, keys.key("side_start", intent))
          .catch((e: unknown) => { throw new Error(profileErrorWords(e)); });
        if (!side) throw new Error("side runs are not in the database yet");
        return side;
      }
      const r = await profilesRpc.newRun(v.amount, null, keys.key("new_run", intent), p.id);
      if (!r) throw new Error("starting a run with a profile is not in the database yet");
      return r;
    },
    onSuccess: (_r, v) => {
      const intent = { kind: v.kind, settings: onlyAllowed(v.kind, v.settings), amount: v.amount, profile: v.profileId ?? null } as Record<string, unknown>;
      keys.done("new_run", intent); keys.done("profile_save", intent); keys.done("side_start", intent);
      void qc.invalidateQueries();
      onDone();
    },
  });

  /** Start a saved profile (main: kb_new_run with p_profile; side: kb_side_run_start). Save it, nets off confirmed with
   *  "turn off", through kb_profile_save first: kb_new_run takes no confirmation. */
  const startSaved = (profileId: number, kind: ProfileKind, role: RunRole) => start.mutate({ kind, settings: {}, amount, role, profileId });
  return { startSaved, caps, list, runs, current, book, held, waiting, amount, setAmount, start,
    /** the profiles API answered: every kind may be chosen */
    profilesLive: !!caps.data, sideLive: sideRunsLive(caps.data) };
}

export type ProfileStart = ReturnType<typeof useProfileStart>;
export type { Level };
