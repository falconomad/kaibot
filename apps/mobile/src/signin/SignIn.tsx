// Signed out, or signed in but not (yet) in: the web's pages/SignIn.tsx and Member.tsx, the same words from the same
// module: a code to type, or the e-mail's button, which opens this app (app/open.tsx).
import { router } from "expo-router";
import { useEffect, useState } from "react";
import { isCode, LOST_AUTHENTICATOR } from "@kaibot/shared/mfa";
import { ABOUT, APP_LEAD, APP_SENT, MEMBER_WHY, MFA_LEAD, PHONE_NOTE, WELCOME, gateWords } from "@kaibot/shared/signinwords";
import { useAuth } from "../auth";
import { useOnline } from "../net";
import { T } from "../ui/Text";
import { Act, Field, InPage, LineLink, Problem, Small, Title, WayIn } from "./Card";
import { CodeEntry } from "./CodeEntry";
import { codeDone, codeWaits } from "./step";

/** The page for whoever is not inside (app/sign-in.tsx). */
export function SignIn() {
  const { state } = useAuth();
  if (state.kind === "member") return <WayIn glow={false}><Member name={state.name} /></WayIn>;
  if (state.kind === "notOwner") return <WayIn glow={false}><NotOwner {...state} /></WayIn>;
  return <WayIn glow>{state.kind === "needsSecondFactor" ? <SecondFactor email={state.session.user.email} /> : <EmailForm set={state.kind !== "unconfigured"} />}</WayIn>;
}

function EmailForm({ set }: { set: boolean }) {
  const { sendCode } = useAuth();
  const [email, setEmail] = useState(""), [busy, setBusy] = useState(false), [sent, setSent] = useState(false), [err, setErr] = useState<string | null>(null);
  useEffect(() => { let on = true; void codeWaits().then((e) => { if (on && e) { setEmail((now) => now || e); setSent(true); } }); return () => { on = false; }; }, []);
  const send = async () => {
    if (busy) return;
    setBusy(true); setErr(null);
    const e = await sendCode(email);
    setBusy(false); setErr(e);
    if (!e) setSent(true);
  };
  if (!set) return <InPage><Title>Sign in</Title><T tone="text2">This copy of the app does not know your kaibo yet: its two settings are missing. apps/mobile/README.md says where they go.</T></InPage>;
  if (sent)
    return (
      <InPage step="code">
        <Title>Enter the code from your email</Title>
        <T tone="text2">{APP_SENT(email.trim())}</T>
        <Small>{PHONE_NOTE}</Small>
        <CodeEntry email={email} />
        <Act label="Use a different email" onPress={() => { setSent(false); void codeDone(); }} />
      </InPage>
    );
  return (
    <InPage>
      <Title>Sign in</Title>
      <T>{ABOUT}</T>
      <T tone="text2">{APP_LEAD}</T>
      <Field label="Email" value={email} onChangeText={setEmail} onSubmitEditing={() => void send()} keyboardType="email-address" autoCapitalize="none" autoComplete="email" textContentType="emailAddress" returnKeyType="send" />
      {err && <Problem>{err}</Problem>}
      <Act primary label={busy ? "Sending…" : "Email me a code"} busy={busy} onPress={() => void send()} />
      <LineLink before="Got an invite?" link="Register with your code" onPress={() => router.push("/register")} />
    </InPage>
  );
}

function SecondFactor({ email }: { email: string | undefined }) {
  const { verifySecondFactor, signOut, entering } = useAuth();
  const [code, setCode] = useState(""), [busy, setBusy] = useState(false), [err, setErr] = useState<string | null>(null);
  const wait = busy || entering;
  const check = async () => {
    if (wait || !isCode(code)) return;
    setBusy(true);
    const e = await verifySecondFactor(code);
    setBusy(false); setErr(e);
    if (e) setCode("");
  };
  return (
    <InPage>
      <Title>Enter your code</Title>
      <T tone="text2">{MFA_LEAD(email)}</T>
      <Field label="6-digit code" value={code} onChangeText={setCode} onSubmitEditing={() => void check()} keyboardType="number-pad" textContentType="oneTimeCode" autoComplete="one-time-code" maxLength={7} />
      {err && <Problem>{err}</Problem>}
      <Act primary label={wait ? "Checking…" : "Continue"} busy={wait} disabled={!isCode(code)} onPress={() => void check()} />
      <Act label="Sign out" onPress={() => void signOut()} />
      <Small>{LOST_AUTHENTICATOR.replace(" here in Settings", " in Settings")}</Small>
    </InPage>
  );
}

function NotOwner({ failed, paused, error, retry }: { failed: boolean; paused: boolean; error: unknown; retry: () => void }) {
  const { signOut } = useAuth(), online = useOnline();
  const w = gateWords({ failed, online, paused, error });
  return (
    <InPage logo={false}>
      <Title>{w.title}</Title>
      <T tone="text2">{w.why}</T>
      {failed && <Act label="Try again" onPress={retry} />}
      {!w.offline && !w.unreachable && <Act label="Sign out" onPress={() => void signOut()} />}
    </InPage>
  );
}

function Member({ name }: { name: string | null }) {
  const { signOut } = useAuth();
  return (
    <InPage logo={false}>
      <Title>{WELCOME(name)}</Title>
      <T tone="text2">{MEMBER_WHY}</T>
      <Act label="Sign out" onPress={() => void signOut()} />
    </InPage>
  );
}
