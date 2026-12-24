// The code from the e-mail (the web's pwa/CodeEntry.tsx): 6 to 10 digits, whatever is pasted or filled in around them.
import { useState } from "react";
import { isEmailCode } from "@kaibot/shared/emailcode";
import { useAuth } from "../auth";
import { Act, Field, Problem } from "./Card";

export function CodeEntry({ email, action = "Sign in" }: { email: string; action?: string }) {
  const { verifyCode } = useAuth();
  const [code, setCode] = useState(""), [busy, setBusy] = useState(false), [err, setErr] = useState<string | null>(null);
  const check = async () => {
    if (busy || !isEmailCode(code)) return;
    setBusy(true); setErr(null);
    // signed in: the session's listener takes over and asks for the authenticator code next, if the account has one
    // and the button keeps "Checking…" until this card is taken away
    const e = await verifyCode(email, code);
    if (e) { setErr(e); setBusy(false); }
  };
  return (
    <>
      <Field label="Code from the email" value={code} onChangeText={(v) => { setCode(v); setErr(null); }} onSubmitEditing={() => void check()} keyboardType="number-pad" textContentType="oneTimeCode" autoComplete="one-time-code" autoCapitalize="none" />
      {err && <Problem>{err}</Problem>}
      <Act primary label={busy ? "Checking…" : action} busy={busy} disabled={!isEmailCode(code)} onPress={() => void check()} />
    </>
  );
}
