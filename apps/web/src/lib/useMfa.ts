// Two-factor sign-in in Settings (#892), without DOM: add an authenticator app, confirm it with a code, remove one. Each
// app passes its own signed-in auth client. Nothing here makes it compulsory for anyone.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { codeError, mayHaveArrived, plainError } from "./errorwords";
import { dateWord } from "./fmt";
import { cleanCode, isCode, isGone } from "./mfa";

/** What of Supabase's auth client this uses. */
export interface MfaAuth { refreshSession: () => Promise<unknown>; mfa: {
  listFactors: () => Promise<{ data: { all: Factor[] } | null; error: Error | null }>;
  enroll: (o: { factorType: "totp"; friendlyName: string }) => Promise<{ data: { id: string; totp: { qr_code: string; secret: string; uri: string } } | null; error: Error | null }>;
  unenroll: (o: { factorId: string }) => Promise<{ error: (Error & { code?: string }) | null }>;
  challengeAndVerify: (o: { factorId: string; code: string }) => Promise<{ error: (Error & { code?: string }) | null }> } }

export type Factor = { id: string; friendly_name?: string; factor_type: string; status: string; created_at: string };
type Enrolling = { id: string; qr: string; secret: string; /** otpauth://totp/... (Supabase's `totp.uri`) */ uri?: string };

export const FACTORS_KEY = ["mfa-factors"] as const;

async function listFactors(auth: MfaAuth): Promise<Factor[]> {
  const { data, error } = await auth.mfa.listFactors();
  if (error) throw error;
  return (data?.all ?? []).filter((f) => f.factor_type === "totp");
}

export const added = (iso: string) => {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : ` · added ${dateWord(d)}`;
};

export const factorName = (f: Factor) => f.friendly_name || "Authenticator app";
/** Remove one app; the words for how it went. */
export async function removeFactor(auth: MfaAuth, f: Factor, last: boolean): Promise<{ msg: string; ok: boolean }> {
  const { error } = await auth.mfa.unenroll({ factorId: f.id });
  if (error && !isGone(error)) return { msg: plainError(error), ok: false }; // gone: an earlier press removed it, its answer was lost
  // The session still says aal2 until its token is renewed; renew it so it matches the account (best effort).
  await auth.refreshSession().catch(() => {});
  return { ok: true, msg: last && f.status === "verified" ? `${factorName(f)} removed. Sign-in no longer asks for a code.` : `${factorName(f)} removed.` };
}

async function isOn(auth: MfaAuth, id: string) {
  const l = await listFactors(auth).catch(() => []);
  if (!l.some((f) => f.id === id && f.status === "verified")) return false;
  await auth.refreshSession().catch(() => {});
  return true;
}
export function useMfa(auth: MfaAuth) {
  const qc = useQueryClient();
  const list = useQuery({ queryKey: FACTORS_KEY, queryFn: () => listFactors(auth), staleTime: 30_000 });
  const [enrolling, setEnrolling] = useState<Enrolling | null>(null);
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
    const { data, error } = await auth.mfa.enroll({ factorType: "totp",
      friendlyName: `Authenticator app ${new Date().toISOString().slice(0, 16).replace("T", " ")}` });
    if (error || !data) { setErr(plainError(error)); setState("error"); return; }
    setEnrolling({ id: data.id, qr: data.totp.qr_code, secret: data.totp.secret, uri: data.totp.uri });
    setCode(""); setState("idle");
  }

  async function cancel() {
    // The factor stays "unverified" on the account until removed; remove it so the list stays clean.
    if (enrolling) await auth.mfa.unenroll({ factorId: enrolling.id }).catch(() => {});
    setEnrolling(null); setCode(""); setState("idle"); setErr("");
    void refresh();
  }

  async function confirm() {
    if (!enrolling || !isCode(code)) return;
    setState("busy");
    const { error } = await auth.mfa.challengeAndVerify({ factorId: enrolling.id, code: cleanCode(code) });
    // no answer: it may be on all the same. The account's own list says so, and this session must learn that it gave a code.
    if (error && !(mayHaveArrived(error) && await isOn(auth, enrolling.id))) { setErr(codeError(error)); setState("error"); setCode(""); return; }
    setEnrolling(null); setCode(""); setState("idle");
    setNote({ msg: "Two-factor sign-in is on. Every new sign-in now asks for a code from your app.", ok: true });
    void refresh();
  }

  function afterRemove(msg: string, ok: boolean) { setNote({ msg, ok }); void refresh(); } // a no may be a lost answer: the list says what is there

  return { list, enrolling, code, setCode, state, err, note, factors, verified, start, cancel, confirm, afterRemove,
    lead: list.isPending ? "Sign-in can also ask for the 6-digit code from an authenticator app."
      : verified.length > 0 ? "On. Each new sign-in asks for the 6-digit code from your authenticator app after the email link."
      : "Off. Add an authenticator app (1Password, Google Authenticator, Authy …) and sign-in will also ask for its 6-digit code." };
}
export const MFA_WORDS = { scan: "1. Scan this QR code with your authenticator app.", type: "Or type this key into the app:", open: "Open in your authenticator app", copy: "Copy the key", copied: "Key copied. Paste it into your authenticator app.",
  noCopy: "Couldn't copy: select the key and copy it.", code: "2. The 6-digit code the app shows", on: "Turn on", checking: "Checking…", add: "Add an authenticator app", another: "Add another app", starting: "Starting…",
  wait: "A code from an app, as well as the email", rowOn: "Each new sign-in asks for a code from your app", rowOff: "Off. Add an authenticator app" } as const;
