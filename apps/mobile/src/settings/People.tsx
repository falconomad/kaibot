// Settings: "Invite someone" (the web's components/InviteCard.tsx; the state is lib/useInvites.ts). The link and the code
// are copied, or passed on with the phone's own share sheet.
import * as Clipboard from "expo-clipboard";
import { useState } from "react";
import { Linking, View } from "react-native";
import { INVITE_EMAIL_HELP } from "@kaibot/shared/invites";
import { INVITE_STATUS, INVITE_WORDS, NOT_APPLIED, absoluteLink, mailto, revokeInvite, useInvites } from "@kaibot/shared/useInvites";
import { dateWord } from "@kaibot/shared/fmt";
import { WEB_URL } from "../env";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { FillCard } from "../ui/Card";
import { Field } from "../ui/Field";
import { T } from "../ui/Text";
import { CardHead } from "../ui/Tile";

export function PeopleCard() {
  const t = useTheme(), v = useInvites(), [copied, setCopied] = useState(""), [asking, setAsking] = useState<number | null>(null), [busy, setBusy] = useState(false);
  if (v.list.data === null) return <FillCard tone="blue"><CardHead icon="people">Invite someone</CardHead><T tone="text2">{NOT_APPLIED}</T></FillCard>;
  const link = v.made ? absoluteLink(v.made.link, WEB_URL) : "";
  const copy = async (what: "link" | "code", x: string) => { setCopied(await Clipboard.setStringAsync(x).then((ok) => (ok ? INVITE_WORDS.copied[what] : INVITE_WORDS.noCopy), () => INVITE_WORDS.noCopy)); };
  const white = { backgroundColor: t.c.surface };
  return (
    <FillCard tone="blue" style={{ gap: t.space[3] }}>
      <CardHead icon="people">Invite someone</CardHead>
      <T size="cap" tone="text2">{v.lead}</T>
      <Field label="Their email" value={v.email} onChangeText={v.setEmail} keyboardType="email-address" autoCapitalize="none" autoCorrect={false} autoComplete="off" onSubmitEditing={() => { if (v.email.trim() && v.left !== 0) void v.create(); }} returnKeyType="send" />
      <Button full primary label={v.state === "sending" ? "Creating…" : "Create invite"} busy={v.state === "sending"} disabled={!v.email.trim() || v.left === 0} onPress={() => { setCopied(""); void v.create(); }} />
      {v.state === "error" && <T tone="down" accessibilityRole="alert">{v.err}</T>}
      {v.list.isError && <T tone="down" accessibilityRole="alert">{`Couldn't load your invites: ${(v.list.error as Error).message}`}</T>}
      {v.made && (
        <View accessibilityLiveRegion="polite" style={{ gap: t.space[2] }}>
          <T>{INVITE_WORDS.ready(v.made.reused)}<T weight="600">{v.made.email}</T>{INVITE_WORDS.send}</T>
          <T size="cap" tone="text2">Link</T><T size="sm" selectable>{link}</T>
          <T size="cap" tone="text2">Code</T><T weight="600" selectable style={{ letterSpacing: 1 }}>{v.made.code}</T>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: t.space[2] }}>
            <Button small style={white} label="Copy link" onPress={() => void copy("link", link)} /><Button small style={white} label="Copy code" onPress={() => void copy("code", v.made!.code)} />
            <Button small style={white} label="Share by email" onPress={() => void Linking.openURL(mailto(v.made!, link))} />
          </View>
          {copied ? <T size="sm" tone="text2" accessibilityLiveRegion="polite">{copied}</T> : null}
          <T size="cap" tone="text2">{INVITE_EMAIL_HELP}</T>
        </View>
      )}
      {v.list.data?.invites.map((i) => (
        <View key={i.id} style={{ borderTopWidth: 1, borderTopColor: t.tone("blue").l, paddingTop: t.space[3], gap: t.space[2] }}>
          <View accessible><T size="sm" weight="600">{i.email}</T><T size="sm" tone="text2">{`${INVITE_STATUS[i.status] ?? i.status}${i.status === "open" ? ` · expires ${dateWord(i.expires_at)}` : ""}`}</T></View>
          {i.can_revoke && i.status === "open" && (asking === i.id ? (
            <View style={{ flexDirection: "row", gap: t.space[2] }}>
              <Button small kind="danger" style={white} label={busy ? "Revoking…" : "Yes, revoke"} accessibilityLabel={`Yes, revoke invite for ${i.email}`} busy={busy}
                onPress={() => { setBusy(true); void revokeInvite(i).then((r) => { v.afterRevoke(r.msg, r.ok, i.email); setBusy(false); setAsking(null); }); }} />
              <Button small style={white} label="Keep" disabled={busy} onPress={() => setAsking(null)} />
            </View>
          ) : <Button small style={white} label="Revoke" accessibilityLabel={`Revoke invite for ${i.email}`} onPress={() => setAsking(i.id)} />)}
        </View>))}
      {v.revoked && <T tone={v.revoked.ok ? "text2" : "down"} accessibilityRole={v.revoked.ok ? undefined : "alert"}>{v.revoked.msg}</T>}
    </FillCard>
  );
}
