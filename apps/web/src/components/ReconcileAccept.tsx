// M9 1.14 (#439): the sheet behind the Engine page's "Books and broker" check. It shows every difference between the
// engine's books and the broker (the stock, the shares on each side, the cash difference) and lets the owner accept
// them: a reason, a tick that the numbers were checked, and one button that says what it does. The command carries
// what this screen showed; the engine reads the broker again and accepts only if it still finds exactly that.
// #529: a fill the broker never reported, a day later, is decided first (book it from the broker's order, or accept
// it as it is); the sheet then sends only those rows, and the gaps left afterwards are accepted as before.
import { useId } from "react";
import { NAME } from "../brand/brand";
import { RECON_WORDS, useReconcile } from "../lib/useReconcile";
import { REASON_MAX, type ReconState } from "../lib/reconcile";

export function ReconcileAccept({ state, engineLive, waiting }: { state: ReconState; engineLive: boolean; waiting: boolean }) {
  const rid = useId(), cid = useId();
  const r = useReconcile(state, engineLive, waiting);
  if (state.ok) {
    return (
      <>
        <p>{RECON_WORDS.agree(state.ts)}</p>
        <p className="muted">{RECON_WORDS.how}</p>
      </>
    );
  }
  const { reason, setReason, choice, setChoice, checked, tick, can, unbooked, views, some, sent, ready } = r;
  return (
    <>
      <p><b>{RECON_WORDS.stopped[0]}</b>{RECON_WORDS.stopped[1]}</p>
      {r.refused && <p role="alert" className="loss">{r.refused}</p>}
      <ul className="recon-list" aria-label="Differences">{views.map((v, i) => (
        <li key={`${state.diffs[i].kind}-${state.diffs[i].symbol ?? ""}-${i}`}>
          <b>{v.head}</b>
          {v.rows.length > 0 && <div className="kv">{v.rows.map(([k, val]) => (
            <span key={k} style={{ display: "contents" }}><span>{k}</span><span /><span className="v">{val}</span></span>))}</div>}
          {v.note && <p className="muted" style={{ fontSize: "var(--t-sm)" }}>{v.note}</p>}
        </li>))}</ul>
      {r.more && <p className="muted">{r.more}</p>}
      <p className="muted" style={{ fontSize: "var(--t-sm)" }}>{r.seen}</p>
      {can && unbooked.length > 0 && (
        <form onSubmit={(e) => { e.preventDefault(); r.send(); }}>
          <h3 className="section-h" style={{ marginTop: "var(--sp-4)" }}>{r.head}</h3>
          <p>For each one: <b>book it</b> puts the shares the broker filled into {NAME}'s books, at the broker's average price for that order
            (the rule can then sell them, and buys in the stock resume), or <b>accept it</b> leaves the books as they are and stops waiting for the report.
            Nothing is bought or sold. The other gaps on this page are looked at again afterwards.</p>
          {unbooked.map((d) => (
            <fieldset key={d.coid!} style={{ border: "none", padding: 0, margin: "var(--sp-3) 0" }}>
              <legend style={{ fontWeight: 600 }}>{d.symbol}</legend>
              {(["book", "accept"] as const).map((a) => (
                <label key={a} style={{ display: "flex", gap: "var(--sp-3)", alignItems: "flex-start", margin: "var(--sp-2) 0" }}>
                  <input type="radio" name={`unbooked-${d.coid}`} checked={(choice[d.coid!] ?? "book") === a} disabled={sent}
                    onChange={() => setChoice((c) => ({ ...c, [d.coid!]: a }))} style={{ flex: "none", marginTop: "var(--sp-hair)" }} />
                  <span>{RECON_WORDS[a]}</span>
                </label>))}
            </fieldset>))}
          <label htmlFor={rid} style={{ display: "block", fontWeight: 600, marginBottom: "var(--sp-2)" }}>Why (kept in the engine's record)</label>
          <input id={rid} type="text" value={reason} maxLength={REASON_MAX} autoComplete="off" style={{ width: "100%" }}
            placeholder="for example: the broker never listed this fill" onChange={(e) => setReason(e.target.value)} disabled={sent} />
          <label htmlFor={cid} style={{ display: "flex", gap: "var(--sp-3)", alignItems: "flex-start", margin: "var(--sp-4) 0" }}>
            <input id={cid} type="checkbox" checked={checked} onChange={(e) => tick(e.target.checked)} disabled={sent} style={{ flex: "none", marginTop: "var(--sp-hair)" }} />
            <span>{RECON_WORDS.compared}</span>
          </label>
          {!engineLive && <p className="muted">{RECON_WORDS.off}</p>}
          <button type="submit" className="primary" style={{ width: "100%" }} disabled={!ready} aria-disabled={!ready}>
            {r.busy ? "Sending…" : "Send my decision"}</button>
          {r.error && <p role="alert" className="loss" style={{ marginTop: "var(--sp-3)" }}>{r.error}</p>}
          {sent && <p role="status" style={{ marginTop: "var(--sp-3)" }}>{RECON_WORDS.sent}</p>}
        </form>
      )}
      {can && unbooked.length === 0 && (
        <form onSubmit={(e) => { e.preventDefault(); r.send(); }}>
          <h3 className="section-h" style={{ marginTop: "var(--sp-4)" }}>{r.head}</h3>
          <p>Accepting means: {NAME} keeps its books as they are, treats {views.filter((v) => v.canAccept).length === 1 ? "this gap" : "these gaps"} as known,
            and <b>starts buying again</b>. Nothing is bought or sold to close the gap. If a number changes later, buys stop again.
            {some ? " The differences marked as not acceptable stay open and keep their own stop on buys." : ""}</p>
          <p>Do this only after you have compared these numbers with the broker's account and know why they differ.</p>
          <label htmlFor={rid} style={{ display: "block", fontWeight: 600, marginBottom: "var(--sp-2)" }}>Why they differ (kept in the engine's record)</label>
          <input id={rid} type="text" value={reason} maxLength={REASON_MAX} autoComplete="off" style={{ width: "100%" }}
            placeholder="for example: a broker fee the books don't include" onChange={(e) => setReason(e.target.value)} disabled={sent} />
          <label htmlFor={cid} style={{ display: "flex", gap: "var(--sp-3)", alignItems: "flex-start", margin: "var(--sp-4) 0" }}>
            <input id={cid} type="checkbox" checked={checked} onChange={(e) => tick(e.target.checked)} disabled={sent} style={{ flex: "none", marginTop: "var(--sp-hair)" }} />
            <span>{RECON_WORDS.compared}</span>
          </label>
          {!engineLive && <p className="muted">The engine isn't running, so it can't accept anything now. Start it, then come back.</p>}
          <button type="submit" className="primary" style={{ width: "100%" }} disabled={!ready} aria-disabled={!ready}>
            {r.busy ? "Sending…" : "Accept the difference and resume buys"}</button>
          {r.error && <p role="alert" className="loss" style={{ marginTop: "var(--sp-3)" }}>{r.error}</p>}
          {sent && <p role="status" style={{ marginTop: "var(--sp-3)" }}>{RECON_WORDS.sent}</p>}
        </form>
      )}
    </>
  );
}
