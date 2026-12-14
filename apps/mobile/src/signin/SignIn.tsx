// Sign-in, natively: the e-mail, then the code from the e-mail, then (if the account has one) the authenticator code.
// The web's words (pages/SignIn.tsx) where the step is the same. Invite-only: registering stays on the web for now
// (its own M33 issue).
import { useState } from "react";
import { KeyboardAvoidingView, Platform, TextInput, View } from "react-native";
import { EMAIL_CODE_MAX } from "@kaibot/shared/emailcode";
import { LOST_AUTHENTICATOR } from "@kaibot/shared/mfa";
import { NAME } from "@kaibot/shared/brand";
import { useAuth } from "../auth";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { T } from "../ui/Text";

export function SignIn() {
  const t = useTheme();
  const { state, sendCode, verifyCode, verifySecondFactor } = useAuth();
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const run = async (f: () => Promise<string | null>, after?: () => void) => {
    setBusy(true); setErr(null);
    const e = await f().catch((x: unknown) => (x instanceof Error ? x.message : "Something went wrong."));
    setBusy(false);
    if (e) setErr(e); else after?.();
  };
  const input = { minHeight: t.size.btn, borderRadius: t.radius.input, borderWidth: 1, borderColor: t.c.lineStrong, color: t.c.text,
    paddingHorizontal: t.space[4], fontSize: t.type.md, backgroundColor: t.c.surface };

  let body;
  if (state.kind === "unconfigured")
    body = <T tone="text2">This copy of the app has no project set. See apps/mobile/README.md, step 3: the two values go in apps/mobile/.env.</T>;
  else if (state.kind === "needsSecondFactor")
    body = (
      <>
        <T size="lg" weight="600" accessibilityRole="header">Enter your code</T>
        <T tone="text2">Open your authenticator app and type the 6-digit code for {NAME}.</T>
        <TextInput accessibilityLabel="6-digit code" value={code} onChangeText={setCode} keyboardType="number-pad" textContentType="oneTimeCode"
          autoComplete="one-time-code" maxLength={7} style={input} />
        <Button primary label={busy ? "Checking…" : "Continue"} disabled={busy} onPress={() => void run(() => verifySecondFactor(code), () => setCode(""))} />
        <T size="cap" tone="text3">{LOST_AUTHENTICATOR}</T>
      </>
    );
  else if (!sent)
    body = (
      <>
        <T size="lg" weight="600" accessibilityRole="header">Sign in</T>
        <T tone="text2">Private dashboard. We&apos;ll email you a one-time code to type here; no password.</T>
        <TextInput accessibilityLabel="E-mail" value={email} onChangeText={setEmail} keyboardType="email-address" autoCapitalize="none"
          autoComplete="email" textContentType="emailAddress" style={input} />
        <Button primary label={busy ? "Sending…" : "Email me a code"} disabled={busy || !email.includes("@")}
          onPress={() => void run(() => sendCode(email), () => setSent(true))} />
        <T size="cap" tone="text3">Got an invite? Register on the web app first; registering in the app comes later.</T>
      </>
    );
  else
    body = (
      <>
        <T size="lg" weight="600" accessibilityRole="header">Enter the code from your email</T>
        <T tone="text2">We sent a sign-in code to {email}. It works once and expires in an hour.</T>
        <TextInput accessibilityLabel="Code from the e-mail" value={code} onChangeText={setCode} keyboardType="number-pad" textContentType="oneTimeCode"
          autoComplete="one-time-code" maxLength={EMAIL_CODE_MAX + 3} style={input} />
        <Button primary label={busy ? "Checking…" : "Sign in"} disabled={busy} onPress={() => void run(() => verifyCode(email, code), () => setCode(""))} />
        <Button label="Use another e-mail" onPress={() => { setSent(false); setCode(""); setErr(null); }} />
      </>
    );
  return (
    <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} style={{ flex: 1, backgroundColor: t.c.bg, justifyContent: "center" }}>
      <View style={{ padding: t.space[6], gap: t.space[3] }}>
        <T size="xl" accessibilityRole="header">{NAME} <T size="cap" tone="amber">PAPER</T></T>
        {body}
        {err && <T accessibilityRole="alert" tone="down">{err}</T>}
      </View>
    </KeyboardAvoidingView>
  );
}
