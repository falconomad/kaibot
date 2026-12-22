// Settings, Runs and profiles: the saved profiles, each opening a sheet with its facts and a quiet "Delete profile" row
// (Product, 22 Dec 2026). kb_profile_delete (0103) archives: the profile leaves every list, its name is free again and the
// app has no way back, while its past runs and results stay. The confirm says exactly that. A profile that a main or side
// run uses is refused by the server (55000); its row is closed here with the reason.
import { useEffect, useRef } from "react";
import { Link } from "react-router-dom";
import { Sheet } from "../components/Sheet";
import { TileButton } from "../components/Tiles";
import { Ill } from "./Picker";
import { DELETE_WORDS, PROFILE_HUE, profileFacts, profileSub, useProfileList } from "./useProfileList";

export function ProfileList() {
  const l = useProfileList();
  const { q, list, sides, done, p, why, asking } = l;
  const keep = useRef<HTMLButtonElement>(null), row = useRef<HTMLButtonElement>(null), asked = useRef(false);
  useEffect(() => { if (asking) keep.current?.focus(); else if (asked.current && p) row.current?.focus(); asked.current = asking; }, [asking]); // eslint-disable-line react-hooks/exhaustive-deps
  if (q.isError) return <p className="muted" role="status">{DELETE_WORDS.failed} <button type="button" className="linkish" onClick={() => void q.refetch()}>Try again</button></p>;
  if (!list.length && !done) return null;
  return (
    <section className="set-runs" aria-labelledby="profiles-h">
      <h3 id="profiles-h">Your profiles ({list.length})</h3>
      <p role="status" className={done ? "pf-cap" : "sr-only"}>{done}</p>
      <ul className="ti-tiles" aria-label="Your profiles">{list.map((x) => (
        <li key={x.id}><TileButton tone={PROFILE_HUE[x.kind]} className={`pf-k-${x.kind}`} title={x.name} lead={<Ill kind={x.kind} />} onClick={() => l.open(x)}
          sub={profileSub(x, sides)} /></li>
      ))}</ul>
      <Sheet open={!!p} onClose={l.close} title={!p ? "" : asking ? DELETE_WORDS.title(p.name) : p.name}>
        {p && (asking ? (
          <>
            <p style={{ marginTop: 0 }}>{DELETE_WORDS.text}</p>
            {l.error && <p className="loss" role="alert">{l.error}</p>}
            <div className="set-del-actions">
              <button ref={keep} type="button" className="primary" onClick={l.keep}>{DELETE_WORDS.keep}</button>
              <button type="button" className="destructive" disabled={l.busy || !!why} onClick={l.remove}>{l.busy ? DELETE_WORDS.busy : DELETE_WORDS.row}</button>
            </div>
          </>
        ) : (
          <>
            <p style={{ marginTop: 0 }}>{profileFacts(p)}</p>
            {p.kind === "custom" && <p><Link to={`/profiles/custom/${p.id}`}>{DELETE_WORDS.settings}</Link></p>}
            <button ref={row} type="button" className="more-row set-del" disabled={!!why} aria-describedby={why ? "set-del-why" : undefined} onClick={l.ask}>{DELETE_WORDS.row}</button>
            {why && <p id="set-del-why" className="muted set-del-why">{why}</p>}
          </>
        ))}
      </Sheet>
    </section>
  );
}
