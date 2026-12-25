// The sign-up once terms are published, as the web's pages/SignUp.tsx (owner approved the screens, 23 Dec 2026;
// docs/legal/README.md): what kaibo is, the statements one by one, the details, the agreement in full, then the code of the
// e-mail. Nothing is sent before "Agree and create account". The fingerprints of the texts on screen go with the sign-up,
// and the database refuses the account if one of them is no longer the current text; the new text is then shown, with
// empty boxes. Android's back button goes one step back; an iPhone's swipe leaves only from the first screen.
import { Stack } from "expo-router";
import { type ReactNode, useState } from "react";
import { KeyboardAvoidingView, ScrollView, View, useWindowDimensions } from "react-native";
import Animated, { FadeInDown } from "react-native-reanimated";
import { AGREE_WORDS as W, type AgreementDocs, agreementForInvite, agreementMeta, sameTexts, sections } from "@kaibot/shared/agreement";
import { EMAIL_NEEDED, NOT_USABLE, REFUSED, looksLikeEmail } from "@kaibot/shared/signinwords";
import { useAuth } from "../auth";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { TickLine } from "../ui/Picked";
import { MAX_SCALE, T } from "../ui/Text";
import { useStill } from "../ui/motion";
import { app, keyboardBehavior, useBackCloses, useEdges } from "../ui/platform";
import { AgreementText, LegalLinks, PrivacySheet, Version } from "./Agreement";
import { Brand, Field, Head, LineLink, Problem } from "./Card";
import { CodeEntry } from "./CodeEntry";
import { StatementArt } from "./StatementArt";

type Step = "invite" | number | "details" | "agree" | "sent";

export function SignUp({ code: first, docs: given, typed, onSignIn }: { code: string; docs: AgreementDocs | null; typed: { name: string; email: string }; onSignIn: () => void }) {
  const { register } = useAuth(), t = useTheme();
  const [code, setCode] = useState(first), [docs, setDocs] = useState(given), [step, setStep] = useState<Step>("invite");
  const [name, setName] = useState(typed.name), [email, setEmail] = useState(typed.email);
  const [agree, setAgree] = useState(false), [adult, setAdult] = useState(false), [notice, setNotice] = useState(false);
  const [busy, setBusy] = useState(false), [err, setErr] = useState(first && !given ? NOT_USABLE : "");
  const go = (s: Step) => { setErr(""); setStep(s); };
  const said = docs ? sections(docs.statements.body) : [], last: Step = said.length ? said.length - 1 : "invite";
  const before: Step | null = step === "details" ? last : step === "agree" ? "details" : typeof step === "number" ? (step ? step - 1 : "invite") : null;
  useBackCloses(before !== null, () => { if (before !== null) go(before); }, busy);

  const start = async () => {
    if (busy || !code.trim()) return;
    if (docs) return go(said.length ? 0 : "details");
    setBusy(true); setErr("");
    try {
      const a = await agreementForInvite(code);
      if (!a?.ok || !a.docs) setErr(NOT_USABLE);
      else { setDocs(a.docs); go(sections(a.docs.statements.body).length ? 0 : "details"); }
    } catch { setErr(W.notNow); }
    setBusy(false);
  };
  /** The texts as they are now. True when they are still the ones on screen; otherwise the page says what happened. */
  const stillCurrent = async (was: AgreementDocs): Promise<boolean> => {
    const now = await agreementForInvite(code);
    if (!now?.ok || !now.docs) { setDocs(null); setStep("invite"); setErr(NOT_USABLE); return false; } // the first page asks for another code
    if (sameTexts(was, now.docs)) return true;
    setDocs(now.docs); setAgree(false); setAdult(false); setErr(W.updated);
    // the record says which statements were shown: new ones are shown first, from the start
    if (was.statements.sha256 !== now.docs.statements.sha256 && sections(now.docs.statements.body).length) setStep(0);
    return false;
  };
  const sign = async () => {
    if (!docs || busy) return;
    if (!agree || !adult) { setErr(W.both); return; }
    setBusy(true); setErr("");
    try {
      if (await stillCurrent(docs)) {
        const problem = await register(code, name, email, agreementMeta(docs, app));
        if (!problem) go("sent");
        // a text published between the check and the sign-up is refused too: show it instead of blaming the e-mail
        else if (problem !== REFUSED || await stillCurrent(docs)) setErr(problem);
      }
    } catch { setErr(W.notNow); }
    setBusy(false);
  };

  const alert = !!err && <Problem>{err}</Problem>;
  const two = (back: Step, next: ReactNode) => <View style={{ flexDirection: "row", gap: t.space[3] }}><Button label="Back" disabled={busy} onPress={() => go(back)} /><View style={{ flex: 1 }}>{next}</View></View>;

  // a swipe would leave the whole sign-up, what was typed and even one that is being sent
  const stay = before !== null || busy;

  if (step === "invite") return (
    <Page key="invite" stay={stay} top={<Brand />} foot={<><T size="sm" tone="text3">{W.soon}</T>
      <Button primary full label={busy ? "Checking…" : "Tell me"} busy={busy} disabled={!code.trim()} onPress={() => void start()} />
      <LineLink before="Have an account?" link="Sign in" onPress={onSignIn} /><LegalLinks docs={docs} /></>}>
      <View style={{ flex: 1, justifyContent: "center", gap: t.space[5] }}><Head size="hero">{W.invited}</Head><T tone="text2">{W.what}</T>
        {!docs && <><Field label="Invite code" value={code} onChangeText={setCode} onSubmitEditing={() => void start()} placeholder="XXXX-XXXX-XXXX-XXXX" autoCapitalize="characters" autoComplete="off" textContentType="none" />{alert}</>}
      </View>
    </Page>
  );
  if (!docs) return null;
  if (typeof step === "number") {
    const s = said[step], more = step + 1 < said.length;
    return (
      <Page key={step} stay={stay} top={<View accessible accessibilityRole="image" accessibilityLabel={`Statement ${step + 1} of ${said.length}`} style={{ flexDirection: "row", gap: t.space[2] }}>
        {said.map((_, i) => <View key={i} style={{ flex: 1, height: 5, borderRadius: t.radius.pill, backgroundColor: i <= step ? t.c.sea : t.c.lineStrong }} />)}</View>}
        foot={two(before!, <Button primary full label={more ? "Next" : "Set up my account"} onPress={() => go(more ? step + 1 : "details")} />)}>
        {alert}
        <View style={{ flex: 1, justifyContent: "center", gap: t.space[8] }}><StatementArt index={step} />
          <Words><Head>{s.title}</Head>{s.blocks.map((b, i) => <T key={i} tone="text2">{b.kind === "p" ? b.text : b.items.join(" ")}</T>)}</Words></View>
      </Page>
    );
  }
  if (step === "details") return (
    <Page key="details" stay={stay} top={<Brand />} foot={two(last, <Button primary full label="Read the agreement" disabled={!name.trim() || !email.trim()} onPress={() => { if (looksLikeEmail(email)) go("agree"); else setErr(EMAIL_NEEDED); }} />)}>
      <View style={{ gap: t.space[6] }}><View style={{ gap: t.space[2] }}><Head>Your details</Head><T tone="text2">Use the email your invite was sent to. There is no password.</T></View>
        <Field label="Your name" value={name} onChangeText={setName} maxLength={60} autoComplete="name" textContentType="name" autoCapitalize="words" />
        <Field label="Email" value={email} onChangeText={setEmail} keyboardType="email-address" autoCapitalize="none" autoComplete="email" textContentType="emailAddress" />
        {alert}
        <T size="sm" tone="text3">{`Invite code ${code}`}</T></View>
    </Page>
  );
  if (step === "agree") return (
    <Page key={`agree ${docs.terms.sha256} ${docs.privacy.sha256}`} stay={stay} sign={<>
      <View><TickLine on={agree} onChange={setAgree}>{W.terms}</TickLine><TickLine on={adult} onChange={setAdult}>{W.adult}</TickLine></View>
      {alert}
      {two("details", <Button primary full label={busy ? "Checking…" : "Agree and create account"} busy={busy} onPress={() => void sign()} />)}
      <LineLink before="What we keep about you is in the" link="privacy notice" onPress={() => setNotice(true)} />
      <PrivacySheet doc={docs.privacy} open={notice} onClose={() => setNotice(false)} /></>}>
      <View style={{ gap: t.space[2] }}><Head>The agreement</Head><T tone="text2">{W.binding}</T><Version doc={docs.terms} /></View>
      <AgreementText doc={docs.terms} />
    </Page>
  );
  return (
    <Page key="sent" stay={stay} top={<Brand />}>
      <Head>Check your email</Head>
      <T tone="text2">{`We sent a code to ${email.trim()}. Your account starts when you type it here. After that, sign in any time with your email.`}</T>
      <CodeEntry email={email} action="Finish registering" />
      <Button kind="link" label="Go to sign-in" onPress={onSignIn} />
    </Page>
  );
}

