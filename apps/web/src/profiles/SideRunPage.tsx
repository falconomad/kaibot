// A side run's page (F5 #1915, contract "Side runs" #1910): the profile played each evening with SimBroker next to the
// main run. Its figures always carry "Side run: simulated, not sent to Alpaca" and "simulated, not tested": they are
// never evidence that a rule passed. Stop ends it; "Make it the main run" replaces the main run (sells the main book)
// and needs the typed words "replace main run".
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { NAME } from "../brand/brand";
import { Sheet } from "../components/Sheet";
import { ErrorState } from "../components/States";
import { dateWord, money } from "../lib/fmt";
import { intentKeys } from "../lib/intentkey";
import { RunBadge } from "./Badge";
import { KIND_COLOUR } from "./colour";
import { profileErrorWords } from "./errors";
import { PK, profilesRpc } from "./rpc";
import { kindChip } from "./runs";
import { pctWords, SIDE_CAP_GAP, sideWords } from "./side";
import "./badge.css";
import "./runmenu.css";
import { said } from "../lib/writes";

export const PROMOTE_WORDS = "replace main run";

export function SideRunPage() {
  const { id: raw } = useParams();
  const id = Number(raw);
  const qc = useQueryClient();
  const nav = useNavigate();
  const res = useQuery({ queryKey: PK.side(id), queryFn: () => profilesRpc.sideResults(id), enabled: Number.isFinite(id), retry: false });
  const keys = useRef(intentKeys()).current;
  const [asking, setAsking] = useState(false);
  const [typed, setTyped] = useState("");
  const refresh = () => { void qc.invalidateQueries({ queryKey: PK.sides }); void qc.invalidateQueries({ queryKey: PK.side(id) }); };
  const stop = useMutation({
    mutationFn: async () => { const r = await profilesRpc.sideStop(id).catch((e: unknown) => { throw new Error(profileErrorWords(e)); }); if (!r) throw new Error("side runs are not in the database yet"); return r; },
    onSuccess: refresh,
  });
  const promote = useMutation({
    mutationFn: async () => {
      const r = await profilesRpc.sidePromote(id, keys.key("side_promote", { id }), typed.trim().toLowerCase())
        .catch((e: unknown) => { throw new Error(profileErrorWords(e)); });
      if (!r) throw new Error("side runs are not in the database yet");
      return r;
    },
    onSuccess: () => { keys.done("side_promote", { id }); void qc.invalidateQueries(); setAsking(false); nav("/"); },
  });

  if (res.isPending) return <><h1 className="page-title">Side run</h1><p className="skeleton" role="status">Loading the side run…</p></>;
  if (res.isError || !res.data) return <><h1 className="page-title">Side run</h1>
    <ErrorState what="The side run" error={res.error ?? new Error("side runs are not in the database yet")} retry={() => { void res.refetch(); }} /></>;
  const { run: r, days, positions } = res.data;
  const words = sideWords({ label: res.data.label || r.label });
  const ok = typed.trim().toLowerCase() === PROMOTE_WORDS;
  const day = pctWords(r.day_change_pct), total = pctWords(r.total_change_pct);
  return (
    <>
      <p className="rules-back"><Link to="/">‹ Home</Link></p>
      <h1 className="page-title">{r.profile.name}</h1>
      <div className="kb-badges">
        <span className={`kb-pchip ${KIND_COLOUR[r.profile.kind]}`}>{kindChip(r.profile.kind, r.level)}</span>
        <RunBadge kind="side">{words}</RunBadge>
        {r.nets_off.length > 0 && <RunBadge kind="nets" count={r.nets_off.length} />}
        {r.market_filter_off && <RunBadge kind="filter" />}
      </div>
      <section className="card" aria-labelledby="side-pot-h">
        <h2 id="side-pot-h" className="home-label">Paper pot · {words}</h2>
        {r.last_session === null ? <p className="num" style={{ fontSize: "var(--t-xl)", margin: 0 }}>{money(r.amount_usd)}</p>
          : <p className="num" style={{ fontSize: "var(--t-xl)", margin: 0 }}>{r.equity !== null ? money(r.equity) : "—"}</p>}
        <p className="num" style={{ margin: 0 }}>{r.last_session === null ? "First numbers after tonight's run"
          : <>{day && <span className={(r.day_change_pct ?? 0) >= 0 ? "gain" : "loss"}>{day} on {dateWord(r.last_session)}</span>}
            {total && <> · <span className={(r.total_change_pct ?? 0) >= 0 ? "gain" : "loss"}>{total} since the start</span></>}</>}</p>
        {r.not_tested && <p className="muted" style={{ margin: 0 }}>Custom paper run: not tested.</p>}
        {r.note && <p className="muted" style={{ margin: 0 }}>{r.note}</p>}
        <p className="muted kb-side-gap" style={{ fontSize: "var(--t-cap)", margin: 0 }}>{SIDE_CAP_GAP}</p>
        <p className="muted" style={{ fontSize: "var(--t-cap)", margin: 0 }}>Played each evening with {NAME}&apos;s paper fill model at the closing price; never sent to
          Alpaca. {r.status !== "active" ? `This side run has ${r.status === "promoted" ? "become the main run" : r.status}.` : ""}</p>
      </section>
      {positions.length > 0 && (
        <section className="card" aria-labelledby="side-pos-h">
          <h2 id="side-pos-h">Holding {positions.length} <span className="muted" style={{ fontSize: "var(--t-sm)" }}>· {words}</span></h2>
          <ul className="set-rows">{positions.map((p) => (
            <li key={p.symbol}><span className="set-row-main"><b>{p.symbol}</b><span className="muted num">since {dateWord(p.since)}</span></span>
              <span className="set-row-end num">{money(p.value)}</span></li>))}</ul>
        </section>
      )}
      {days.length > 0 && <p className="muted num" style={{ fontSize: "var(--t-cap)" }}>{days.length} {days.length === 1 ? "evening" : "evenings"} simulated · {words}</p>}
      {r.status === "active" && (
        <div className="kb-runmenu-actions">
          <button type="button" onClick={() => { promote.reset(); setTyped(""); setAsking(true); }}>Make it the main run…</button>
          <button type="button" className="danger" disabled={stop.isPending} onClick={() => stop.mutate()}>{stop.isPending ? "Stopping…" : "Stop this side run"}</button>
          {stop.isError && <p className="loss" role="alert">{said(stop.error, `Not stopped: ${stop.error instanceof Error ? stop.error.message : String(stop.error)}.`)}</p>}
        </div>
      )}
      <Sheet open={asking} onClose={() => setAsking(false)} title="Make this side run the main run?">
        <p><b>This replaces your main run.</b> It sells everything the main run holds as soon as the market is open, ends it for good, and starts
          {" "}{r.profile.name} on the Alpaca paper account with {money(r.amount_usd)}. The side run stops.</p>
        <label htmlFor="side-promote" className="kb-type-lab">Type replace main run to confirm</label>
        <input id="side-promote" className="kb-type" autoComplete="off" value={typed} onChange={(e) => setTyped(e.target.value)}
          aria-invalid={typed.length > 0 && !ok} aria-describedby="side-promote-err" />
        {typed.length > 0 && !ok && <span id="side-promote-err" className="loss" style={{ fontSize: "var(--t-cap)" }}>Type the three words replace main run</span>}
        {promote.isError && <p className="loss" role="alert">{said(promote.error, `Not done: ${promote.error instanceof Error ? promote.error.message : String(promote.error)}.`)}</p>}
        <div className="kb-runmenu-actions">
          <button type="button" className="primary" onClick={() => setAsking(false)}>Keep my main run</button>
          <button type="button" className="destructive" disabled={!ok || promote.isPending} onClick={() => promote.mutate()}>
            {promote.isPending ? "Sending…" : "Replace the main run"}</button>
        </div>
      </Sheet>
    </>
  );
}
