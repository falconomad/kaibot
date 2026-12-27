// Settings: "Two-factor sign-in" (the web's components/MfaCard.tsx; the state is lib/useMfa.ts on this app's own client).
// On the phone itself the key opens the authenticator app directly; the QR code is for another device's camera.
import * as Clipboard from "expo-clipboard";
import { useState } from "react";
import { Linking, View } from "react-native";
import { SvgXml } from "react-native-svg";
import { NAME } from "@kaibot/shared/brand";
import { couldNot } from "@kaibot/shared/errorwords";
import { LOST_AUTHENTICATOR, isCode } from "@kaibot/shared/mfa";
import { type Factor, MFA_WORDS, type MfaAuth, added, factorName, removeFactor, useMfa } from "@kaibot/shared/useMfa";
import { useAuth } from "../auth";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { ListRow } from "../ui/Cards";
import { Field } from "../ui/Field";
import { Sheet } from "../ui/Sheet";
import { T } from "../ui/Text";

/** Supabase sends the code as an SVG data address; null when it is something else. */
export const qrSvg = (uri: string) => { const m = /^data:image\/svg\+xml[^,]*,([\s\S]*)$/.exec(uri); if (!m) return null; try { const x = decodeURIComponent(m[1]); return x.includes("<svg") ? x : null; } catch { return m[1].includes("<svg") ? m[1] : null; } };

export function TwoFactorCard() {
  const { client } = useAuth();
  return client ? <TwoFactor auth={client.auth as unknown as MfaAuth} /> : null;
}
function TwoFactor({ auth }: { auth: MfaAuth }) {
  const t = useTheme(), m = useMfa(auth), [copied, setCopied] = useState(""), [open, setOpen] = useState(false), on = m.verified.length > 0, qr = m.enrolling ? qrSvg(m.enrolling.qr) : null;
  return (
    <View>
    <ListRow icon="key" tone="amber" title="Two-factor sign-in" onPress={() => setOpen(true)} state={on ? { tone: "green", word: "On" } : undefined} sub={m.list.isPending ? MFA_WORDS.wait : m.list.isError ? "Couldn't load your authenticator apps" : on ? MFA_WORDS.rowOn : MFA_WORDS.rowOff} />
    <Sheet open={open} onClose={() => setOpen(false)} title="Two-factor sign-in">
      <T size="sm" tone="text2">{m.lead}</T>
      {m.verified.length > 0 && <T size="cap" tone="text2">{LOST_AUTHENTICATOR}</T>}
      {m.list.isError && <><T tone="down" accessibilityRole="alert">{couldNot("Couldn't load your authenticator apps", m.list.error, "phone")}</T><Button small label="Try again" onPress={() => void m.list.refetch()} /></>}
      {m.factors.map((f) => <One key={f.id} f={f} auth={auth} last={m.verified.length === 1} onDone={m.afterRemove} />)}
      {m.note && <T tone={m.note.ok ? "up" : "down"} accessibilityRole={m.note.ok ? undefined : "alert"} accessibilityLiveRegion="polite">{m.note.msg}</T>}
      {m.enrolling ? (
        <View style={{ gap: t.space[3] }}>
          <T>{MFA_WORDS.scan}</T>
          {qr && <View accessible accessibilityRole="image" accessibilityLabel={`QR code to add ${NAME} to your authenticator app`} style={{ alignSelf: "flex-start", backgroundColor: "#FFFFFF", padding: t.space[2], borderRadius: t.radius.tag }}><SvgXml xml={qr} width={180} height={180} /></View>}
          <T>{MFA_WORDS.type}</T>
          <T weight="600" selectable accessibilityLabel={`Secret key: ${m.enrolling.secret}`}>{m.enrolling.secret}</T>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: t.space[2] }}>
            {m.enrolling.uri?.startsWith("otpauth://") && <Button small label={MFA_WORDS.open} onPress={() => void Linking.openURL(m.enrolling!.uri!).catch(() => setCopied(MFA_WORDS.noCopy))} />}
            <Button small label={MFA_WORDS.copy} onPress={() => void Clipboard.setStringAsync(m.enrolling!.secret).then((ok) => setCopied(ok ? MFA_WORDS.copied : MFA_WORDS.noCopy), () => setCopied(MFA_WORDS.noCopy))} />
          </View>
          {copied ? <T size="sm" tone="text2" accessibilityLiveRegion="polite">{copied}</T> : null}
          <Field label={MFA_WORDS.code} value={m.code} onChangeText={m.setCode} keyboardType="number-pad" autoComplete="one-time-code" textContentType="oneTimeCode" maxLength={7} error={m.state === "error" ? m.err : null} />
          <Button full primary label={m.state === "busy" ? MFA_WORDS.checking : MFA_WORDS.on} busy={m.state === "busy"} disabled={!isCode(m.code)} onPress={() => void m.confirm()} />
          <Button full label="Cancel" disabled={m.state === "busy"} onPress={() => { setCopied(""); void m.cancel(); }} />
        </View>
      ) : (
        <>
          {m.state === "error" && <T tone="down" accessibilityRole="alert">{m.err}</T>}
          <Button full kind={m.verified.length ? "plain" : "primary"} label={m.state === "busy" ? MFA_WORDS.starting : m.verified.length ? MFA_WORDS.another : MFA_WORDS.add} busy={m.state === "busy"} disabled={m.list.isPending} onPress={() => { setCopied(""); void m.start(); }} />
        </>
      )}
    </Sheet>
    </View>
  );
}
function One({ f, auth, last, onDone }: { f: Factor; auth: MfaAuth; last: boolean; onDone: (msg: string, ok: boolean) => void }) {
  const t = useTheme(), [asking, setAsking] = useState(false), [busy, setBusy] = useState(false), name = factorName(f);
  return (
    <View style={{ gap: t.space[2] }}>
      <T><T weight="600">{name}</T><T tone="text2">{`${f.status === "verified" ? "" : " · not confirmed"}${added(f.created_at)}`}</T></T>
      {asking ? (
        <View style={{ flexDirection: "row", gap: t.space[2] }}>
          <Button small kind="danger" label={busy ? "Removing…" : "Yes, remove"} accessibilityLabel={`Yes, remove ${name}`} busy={busy} onPress={() => { setBusy(true); void removeFactor(auth, f, last).then((r) => { setBusy(false); setAsking(false); onDone(r.msg, r.ok); }); }} />
          <Button small label="Keep" disabled={busy} onPress={() => setAsking(false)} />
        </View>
      ) : <Button small label="Remove" accessibilityLabel={`Remove ${name}`} onPress={() => setAsking(true)} />}
    </View>
  );
}
