// Register with an invite (the web's pages/Register.tsx): the code is checked first (kb_invite_check), then the e-mail
// with the one-time code makes the account. The database refuses the account anyway without an open invite for that
// address, so this page decides nothing.
import { router, useLocalSearchParams } from "expo-router";
import { useEffect, useState } from "react";
import { REGISTER_LEAD } from "@kaibot/shared/signinwords";
import { useAuth } from "../auth";
import { Button } from "../ui/Button";
import { T } from "../ui/Text";
import { Act, Field, InPage, LineLink, Problem, Title, WayIn } from "./Card";
import { CodeEntry } from "./CodeEntry";

/** The web says "a link to finish"; on the phone it is the code of the same e-mail. */
const LEAD = REGISTER_LEAD.replace("a link to finish", "a code to finish");
const toSignIn = () => { if (router.canGoBack()) router.back(); else router.replace("/sign-in"); };

export function Register() {
  const { register, state } = useAuth();
  // registered, and not the owner: the member's page, the second factor and "not your account" are all the sign-in page's
  const on = state.kind === "member" || state.kind === "notOwner" || state.kind === "needsSecondFactor";
  useEffect(() => { if (on) router.dismissTo("/sign-in"); }, [on]);
  const q = useLocalSearchParams<{ invite?: string; code?: string }>();
  const [code, setCode] = useState(() => String(q.invite ?? q.code ?? "").trim().slice(0, 40)), [name, setName] = useState(""), [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false), [sent, setSent] = useState(false), [err, setErr] = useState<string | null>(null);
  const ready = !!code.trim() && !!name.trim() && !!email.trim();
  const go = async () => {
    if (busy || !ready) return;
    setBusy(true); setErr(null);
    const e = await register(code, name, email);
    setBusy(false); setErr(e);
    if (!e) setSent(true);
  };
  if (sent)
    return (
      <WayIn glow><InPage step="code">
        <Title>Check your email</Title>
        <T tone="text2">{`We sent a code to ${email.trim()}. Type it here to finish registering. After that, sign in any time with your email on the sign-in page.`}</T>
        <CodeEntry email={email} action="Finish registering" />
        <Button kind="link" label="Go to sign-in" onPress={toSignIn} />
      </InPage></WayIn>
    );
  return (
    <WayIn glow><InPage>
      <Title>Register with an invite</Title>
      <T tone="text2">{LEAD}</T>
      <Field label="Invite code" value={code} onChangeText={setCode} placeholder="XXXX-XXXX-XXXX-XXXX" autoCapitalize="characters" autoComplete="off" textContentType="none" />
      <Field label="Your name" value={name} onChangeText={setName} maxLength={60} autoComplete="name" textContentType="name" autoCapitalize="words" />
      <Field label="Email" value={email} onChangeText={setEmail} onSubmitEditing={() => void go()} keyboardType="email-address" autoCapitalize="none" autoComplete="email" textContentType="emailAddress" />
      {err && <Problem>{err}</Problem>}
      <Act primary label={busy ? "Checking…" : "Register"} busy={busy} disabled={!ready} onPress={() => void go()} />
      <LineLink before="Have an account?" link="Sign in" onPress={toSignIn} />
    </InPage></WayIn>
  );
}
