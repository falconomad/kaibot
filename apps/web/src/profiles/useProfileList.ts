// The saved profiles and deleting one (Product, 22 Dec 2026), without DOM: Settings on the web and in the phone app.
// kb_profile_delete (0103) archives: the profile leaves every list, its past runs and results stay.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { NAME } from "../brand/brand";
import { profileErrorWords, ruleGone } from "./errors";
import { PK, profilesRpc } from "./rpc";
import { kindChip } from "./runs";
import { sidesUnread, useSideRuns } from "./side";
import type { Profile, SideRun } from "./types";
import { refusal, writeFailed } from "../lib/errorwords";

/** Why the profile cannot be deleted now, or null. */
export function inUse(p: Profile, sides: SideRun[]): string | null {
  if (p.active_run_id !== null) return "Your main run uses it. You can delete it once that run has ended.";
  if (sides.some((s) => s.status === "active" && s.profile.id === p.id)) return "A side run uses it. Stop that side run first.";
  return null;
}

/** It is gone already: an earlier press deleted it and its answer was lost on the way, or it was deleted on another device. */
const gone = (e: unknown) => { if (ruleGone(e)) return true; throw e; };

export function useProfileList() {
  const q = useQuery({ queryKey: PK.list, queryFn: profilesRpc.list, retry: false, staleTime: 60_000 });
  const caps = useQuery({ queryKey: PK.caps, queryFn: profilesRpc.capabilities, retry: false, staleTime: 300_000 });
  const sideQ = useSideRuns(caps.data), sides = sideQ.data ?? [], unread = sidesUnread(caps, sideQ), coming = caps.isPending || sideQ.isLoading;
  /** whether a side run plays this profile; null: not known, the list could not be read; undefined: its answer is on its way */
  const besides = (id: number): boolean | null | undefined => sides.some((s) => s.status === "active" && s.profile.id === id) || (unread ? null : coming ? undefined : false);
  const [open, setOpen] = useState<Profile | null>(null);
  const [asking, setAsking] = useState(false);
  const [done, setDone] = useState("");
  const qc = useQueryClient();
  const out = useRef(false); // sent and not answered yet: a second tap sends nothing; released also when the page rests (phones)
  const del = useMutation({
    mutationFn: async (p: Profile) => { if (!await profilesRpc.remove(p.id).catch(gone)) throw refusal(`deleting arrives with the next ${NAME} release`); },
    onSuccess: async (_d, p) => {
      setDone(`"${p.name}" is deleted. Its past runs and results stay.`);
      close();
      await qc.invalidateQueries({ queryKey: PK.list });
      await qc.invalidateQueries({ queryKey: ["runProfile"] });
    },
    onError: () => { void qc.invalidateQueries({ queryKey: PK.list }); }, // a run may have started with it since the list was read
  });
  const close = () => { setAsking(false); setOpen(null); del.reset(); };
  const list = q.data ?? [];
  const p = open ? list.find((x) => x.id === open.id) ?? open : null;
  const why = p ? inUse(p, sides) : null;
  return { q, list, sides, besides, done, p, why, asking, busy: del.isPending,
    open: (x: Profile) => { setDone(""); setOpen(x); }, close, ask: () => { del.reset(); setAsking(true); }, keep: () => setAsking(false),
    remove: () => { if (!p || why || out.current) return; out.current = true; void del.mutateAsync(p).catch(() => {}).finally(() => { out.current = false; }); }, error: del.isError ? writeFailed(del.error, `Not deleted: ${profileErrorWords(del.error)}.`) : null };
}
/** A profile's line in the list, and in its own sheet. */
export const profileSub = (x: Profile, sides: SideRun[]) => [...(kindChip(x.kind, x.effective.level) === x.name ? [] : [kindChip(x.kind, x.effective.level)]), `version ${x.version}`, ...(inUse(x, sides) ? ["in use"] : [])].join(" · ");
export const profileFacts = (p: Profile) => `${kindChip(p.kind, p.effective.level)} · version ${p.version}${p.nets_off.length ? ` · ${p.nets_off.length} safety net${p.nets_off.length === 1 ? "" : "s"} off` : " · every safety net on"}`;
export const DELETE_WORDS = { row: "Delete profile", title: (n: string) => `Delete "${n}"?`, text: "Its past runs and results stay. The profile itself cannot be brought back.", keep: "Keep it", busy: "Deleting…",
  settings: "Open its settings", failed: "Your profiles could not be loaded." } as const;
