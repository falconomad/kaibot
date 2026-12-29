import { ListRow } from "./Cards";
import { Sheet } from "./Sheet";
import { useState } from "react";
import { supa } from "../lib/api";
import { NAME } from "../brand/brand";
import { couldNot } from "../lib/errorwords";
import { LOST_AUTHENTICATOR, isCode } from "../lib/mfa";
import { MFA_WORDS, added, factorName, removeFactor, useMfa, type Factor } from "../lib/useMfa";

// Settings, "Two-factor sign-in" (owner steps Dec, step 18; #892). Supabase Auth's TOTP: add an authenticator app (QR
// code or the secret typed in), confirm it with a 6-digit code, list the apps and remove one. Once one is confirmed,
// every new sign-in asks for a code (main.tsx Gate, lib/mfa.ts). Nothing here makes it compulsory for anyone. A row of
// the Account list; the apps and the form are in its sheet, and closing it loses nothing of a half-done setup.

function RemoveCell({ f, last, onDone }: { f: Factor; last: boolean; onDone: (msg: string, ok: boolean) => void }) {
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const name = factorName(f);
  async function remove() {
    setBusy(true);
    const r = await removeFactor(supa.auth, f, last);
    onDone(r.msg, r.ok);
    setBusy(false); setAsking(false);
  }
  if (!asking) return <button type="button" aria-label={`Remove ${name}`} onClick={() => setAsking(true)}>Remove</button>;
  return (
    <span style={{ display: "inline-flex", gap: "var(--sp-2)", alignItems: "center" }}>
      <button type="button" className="danger" disabled={busy} aria-label={`Yes, remove ${name}`} onClick={remove}>
        {busy ? "Removing…" : "Yes, remove"}</button>
      <button type="button" disabled={busy} onClick={() => setAsking(false)}>Keep</button>
    </span>
  );
}

export function MfaCard() {
  const m = useMfa(supa.auth);
  const { list, enrolling, code, setCode, state, err, note, factors, verified, start, cancel, afterRemove } = m;
  const [copied, setCopied] = useState(""), [open, setOpen] = useState(false);
  async function copyKey(secret: string) {
    try { await navigator.clipboard.writeText(secret); setCopied(MFA_WORDS.copied); } catch { setCopied(MFA_WORDS.noCopy); }
  }

  const on = verified.length > 0;
  return (<>
    <ListRow icon="key" tone="amber" title="Two-factor sign-in" onPress={() => setOpen(true)} state={on ? { tone: "green", word: "On" } : undefined}
      sub={list.isPending ? MFA_WORDS.wait : list.isError ? "Couldn't load your authenticator apps" : on ? MFA_WORDS.rowOn : MFA_WORDS.rowOff} />
    <Sheet open={open} onClose={() => setOpen(false)} title="Two-factor sign-in">
      <p className="muted" style={{ fontSize: "var(--t-sm)", marginTop: 0 }}>
        {m.lead}
      </p>

      {verified.length > 0 && <p className="muted" style={{ fontSize: "var(--t-cap)", marginTop: 0 }}>{LOST_AUTHENTICATOR}</p>}

      {list.isError && <p className="loss" role="alert">{couldNot("Couldn't load your authenticator apps", list.error)}{" "}
        <button type="button" onClick={() => { void list.refetch(); }}>Try again</button></p>}

      {factors.length > 0 && (
        <ul aria-label="Authenticator apps" style={{ listStyle: "none", padding: 0, margin: "0 0 var(--sp-3)", display: "grid", gap: "var(--sp-2)" }}>
          {factors.map((f) => (
            <li key={f.id} style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "var(--sp-3)" }}>
              <span style={{ flex: "1 1 220px" }}><b>{f.friendly_name || "Authenticator app"}</b>
                <span className="muted">{f.status === "verified" ? "" : " · not confirmed"}{added(f.created_at)}</span></span>
              <RemoveCell f={f} last={verified.length === 1} onDone={afterRemove} />
            </li>))}
        </ul>
      )}

      {note && <p className={note.ok ? "gain" : "loss"} role={note.ok ? "status" : "alert"}>{note.msg}</p>}

      {enrolling ? (
        <form onSubmit={(e) => { e.preventDefault(); void m.confirm(); }} style={{ display: "grid", gap: "var(--sp-3)" }}>
          <p style={{ margin: 0 }}>{MFA_WORDS.scan}</p>
          <img src={enrolling.qr} alt={`QR code to add ${NAME} to your authenticator app`} width={180} height={180}
            style={{ background: "#fff", padding: "var(--sp-2)", borderRadius: "var(--r-tag)" }} />
          <p style={{ margin: 0 }}>{MFA_WORDS.type}</p>
          <code aria-label="Secret key" style={{ wordBreak: "break-all", userSelect: "all" }}>{enrolling.secret}</code>
          {/* M-11 (audit 4, #1268): on the phone itself the QR code can't be scanned by the same phone. The otpauth link opens
              the authenticator app with the key filled in; the key can be copied instead of typed. */}
          <div style={{ display: "flex", gap: "var(--sp-2)", flexWrap: "wrap" }}>
            {enrolling.uri?.startsWith("otpauth://") && <a className="btn" href={enrolling.uri}
              style={{ display: "inline-flex", alignItems: "center", textDecoration: "none" }}>{MFA_WORDS.open}</a>}
            <button type="button" onClick={() => { void copyKey(enrolling.secret); }}>{MFA_WORDS.copy}</button>
          </div>
          {copied && <p className="muted" role="status" style={{ margin: 0 }}>{copied}</p>}
          <label className="cap" htmlFor="mfa-new-code">{MFA_WORDS.code}</label>
          <input id="mfa-new-code" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9 ]*" maxLength={7} required
            value={code} onChange={(e) => setCode(e.target.value)} />
          {state === "error" && <p className="loss" style={{ margin: 0 }} role="alert">{err}</p>}
          <div style={{ display: "flex", gap: "var(--sp-2)", flexWrap: "wrap" }}>
            <button className="primary" disabled={state === "busy" || !isCode(code)}>{state === "busy" ? MFA_WORDS.checking : MFA_WORDS.on}</button>
            <button type="button" disabled={state === "busy"} onClick={() => { void cancel(); }}>Cancel</button>
          </div>
        </form>
      ) : (
        <>
          {state === "error" && <p className="loss" role="alert">{err}</p>}
          <button type="button" className={verified.length ? undefined : "primary"} disabled={state === "busy" || list.isPending}
            onClick={() => { setCopied(""); void start(); }}>{state === "busy" ? MFA_WORDS.starting : verified.length ? MFA_WORDS.another : MFA_WORDS.add}</button>
        </>
      )}
    </Sheet>
  </>);
}
