// A side run's page (F5 #1915, contract "Side runs" #1910): the profile played each evening with SimBroker next to the
// main run. Its figures always carry "Side run: simulated, not sent to Alpaca" and "simulated, not tested": they are
// never evidence that a rule passed. Stop ends it; "Make it the main run" replaces the main run (sells the main book)
// and needs the typed words "replace main run".
import { Link, useNavigate, useParams } from "react-router-dom";
import { Sheet } from "../components/Sheet";
import { ErrorState } from "../components/States";
import { dateWord, money } from "../lib/fmt";
import { RunBadge } from "./Badge";
import { KIND_COLOUR } from "./colour";
import { SIDE_WORDS, sidePot, useSideRun } from "./useSideRun";
import { kindChip } from "./runs";
import { SIDE_CAP_GAP } from "./side";
import "./badge.css";
import "./runmenu.css";

export function SideRunPage() {
  const { id: raw } = useParams();
  const id = Number(raw);
  const nav = useNavigate();
  const x = useSideRun(id, () => nav("/"));
  const { res, words, typed, setTyped, ok, stop, promote } = x;

  if (res.isPending) return <><h1 className="page-title">Side run</h1><p className="skeleton" role="status">Loading the side run…</p></>;
  if (res.isError || !res.data) return <><h1 className="page-title">Side run</h1>
    <ErrorState what="The side run" error={res.error ?? new Error("side runs are not in the database yet")} retry={() => { void res.refetch(); }} /></>;
  const { run: r, days, positions } = res.data;
  const p = sidePot(r), ask = SIDE_WORDS.ask(r);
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
        <p className="num" style={{ fontSize: "var(--t-xl)", margin: 0 }}>{p.pot}</p>
        <p className="num" style={{ margin: 0 }}>{p.first ?? <>{p.day && <span className={p.day.up ? "gain" : "loss"}>{p.day.t}</span>}
          {p.total && <> · <span className={p.total.up ? "gain" : "loss"}>{p.total.t}</span></>}</>}</p>
        {r.not_tested && <p className="muted" style={{ margin: 0 }}>{SIDE_WORDS.notTested}</p>}
        {r.note && <p className="muted" style={{ margin: 0 }}>{r.note}</p>}
        <p className="muted kb-side-gap" style={{ fontSize: "var(--t-cap)", margin: 0 }}>{SIDE_CAP_GAP}</p>
        <p className="muted" style={{ fontSize: "var(--t-cap)", margin: 0 }}>{SIDE_WORDS.how(r)}</p>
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
          <button type="button" onClick={x.ask}>{SIDE_WORDS.make}</button>
          <button type="button" className="danger" aria-haspopup="dialog" onClick={x.askStop}>{SIDE_WORDS.stop}</button>
          {x.stopError && !x.asksStop && <p className="loss" role="alert">{x.stopError}</p>}
        </div>
      )}
      <Sheet open={x.asksStop} onClose={x.keepRunning} title={SIDE_WORDS.stopTitle}>
        <p>{SIDE_WORDS.stopAsk}</p>
        {x.stopError && <p className="loss" role="alert">{x.stopError}</p>}
        <div className="kb-runmenu-actions">
          <button type="button" className="primary" data-autofocus onClick={x.keepRunning}>{SIDE_WORDS.stopKeep}</button>
          <button type="button" className="danger" disabled={stop.isPending} onClick={x.stopNow}>{stop.isPending ? SIDE_WORDS.stopping : SIDE_WORDS.stopGo}</button>
        </div>
      </Sheet>
      <Sheet open={x.asking} onClose={x.keep} title={SIDE_WORDS.title}>
        <p><b>{ask[0]}</b>{ask[1]}</p>
        <label htmlFor="side-promote" className="kb-type-lab">{SIDE_WORDS.type}</label>
        <input id="side-promote" className="kb-type" autoComplete="off" value={typed} onChange={(e) => setTyped(e.target.value)}
          aria-invalid={typed.length > 0 && !ok} aria-describedby="side-promote-err" />
        {typed.length > 0 && !ok && <span id="side-promote-err" className="loss" style={{ fontSize: "var(--t-cap)" }}>{SIDE_WORDS.wrong}</span>}
        {x.promoteError && <p className="loss" role="alert">{x.promoteError}</p>}
        <div className="kb-runmenu-actions">
          <button type="button" className="primary" onClick={x.keep}>{SIDE_WORDS.keep}</button>
          <button type="button" className="destructive" disabled={!ok || promote.isPending} onClick={() => promote.mutate()}>{promote.isPending ? SIDE_WORDS.sending : SIDE_WORDS.go}</button>
        </div>
      </Sheet>
    </>
  );
}
