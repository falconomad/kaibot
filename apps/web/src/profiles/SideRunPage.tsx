// A side run's page (F5 #1915, contract "Side runs" #1910): the profile played each evening with SimBroker next to the
// main run. It says once, at the top, that it is simulated and not tested, and in one row that nothing goes to Alpaca (the
// whole of it in that row's sheet): its figures are never evidence that a rule passed. Stop asks first, for it cannot be
// undone; "Make it the main run" replaces the main run (sells the main book) and needs the typed words "replace main run".
import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { Back } from "../components/Back";
import { ListCard, ListLoading, ListRow, SectionHead } from "../components/Cards";
import { Sheet } from "../components/Sheet";
import { ErrorState } from "../components/States";
import { StockBadge } from "../components/StockBadge";
import { companyName } from "../lib/companies";
import { dateWord, money } from "../lib/fmt";
import { VIEW_ICON } from "../lib/rulesview";
import { RunBadge } from "./Badge";
import { KIND_COLOUR, KIND_ICON } from "./colour";
import { SIDE_WORDS, sidePot, useSideRun } from "./useSideRun";
import { kindChip } from "./runs";
import { SIDE_CAP_GAP } from "./side";
import "./badge.css";
import "./runmenu.css";

const Pill = ({ v }: { v: { t: string; up: boolean } | null }) => (v ? <span className={`rm-pill num ${v.up ? "gain" : "loss"}`}>{v.t}</span> : null);

export function SideRunPage() {
  const { id: raw } = useParams();
  const nav = useNavigate();
  const x = useSideRun(Number(raw), () => nav("/"));
  const { res, words, typed, setTyped, ok, stop, promote } = x;
  const [about, setAbout] = useState(false);

  if (res.isPending) return <><Back to="/" label="Home"><h1 className="page-title">Side run</h1></Back><ListLoading rows={5} label="Loading the side run" /></>;
  if (!res.data) return <><Back to="/" label="Home"><h1 className="page-title">Side run</h1></Back>
    <ErrorState what="The side run" error={res.error ?? new Error("side runs are not in the database yet")} retry={() => { void res.refetch(); }} /></>;
  const { run: r, days, positions } = res.data;
  const p = sidePot(r), ask = SIDE_WORDS.ask(r, x.none), over = SIDE_WORDS.over(res.data);
  return (
    <div className="rm-page">
      <Back to="/" label="Home"><h1 className="page-title">{r.profile.name}</h1></Back>
      <div className="kb-badges">
        <span className={`kb-pchip rm-tag ${KIND_COLOUR[r.profile.kind]}`}><svg width="13" height="13" viewBox="0 0 24 24" aria-hidden="true"><path d={KIND_ICON[r.profile.kind]} /></svg>{kindChip(r.profile.kind, r.level)}</span>
        <RunBadge kind="side">{SIDE_WORDS.tag}</RunBadge>
        {r.nets_off.length > 0 && <RunBadge kind="nets" count={r.nets_off.length} />}
        {r.market_filter_off && <RunBadge kind="filter" />}
      </div>
      <section className="lc" aria-labelledby="side-pot-h">
        <div className="rm-pot"><h2 id="side-pot-h">Paper pot<span className="sr-only">, {words}</span></h2>
          <p className="rm-fig num">{p.pot}</p>
          <div className="rm-pills">{p.first ? <span className="muted">{p.first}</span> : <><Pill v={p.total} /><Pill v={p.day} /></>}</div></div>
        <ul className="lc-more">
          <ListRow icon={VIEW_ICON.info} title={<span className="rm-line">{SIDE_WORDS.short}</span>} onPress={() => setAbout(true)} />
          {over && <ListRow icon={VIEW_ICON.box} title={over} />}
          {r.note && <ListRow icon={VIEW_ICON.doc} title={<span className="rm-line">{r.note}</span>} />}
        </ul>
      </section>
      {(positions.length > 0 || days.length > 0) && <SectionHead count={days.length ? `${days.length} ${days.length === 1 ? "evening" : "evenings"} simulated` : undefined}>{`Holding ${positions.length}`}</SectionHead>}
      {positions.length > 0 && <ListCard label="Holding">{positions.map((h) => (
        <ListRow key={h.symbol} lead={<StockBadge symbol={h.symbol} size={40} />} title={companyName(h.symbol)} sub={<span className="num">{companyName(h.symbol) === h.symbol ? "" : `${h.symbol} · `}since {dateWord(h.since)}</span>}
          end={<b className="num">{money(h.value)}</b>} />))}</ListCard>}
      {r.status === "active" && <>
        <button type="button" className="rm-quiet" aria-haspopup="dialog" onClick={x.ask}>{SIDE_WORDS.make}</button>
        <ListCard label="Stop"><ListRow icon={VIEW_ICON.cross} tone="red" danger title={SIDE_WORDS.stop} sub={SIDE_WORDS.first} onPress={x.askStop} /></ListCard>
        {x.stopError && !x.asksStop && <p className="loss" role="alert">{x.stopError}</p>}
      </>}
      <Sheet open={about} onClose={() => setAbout(false)} title={SIDE_WORDS.about}>
        <p>{SIDE_WORDS.how(r)}</p><p>{SIDE_CAP_GAP}</p>
        <p className="muted">{words}.{r.not_tested ? ` ${SIDE_WORDS.notTested}` : ""}</p>
      </Sheet>
      {/* the pressed button stays reachable while it sends (aria-disabled): `disabled` would drop the focus out of the dialog */}
      <Sheet open={x.asksStop} onClose={x.keepRunning} title={SIDE_WORDS.stopTitle}>
        <p>{SIDE_WORDS.stopAsk}</p>
        {x.stopError && <p className="loss" role="alert">{x.stopError}</p>}
        <div className="kb-runmenu-actions">
          <button type="button" className="primary" data-autofocus aria-disabled={stop.isPending || undefined} onClick={x.keepRunning}>{SIDE_WORDS.stopKeep}</button>
          <button type="button" className="danger" aria-disabled={stop.isPending || undefined} onClick={x.stopNow}>{stop.isPending ? SIDE_WORDS.stopping : SIDE_WORDS.stopGo}</button>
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
          <button type="button" className="primary" disabled={promote.isPending} onClick={x.keep}>{SIDE_WORDS.keep(x.none)}</button>
          <button type="button" className="destructive" disabled={!ok} aria-disabled={promote.isPending || undefined} onClick={() => { if (!promote.isPending) promote.mutate(); }}>{promote.isPending ? SIDE_WORDS.sending : SIDE_WORDS.go(x.none)}</button>
        </div>
      </Sheet>
    </div>
  );
}
