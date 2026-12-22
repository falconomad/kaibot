import { CardHead } from "./Tiles";
import "./invitecard.css";
import { INVITE_STATUS, INVITE_WORDS, NOT_APPLIED, absoluteLink, mailto, revokeInvite, useInvites } from "../lib/useInvites";
import { useState } from "react";
import { type InviteRow } from "../lib/api";
import { INVITE_EMAIL_HELP } from "../lib/invites";
import { dateWord } from "../lib/fmt";

// "Invite someone" (stakeholder, 24 Nov 2026; migration 0045). The dashboard holds no service key, so it cannot send
// an email itself: it shows the link and the code to copy or share by mail. Supabase Auth sends the invitee their own
// email (the link that creates the account) when they register.

export { NOT_APPLIED, REVOKE_NOT_APPLIED, absoluteLink, mailto } from "../lib/useInvites";

/** Revoke (0046, #635): shown only where kb_invite_list says can_revoke (absent before 0046), asked once more before
 * it is sent. A revoked code admits nobody; a new invite for the email gets a new code. */
function RevokeCell({ invite, onDone }: { invite: InviteRow; onDone: (msg: string, ok: boolean, email: string) => void }) {
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  if (!invite.can_revoke || invite.status !== "open") return null;
  async function revoke() {
    setBusy(true);
    const r = await revokeInvite(invite);
    onDone(r.msg, r.ok, invite.email);
    setBusy(false); setAsking(false);
  }
  if (!asking) {
    return <button type="button" aria-label={`Revoke invite for ${invite.email}`} onClick={() => setAsking(true)}>Revoke</button>;
  }
  return (
    <span style={{ display: "inline-flex", gap: "var(--sp-2)", alignItems: "center" }}>
      <button type="button" className="danger" disabled={busy} aria-label={`Yes, revoke invite for ${invite.email}`}
        onClick={revoke}>{busy ? "Revoking…" : "Yes, revoke"}</button>
      <button type="button" disabled={busy} onClick={() => setAsking(false)}>Keep</button>
    </span>
  );
}

export function InviteCard() {
  const v = useInvites();
  const { list, email, setEmail, state, err, made, revoked, afterRevoke } = v;
  const [copied, setCopied] = useState("");
  async function copy(what: "link" | "code", value: string) {
    try { await navigator.clipboard.writeText(value); setCopied(INVITE_WORDS.copied[what]); } catch { setCopied(INVITE_WORDS.noCopy); }
  }

  if (list.data === null) {
    return (
      <section className="card ti-card tn-blue" aria-labelledby="inv-h">
        <CardHead icon="people" id="inv-h">Invite someone</CardHead>
        <p className="muted" role="status" style={{ marginBottom: 0 }}>{NOT_APPLIED}</p>
      </section>
    );
  }
  const { left } = v;
  const link = made ? absoluteLink(made.link) : "";
  return (
    <section className="card ti-card tn-blue" aria-labelledby="inv-h">
      <CardHead icon="people" id="inv-h">Invite someone</CardHead>
      <p className="muted" style={{ fontSize: "var(--t-cap)" }}>{v.lead}</p>
      <form onSubmit={(e) => { e.preventDefault(); setCopied(""); void v.create(); }} style={{ display: "flex", gap: "var(--sp-2)", flexWrap: "wrap", alignItems: "end" }}>
        <span style={{ display: "grid", gap: "var(--sp-1)", flex: "1 1 220px" }}>
          <label className="cap" htmlFor="inv-email">Their email</label>
          <input id="inv-email" type="email" required autoComplete="off" value={email} onChange={(e) => setEmail(e.target.value)} />
        </span>
        <button className="primary" disabled={state === "sending" || !email.trim() || left === 0}>
          {state === "sending" ? "Creating…" : "Create invite"}</button>
      </form>
      {state === "error" && <p className="loss" role="alert">{err}</p>}
      {list.isError && <p className="loss" role="alert">Couldn't load your invites: {(list.error as Error).message}</p>}
      {made && (
        <div role="status" style={{ display: "grid", gap: "var(--sp-2)", marginTop: "var(--sp-3)" }}>
          <p style={{ margin: 0 }}>{INVITE_WORDS.ready(made.reused)}<b>{made.email}</b>{INVITE_WORDS.send}</p>
          <label className="cap" htmlFor="inv-link">Link</label>
          <input id="inv-link" readOnly value={link} onFocus={(e) => e.currentTarget.select()} />
          <span className="cap">Code</span>
          <span className="num" style={{ fontSize: "var(--t-md)", letterSpacing: 1 }}>{made.code}</span>
          <div style={{ display: "flex", gap: "var(--sp-2)", flexWrap: "wrap" }}>
            <button type="button" onClick={() => copy("link", link)}>Copy link</button>
            <button type="button" onClick={() => copy("code", made.code)}>Copy code</button>
            <a className="btn" style={{ display: "inline-flex", alignItems: "center", textDecoration: "none" }} href={mailto(made, link)}>Share by email</a>
          </div>
          {copied && <p className="muted" style={{ margin: 0 }}>{copied}</p>}
          <p className="muted" style={{ margin: 0, fontSize: "var(--t-cap)" }}>{INVITE_EMAIL_HELP}</p>
        </div>
      )}
      {!!list.data?.invites.length && (
        <table className="list invite-table" aria-label="Invites" style={{ marginTop: "var(--sp-3)" }}>
          <thead><tr><th>Email</th><th>Status</th><th className="r">Expires</th>
            {/* position: relative keeps the absolute .sr-only label inside the table's sideways scroller on a phone; without
                it the label sat past the screen edge and made the page 397 px wide at 375 and 390 px */}
            {list.data.invites.some((i) => i.can_revoke) && <th style={{ position: "relative" }}><span className="sr-only">Revoke</span></th>}</tr></thead>
          <tbody>{list.data.invites.map((i) => (
            <tr key={i.id}><td className="inv-email">{i.email}</td><td data-label="Status">{INVITE_STATUS[i.status] ?? i.status}</td>
              {/* #1335 b: on phones each invite is a row of its own (app.css), the expiry in words, never cut to "Exp" */}
              <td className="r num" data-label="Expires">{i.status === "open" ? dateWord(i.expires_at) : "—"}</td>
              {list.data!.invites.some((x) => x.can_revoke) && <td className="r"><RevokeCell invite={i} onDone={afterRevoke} /></td>}</tr>
          ))}</tbody>
        </table>
      )}
      {revoked && <p className={revoked.ok ? "muted" : "loss"} role={revoked.ok ? "status" : "alert"}>{revoked.msg}</p>}
    </section>
  );
}
