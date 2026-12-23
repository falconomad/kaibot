// S35: the agent room transcript. Model text is untrusted: it is only ever rendered as React text nodes (never as HTML),
// and links come only from the evidence pack through safeUrl (http/https).
import "./room.css";
import { Fragment } from "react";
import { Go } from "./Signs";
import { ROOM_NOTE, packHead, packMeta, packTitle, refMeta, roomCost, roomResults, unverifiedText } from "../lib/tradeview";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api, type PackItem, type Room, type RoomSession } from "../lib/api";
import { causeText } from "../lib/explain";
import { ErrorState } from "./States";
import { roomOutcome, roomView, type ResolvedRef } from "../lib/roomview";
import { tone } from "../lib/fmt";

const cause = causeText;
function PackCard({ item, id }: { item: PackItem; id: string }) {
  return (
    <>
      <div className="ev-head">
        {item.url
          ? <a href={item.url} target="_blank" rel="noopener noreferrer">{packHead(item)}</a>
          : <span>{packHead(item)}</span>}
      </div>
      <div className="muted ev-meta num">
        {packMeta(item, id)}
      </div>
      {item.triage?.summary && <div className="ev-sum">{item.triage.summary}</div>}
    </>
  );
}

function Refs({ refs }: { refs: ResolvedRef[] }) {
  if (!refs.length) return <p className="muted ev-none">No evidence cited.</p>;
  return (
    <ul className="evlist">
      {refs.map((r) => (
        <li key={r.id} className={r.item ? "" : "unverified"}>
          {r.item ? <PackCard item={r.item} id={r.id} /> : (
            <>
              <div className="ev-head"><span className="tag veto">unverified</span> not in the evidence pack</div>
              <div className="muted ev-meta num">{refMeta(r)}</div>
            </>
          )}
        </li>
      ))}
    </ul>
  );
}

export function RoomTranscript({ s, trade, compact }: { s: RoomSession; trade?: Room["trade"]; compact?: boolean }) {
  const v = roomView(s);
  const out = roomOutcome(s.status, s.verdict, s.error, s.rules_only);
  const results = roomResults(s, trade);
  const answered = !!(v.proposer || v.critic || v.judge);
  return (
    <div className="room">
      <div className="room-top">
        <span className={`tag ${out.tag}`}>{out.label}</span>
        {v.judge && <span>Cause <b>{cause(v.judge.cause)}</b></span>}
        {v.judge?.confidence && <span>Confidence <b>{v.judge.confidence}</b></span>}
        <span className="spacer" />
        <span className="muted num">
          {roomCost(s)}
        </span>
      </div>
      <p className="room-out">{out.text}</p>
      {s.status === "error" && s.error && <p className="muted num" style={{ fontSize: "var(--t-cap)" }}>error: {s.error.slice(0, 300)}</p>}
      {v.unverified > 0 && (
        <div className="banner warn" role="status">{unverifiedText(v.unverified)}</div>
      )}

      {results.length > 0 && (
        <div className="kv room-res">
          {results.map((r) => <Fragment key={r.k}><span>{r.k}</span><span /><span className={`v ${tone(r.v)}`}>{r.text}</span></Fragment>)}
        </div>
      )}

      {answered && (
        <>
          <div className="room-sides">
            <section className="room-role" aria-label="Proposer">
              <div className="cap">Proposer · the case for</div>
              {v.proposer ? (<>
                <p className="serif room-text">{v.proposer.thesis || "(no thesis)"}</p>
                <p className="muted room-cause">Cause: {cause(v.proposer.cause)}</p>
                <Refs refs={v.proposer.evidence} />
              </>) : <p className="muted">No answer.</p>}
            </section>
            <section className="room-role critic" aria-label="Critic">
              <div className="cap">Critic · strongest counter</div>
              {v.critic ? (<>
                <p className="serif room-text">{v.critic.counter || "(no counter)"}</p>
                <p className="muted room-cause">Cause: {cause(v.critic.cause)}</p>
                {v.critic.redFlags.length > 0 && (
                  <ul className="flags">{v.critic.redFlags.map((f, i) => <li key={i}>{f}</li>)}</ul>
                )}
                <Refs refs={v.critic.evidence} />
              </>) : <p className="muted">No answer.</p>}
            </section>
          </div>
          <section className="room-role judge" aria-label="Judge">
            <div className="cap">Judge</div>
            {v.judge ? (<>
              <div className="kv" style={{ gridTemplateColumns: "auto 1fr" }}>
                <span className="muted">Verdict</span><span>{v.judge.verdict || "—"} · {cause(v.judge.cause)} · {v.judge.confidence || "—"} confidence</span>
                <span className="muted">Invalidation</span><span className="serif">{v.judge.invalidation || "—"}</span>
                <span className="muted">Horizon</span><span className="num">{v.judge.horizon ? `${v.judge.horizon} min` : "—"}</span>
              </div>
              <div className="cap" style={{ marginTop: "var(--sp-3)" }}>Evidence the judge relied on</div>
              <Refs refs={v.judge.evidence} />
            </>) : <p className="muted">No verdict.</p>}
          </section>
        </>
      )}

      {v.pack.length > 0 && (
        <details className="pack" open={!compact && !answered}>
          <summary>{packTitle(v.pack.length, v.pack.filter((p) => v.cited.has(p.id)).length)}</summary>
          <ul className="evlist">{v.pack.map((p) => (
            <li key={p.id}><PackCard item={p} id={p.id} />{!v.cited.has(p.id) && <div className="muted ev-meta">not cited</div>}</li>
          ))}</ul>
        </details>
      )}
      <p className="muted" style={{ fontSize: "var(--t-cap)", margin: 0 }}>{ROOM_NOTE}</p>
    </div>
  );
}

/** For setups that were never traded: fetch the session by signal (kb_room). */
export function RoomBySignal({ signalId }: { signalId: number }) {
  const q = useQuery({ queryKey: ["room", signalId], queryFn: () => api.room(signalId) });
  if (q.isPending) return <p className="skeleton">Loading the transcript…</p>;
  if (q.isError) return <ErrorState compact what="The transcript" error={q.error} retry={() => q.refetch()} />;
  if (!q.data) return <p className="muted">No room session for this setup.</p>;
  return (
    <>
      {q.data.trade && <p style={{ margin: "0 0 var(--sp-2)" }}><Link to={`/positions/${q.data.trade.id}`}>Open the trade<Go /></Link></p>}
      <RoomTranscript s={q.data.session} trade={q.data.trade} compact />
    </>
  );
}
