import { CardHead } from "./Tiles";
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { supa } from "../lib/api";
import { NAME } from "../brand/brand";
import { LOST_AUTHENTICATOR, cleanCode, codeError, isCode } from "../lib/mfa";
import { dateWord } from "../lib/fmt";

// Settings, "Two-factor sign-in" (owner steps Dec, step 18; #892). Supabase Auth's TOTP: add an authenticator app (QR
// code or the secret typed in), confirm it with a 6-digit code, list the apps and remove one. Once one is confirmed,
// every new sign-in asks for a code (main.tsx Gate, lib/mfa.ts). Nothing here makes it compulsory for anyone.

type Factor = { id: string; friendly_name?: string; factor_type: string; status: string; created_at: string };
type Enrolling = { id: string; qr: string; secret: string; /** otpauth://totp/... (Supabase's `totp.uri`) */ uri?: string };

export const FACTORS_KEY = ["mfa-factors"] as const;

async function listFactors(): Promise<Factor[]> {
  const { data, error } = await supa.auth.mfa.listFactors();
  if (error) throw error;
  return (data?.all ?? []).filter((f) => f.factor_type === "totp");
}

const added = (iso: string) => {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : ` · added ${dateWord(d)}`;
};

function RemoveCell({ f, last, onDone }: { f: Factor; last: boolean; onDone: (msg: string, ok: boolean) => void }) {
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const name = f.friendly_name || "Authenticator app";
  async function remove() {
    setBusy(true);
    const { error } = await supa.auth.mfa.unenroll({ factorId: f.id });
    if (error) onDone(error.message, false);
    else {
      // The session still says aal2 until its token is renewed; renew it so it matches the account (best effort).
      await supa.auth.refreshSession().catch(() => {});
      onDone(last && f.status === "verified" ? `${name} removed. Sign-in no longer asks for a code.` : `${name} removed.`, true);
    }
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
  const qc = useQueryClient();
  const list = useQuery({ queryKey: FACTORS_KEY, queryFn: listFactors, staleTime: 30_000 });
  const [enrolling, setEnrolling] = useState<Enrolling | null>(null);
  const [copied, setCopied] = useState("");
  async function copyKey(secret: string) {
    try { await navigator.clipboard.writeText(secret); setCopied("Key copied. Paste it into your authenticator app."); }
    catch { setCopied("Couldn't copy: select the key and copy it."); }
  }
  const [code, setCode] = useState("");
  const [state, setState] = useState<"idle" | "busy" | "error">("idle");
  const [err, setErr] = useState("");
  const [note, setNote] = useState<{ msg: string; ok: boolean } | null>(null);
  const factors = list.data ?? [];
  const verified = factors.filter((f) => f.status === "verified");
  const refresh = () => qc.invalidateQueries({ queryKey: FACTORS_KEY });

  async function start() {
    setState("busy"); setNote(null); setErr("");
    // Supabase wants a name unique per account; the time keeps a second app (or a retry) from clashing.
    const { data, error } = await supa.auth.mfa.enroll({ factorType: "totp",
      friendlyName: `Authenticator app ${new Date().toISOString().slice(0, 16).replace("T", " ")}` });
    if (error || !data) { setErr(error?.message ?? "Supabase didn't answer."); setState("error"); return; }
    setEnrolling({ id: data.id, qr: data.totp.qr_code, secret: data.totp.secret, uri: data.totp.uri });
    setCode(""); setState("idle");
  }

  async function cancel() {
    // The factor stays "unverified" on the account until removed; remove it so the list stays clean.
    if (enrolling) await supa.auth.mfa.unenroll({ factorId: enrolling.id }).catch(() => {});
    setEnrolling(null); setCode(""); setState("idle"); setErr("");
    void refresh();
  }

  async function confirm(e: React.FormEvent) {
    e.preventDefault();
    if (!enrolling || !isCode(code)) return;
    setState("busy");
    const { error } = await supa.auth.mfa.challengeAndVerify({ factorId: enrolling.id, code: cleanCode(code) });
    if (error) { setErr(codeError(error)); setState("error"); setCode(""); return; }
    setEnrolling(null); setCode(""); setState("idle");
    setNote({ msg: "Two-factor sign-in is on. Every new sign-in now asks for a code from your app.", ok: true });
    void refresh();
  }

  function afterRemove(msg: string, ok: boolean) { setNote({ msg, ok }); if (ok) void refresh(); }

  return (
    <section className="card ti-card tn-cyan" aria-labelledby="mfa-h">
      <CardHead icon="key" id="mfa-h">Two-factor sign-in</CardHead>
      <p className="muted" style={{ fontSize: "var(--t-sm)", marginTop: 0 }}>
        {list.isPending ? "Sign-in can also ask for the 6-digit code from an authenticator app."
          : verified.length > 0 ? "On. Each new sign-in asks for the 6-digit code from your authenticator app after the email link."
          : "Off. Add an authenticator app (1Password, Google Authenticator, Authy …) and sign-in will also ask for its 6-digit code."}
      </p>

      {verified.length > 0 && <p className="muted" style={{ fontSize: "var(--t-cap)", marginTop: 0 }}>{LOST_AUTHENTICATOR}</p>}

      {list.isError && <p className="loss" role="alert">Couldn't load your authenticator apps: {(list.error as Error).message}{" "}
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
        <form onSubmit={confirm} style={{ display: "grid", gap: "var(--sp-3)" }}>
          <p style={{ margin: 0 }}>1. Scan this QR code with your authenticator app.</p>
          <img src={enrolling.qr} alt={`QR code to add ${NAME} to your authenticator app`} width={180} height={180}
            style={{ background: "#fff", padding: "var(--sp-2)", borderRadius: "var(--r-tag)" }} />
          <p style={{ margin: 0 }}>Or type this key into the app:</p>
          <code aria-label="Secret key" style={{ wordBreak: "break-all", userSelect: "all" }}>{enrolling.secret}</code>
          {/* M-11 (audit 4, #1268): on the phone itself the QR code can't be scanned by the same phone. The otpauth link opens
              the authenticator app with the key filled in; the key can be copied instead of typed. */}
          <div style={{ display: "flex", gap: "var(--sp-2)", flexWrap: "wrap" }}>
            {enrolling.uri?.startsWith("otpauth://") && <a className="btn" href={enrolling.uri}
              style={{ display: "inline-flex", alignItems: "center", textDecoration: "none" }}>Open in your authenticator app</a>}
            <button type="button" onClick={() => { void copyKey(enrolling.secret); }}>Copy the key</button>
          </div>
          {copied && <p className="muted" role="status" style={{ margin: 0 }}>{copied}</p>}
          <label className="cap" htmlFor="mfa-new-code">2. The 6-digit code the app shows</label>
          <input id="mfa-new-code" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9 ]*" maxLength={7} required
            value={code} onChange={(e) => setCode(e.target.value)} />
          {state === "error" && <p className="loss" style={{ margin: 0 }} role="alert">{err}</p>}
          <div style={{ display: "flex", gap: "var(--sp-2)", flexWrap: "wrap" }}>
            <button className="primary" disabled={state === "busy" || !isCode(code)}>{state === "busy" ? "Checking…" : "Turn on"}</button>
            <button type="button" disabled={state === "busy"} onClick={() => { void cancel(); }}>Cancel</button>
          </div>
        </form>
      ) : (
        <>
          {state === "error" && <p className="loss" role="alert">{err}</p>}
          <button type="button" className={verified.length ? undefined : "primary"} disabled={state === "busy" || list.isPending}
            onClick={() => { void start(); }}>{state === "busy" ? "Starting…" : verified.length ? "Add another app" : "Add an authenticator app"}</button>
        </>
      )}
    </section>
  );
}
