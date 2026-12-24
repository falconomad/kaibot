// Settings: "Invite someone" (the web's components/InviteCard.tsx; the state is lib/useInvites.ts). The link and the code
// are copied; the form is in a sheet, or passed on with the phone's own share sheet.
import * as Clipboard from "expo-clipboard";
import { useState } from "react";
import { Linking, View } from "react-native";
import { STATE_MARK } from "@kaibot/shared/cardicons";
import { couldNot } from "@kaibot/shared/errorwords";
import { INVITE_EMAIL_HELP } from "@kaibot/shared/invites";
import { INVITE_STATUS, INVITE_WORDS, NOT_APPLIED, absoluteLink, mailto, revokeInvite, useInvites } from "@kaibot/shared/useInvites";
import { dateWord } from "@kaibot/shared/fmt";
import { WEB_URL } from "../env";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { useHold } from "../ui/InOrder";
import { ListCard, ListRow } from "../ui/Cards";
import { Field } from "../ui/Field";
import { Press } from "../ui/Press";
import { Sheet } from "../ui/Sheet";
import { T } from "../ui/Text";

const NO_MAIL = "This phone has no mail app to open. Copy the link and send it another way.";
export function PeopleCard() {
  const t = useTheme(), v = useInvites(), [copied, setCopied] = useState(""), [asking, setAsking] = useState<number | null>(null), [busy, setBusy] = useState(false), [open, setOpen] = useState(false), off = v.list.data === null;
  useHold(v.list.isLoading);
  const link = v.made ? absoluteLink(v.made.link, WEB_URL) : "";
  const copy = async (what: "link" | "code", x: string) => { setCopied(await Clipboard.setStringAsync(x).then((ok) => (ok ? INVITE_WORDS.copied[what] : INVITE_WORDS.noCopy), () => INVITE_WORDS.noCopy)); };
  return (
    <>
      <ListCard label="People">
        <ListRow icon="people" tone="blue" title="Invite someone" onPress={off ? undefined : () => setOpen(true)} sub={off ? NOT_APPLIED : `They get a link and a code from you.${v.left !== null ? ` ${v.left} of ${v.list.data?.cap} places left.` : ""}`} />
        {v.list.data?.invites.map((i) => {
          const can = i.can_revoke && i.status === "open";
          return (
            <View key={i.id}>
              <ListRow icon={i.status === "used" ? STATE_MARK.green : "user"} tone={i.status === "used" ? "green" : "grey"} title={i.email} sub={`${INVITE_STATUS[i.status] ?? i.status}${i.status === "open" ? ` · expires ${dateWord(i.expires_at)}` : ""}`}
                end={can && asking !== i.id ? <Press onPress={() => setAsking(i.id)} accessibilityLabel={`Revoke invite for ${i.email}`} style={{ minHeight: t.size.tap, paddingHorizontal: t.space[2], justifyContent: "center" }}><T size="cap" weight="600" tone="down">Revoke</T></Press> : undefined} />
              {can && asking === i.id && (
                <View style={{ flexDirection: "row", justifyContent: "flex-end", gap: t.space[2], paddingHorizontal: 14, paddingBottom: 11 }}>
                  <Button small kind="danger" label={busy ? "Revoking…" : "Yes, revoke"} accessibilityLabel={`Yes, revoke invite for ${i.email}`} busy={busy}
                    onPress={() => { setBusy(true); void revokeInvite(i).then((r) => { v.afterRevoke(r.msg, r.ok, i.email); setBusy(false); setAsking(null); }); }} />
                  <Button small label="Keep" disabled={busy} onPress={() => setAsking(null)} />
                </View>)}
            </View>); })}
      </ListCard>
      {v.list.isError && <T tone="down" accessibilityRole="alert">{couldNot("Couldn't load your invites", v.list.error, "phone")}</T>}
      {v.revoked && <T size="sm" tone={v.revoked.ok ? "text2" : "down"} accessibilityRole={v.revoked.ok ? undefined : "alert"} accessibilityLiveRegion="polite">{v.revoked.msg}</T>}
      <Sheet open={open} onClose={() => setOpen(false)} title="Invite someone">
      <T size="cap" tone="text2">{v.lead}</T>
      <Field label="Their email" value={v.email} onChangeText={v.setEmail} keyboardType="email-address" autoCapitalize="none" autoCorrect={false} autoComplete="off" onSubmitEditing={() => { if (v.email.trim() && v.left !== 0) void v.create(); }} returnKeyType="send" />
      <Button full primary label={v.state === "sending" ? "Creating…" : "Create invite"} busy={v.state === "sending"} disabled={!v.email.trim() || v.left === 0} onPress={() => { setCopied(""); void v.create(); }} />
      {v.state === "error" && <T tone="down" accessibilityRole="alert">{v.err}</T>}
      {v.made && (
        <View accessibilityLiveRegion="polite" style={{ gap: t.space[2] }}>
          <T>{INVITE_WORDS.ready(v.made.reused)}<T weight="600">{v.made.email}</T>{INVITE_WORDS.send}</T>
          <T size="cap" tone="text2">Link</T><T size="sm" selectable>{link}</T>
          <T size="cap" tone="text2">Code</T><T weight="600" selectable style={{ letterSpacing: 1 }}>{v.made.code}</T>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: t.space[2] }}>
            <Button small label="Copy link" onPress={() => void copy("link", link)} /><Button small label="Copy code" onPress={() => void copy("code", v.made!.code)} />
            <Button small label="Share by email" onPress={() => { Linking.openURL(mailto(v.made!, link)).catch(() => setCopied(NO_MAIL)); }} />
          </View>
          {copied ? <T size="sm" tone="text2" accessibilityLiveRegion="polite">{copied}</T> : null}
          <T size="cap" tone="text2">{INVITE_EMAIL_HELP}</T>
        </View>
      )}
      </Sheet>
    </>
  );
}
