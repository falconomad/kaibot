// F5 (#1915): the list behind "Safety nets off · N": each net that is off, since when, and what it risks. Loaded when
// the badge is first tapped.
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { NAME } from "../brand/brand";
import type { Run } from "../lib/api";
import { Sheet } from "../components/Sheet";
import { clock, dateWord } from "../lib/fmt";
import { netsOffNames, rowOf } from "../lib/safetynets";
import { isLazyRoute } from "../routes";
import { profilesRpc } from "./rpc";

/** A profile event (kb_profile_events), not one of kb_health's. */
const NET_OFF = "safety_net_off";

export function NetsOffSheet({ open, onClose, run, keys, profileId, editable }: { open: boolean; onClose: () => void; run: Run; keys: string[];
  profileId: number | null; editable: boolean }) {
  const name = run.label ?? `Run ${run.id}`;
  // since when: the newest "safety_net_off" event of each net (kb_profile_events), asked for when the sheet opens
  const ev = useQuery({ queryKey: ["profileEvents", profileId], queryFn: () => profilesRpc.events(profileId!), enabled: open && !!profileId, retry: false });
  const since = (k: string) => (ev.data ?? []).find((e) => e.type === NET_OFF && e.detail?.key === k)?.at ?? null;
  const names = netsOffNames(keys);
  return (
    <Sheet open={open} onClose={onClose} title={`Safety nets off on ${name}`}>
      <ul className="kb-netsoff">
        {keys.map((k, i) => { const r = rowOf(k); return (
          <li key={k}><b>{r?.name ?? names[i] ?? "Another setting"}{since(k) ? <span className="num"> · off since {dateWord(since(k)!)} {clock(since(k)!)}</span> : null}</b>
            {r?.risk && <span>{r.risk}</span>}</li>); })}
      </ul>
      <p className="muted" style={{ fontSize: "var(--t-cap)" }}>Every change is logged. Your Stop and sell button always works, and {NAME}&apos;s
        integrity checks stay on.</p>
      {editable && profileId && isLazyRoute("/profiles/custom") && <Link className="btn primary" to={`/profiles/custom/${profileId}`} onClick={onClose}>Edit settings</Link>}
    </Sheet>
  );
}