function Words({ children }: { children: ReactNode }) {
  const t = useTheme(), still = useStill();
  return <Animated.View entering={still ? undefined : FadeInDown.duration(t.duration.base)} style={{ gap: t.space[3], minHeight: 200 }}>{children}</Animated.View>;
}
/** One full screen on sign-in's glow. `foot` ends the page; `sign` stays in reach under the scrolling text, unless the
 *  screen is so short, or its words so large, that the text needs the room more. */
function Page({ stay, top, foot, sign, children }: { stay: boolean; top?: ReactNode; foot?: ReactNode; sign?: ReactNode; children: ReactNode }) {
  const t = useTheme(), edge = useEdges(), { height, fontScale } = useWindowDimensions(), fixed = height / Math.min(fontScale, MAX_SCALE) >= 520;
  const width = { width: "100%", maxWidth: 480, alignSelf: "center" } as const;
  const bar = sign && <View style={{ backgroundColor: t.c.surface, borderTopWidth: 1, borderTopColor: t.c.line, paddingBottom: edge.bottom + t.space[2] }}>
    <View style={{ ...width, gap: t.space[2], paddingHorizontal: t.space[6], paddingTop: t.space[3] }}>{sign}</View></View>;
  return (
    <KeyboardAvoidingView behavior={keyboardBehavior} style={{ flex: 1 }}>
      <Stack.Screen options={{ gestureEnabled: !stay }} />
      <ScrollView keyboardShouldPersistTaps="handled" keyboardDismissMode="on-drag" showsVerticalScrollIndicator={!!sign} contentContainerStyle={{ flexGrow: 1 }}>
        <View style={{ ...width, flexGrow: 1, gap: t.space[6], paddingHorizontal: t.space[6], paddingTop: edge.top + t.space[6], paddingBottom: sign ? t.space[6] : edge.bottom + t.space[4] }}>
          {top}{children}{foot && <View style={{ gap: t.space[3], marginTop: "auto" }}>{foot}</View>}
        </View>
        {!fixed && bar}
      </ScrollView>
      {fixed && bar}
    </KeyboardAvoidingView>
  );
}
