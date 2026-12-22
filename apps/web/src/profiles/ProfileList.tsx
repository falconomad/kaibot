// Settings, Runs and profiles: the saved profiles, each opening a sheet with its facts and a quiet "Delete profile" row
// (Product, 22 Dec 2026). kb_profile_delete (0103) archives: the profile leaves every list, its name is free again and the
// app has no way back, while its past runs and results stay. The confirm says exactly that. A profile that a main or side
// run uses is refused by the server (55000); its row is closed here with the reason.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Sheet } from "../components/Sheet";
import { TileButton, type Tone } from "../components/Tiles";
import { NAME } from "../brand/brand";
import { Ill } from "./Picker";
import { profileErrorWords } from "./errors";
import { PK, profilesRpc } from "./rpc";
import { kindChip } from "./runs";
import { useSideRuns } from "./side";
import type { Profile, ProfileKind, SideRun } from "./types";
import { said } from "../lib/writes";

const HUE: Record<ProfileKind, Tone> = { default: "blue", guided: "cyan", flexible: "violet", custom: "mauve" };

/** Why the profile cannot be deleted now, or null. */
export function inUse(p: Profile, sides: SideRun[]): string | null {
  if (p.active_run_id !== null) return "Your main run uses it. You can delete it once that run has ended.";
  if (sides.some((s) => s.status === "active" && s.profile.id === p.id)) return "A side run uses it. Stop that side run first.";
  return null;
}

export function ProfileList() {
  const q = useQuery({ queryKey: PK.list, queryFn: profilesRpc.list, retry: false, staleTime: 60_000 });
  const caps = useQuery({ queryKey: PK.caps, queryFn: profilesRpc.capabilities, retry: false, staleTime: 300_000 });
  const sides = useSideRuns(caps.data).data ?? [];
  const [open, setOpen] = useState<Profile | null>(null);
  const [asking, setAsking] = useState(false);
  const [done, setDone] = useState("");
  const qc = useQueryClient();
  const keep = useRef<HTMLButtonElement>(null), row = useRef<HTMLButtonElement>(null), asked = useRef(false);
  useEffect(() => { if (asking) keep.current?.focus(); else if (asked.current) row.current?.focus(); asked.current = asking; }, [asking]);
  const del = useMutation({
    mutationFn: async (p: Profile) => { if (!await profilesRpc.remove(p.id)) throw new Error(`deleting arrives with the next ${NAME} release`); },
    onSuccess: async (_d, p) => {
      setDone(`"${p.name}" is deleted. Its past runs and results stay.`);
      close();
      await qc.invalidateQueries({ queryKey: PK.list });
      await qc.invalidateQueries({ queryKey: ["runProfile"] });
    },
    onError: () => { void qc.invalidateQueries({ queryKey: PK.list }); }, // a run may have started with it since the list was read
  });
  const close = () => { asked.current = false; setAsking(false); setOpen(null); del.reset(); };
  const list = q.data ?? [];
  const p = open ? list.find((x) => x.id === open.id) ?? open : null;
  const why = p ? inUse(p, sides) : null;
  if (q.isError) return <p className="muted" role="status">Your profiles could not be loaded. <button type="button" className="linkish" onClick={() => void q.refetch()}>Try again</button></p>;
  if (!list.length && !done) return null;
  return (
    <section className="set-runs" aria-labelledby="profiles-h">
      <h3 id="profiles-h">Your profiles ({list.length})</h3>
      <p role="status" className={done ? "pf-cap" : "sr-only"}>{done}</p>
      <ul className="ti-tiles" aria-label="Your profiles">{list.map((x) => (
        <li key={x.id}><TileButton tone={HUE[x.kind]} className={`pf-k-${x.kind}`} title={x.name} lead={<Ill kind={x.kind} />} onClick={() => { setDone(""); setOpen(x); }}
          sub={[...(kindChip(x.kind, x.effective.level) === x.name ? [] : [kindChip(x.kind, x.effective.level)]), `version ${x.version}`, ...(inUse(x, sides) ? ["in use"] : [])].join(" · ")} /></li>
      ))}</ul>
      <Sheet open={!!p} onClose={close} title={!p ? "" : asking ? `Delete "${p.name}"?` : p.name}>
        {p && (asking ? (
          <>
            <p style={{ marginTop: 0 }}>Its past runs and results stay. The profile itself cannot be brought back.</p>
            {del.isError && <p className="loss" role="alert">{said(del.error, `Not deleted: ${profileErrorWords(del.error)}.`)}</p>}
            <div className="set-del-actions">
              <button ref={keep} type="button" className="primary" onClick={() => setAsking(false)}>Keep it</button>
              <button type="button" className="destructive" disabled={del.isPending || !!why} onClick={() => del.mutate(p)}>{del.isPending ? "Deleting…" : "Delete profile"}</button>
            </div>
          </>
        ) : (
          <>
            <p style={{ marginTop: 0 }}>{kindChip(p.kind, p.effective.level)} · version {p.version}{p.nets_off.length ? ` · ${p.nets_off.length} safety net${p.nets_off.length === 1 ? "" : "s"} off` : " · every safety net on"}</p>
            {p.kind === "custom" && <p><Link to={`/profiles/custom/${p.id}`}>Open its settings</Link></p>}
            <button ref={row} type="button" className="more-row set-del" disabled={!!why} aria-describedby={why ? "set-del-why" : undefined} onClick={() => { del.reset(); setAsking(true); }}>Delete profile</button>
            {why && <p id="set-del-why" className="muted set-del-why">{why}</p>}
          </>
        ))}
      </Sheet>
    </section>
  );
}
