// The published texts on the phone (the web's components/AgreementText.tsx and LegalLinks.tsx; docs/legal/, migration
// 0122): the words come from the database, letter for letter, and are drawn as plain text.
import { useEffect, useState } from "react";
import { View } from "react-native";
import { type AgreementDoc, type AgreementDocs, legalTexts, longDay, sections } from "@kaibot/shared/agreement";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { Sheet } from "../ui/Sheet";
import { T } from "../ui/Text";

export const Version = ({ doc }: { doc: AgreementDoc }) => <T size="sm" tone="text3">{`Version ${doc.version}, ${longDay(doc.published_at)}`}</T>;

/** A published text in its sections. */
export function AgreementText({ doc }: { doc: AgreementDoc }) {
  const t = useTheme();
  return (
    <View>
      {sections(doc.body).map((s, i) => (
        <View key={i} style={{ gap: t.space[2], paddingVertical: t.space[5], borderTopWidth: 1, borderTopColor: t.c.line }}>
          {!!s.title && <T weight="600" accessibilityRole="header">{s.title}</T>}
          {s.blocks.map((b, k) => (b.kind === "p" ? <T key={k} tone="text2" selectable>{b.text}</T>
            : b.items.map((x, n) => <View key={`${k}-${n}`} style={{ flexDirection: "row", gap: t.space[2] }}><T tone="text2" accessible={false} importantForAccessibility="no">{"\u2022"}</T><T tone="text2" selectable style={{ flex: 1 }}>{x}</T></View>)))}
        </View>
      ))}
    </View>
  );
}
export function PrivacySheet({ doc, open, onClose }: { doc: AgreementDoc; open: boolean; onClose: () => void }) {
  return <Sheet open={open} onClose={onClose} title="Privacy notice"><Version doc={doc} /><AgreementText doc={doc} /></Sheet>;
}

type Texts = Pick<AgreementDocs, "terms" | "privacy">;
/** Who runs kaibo, and the privacy notice, for anyone who opens the app (owner, 23 Dec 2026: "Everyone, on the sign-in
 *  page"). Before terms are published, or with no answer, there is nothing to show. `docs`: the page has the texts already. */
export function LegalLinks({ docs }: { docs?: Texts | null }) {
  const t = useTheme(), [got, setGot] = useState<Texts | null>(null), [open, setOpen] = useState<"who" | "privacy" | null>(null);
  useEffect(() => {
    if (docs) return;
    let on = true;
    legalTexts().then((d) => { if (on) setGot(d); }, () => {});
    return () => { on = false; };
  }, [docs]);
  const texts = docs ?? got, who = texts?.terms && texts.privacy && sections(texts.terms.body)[0]; // "Who we are": docs/legal/README.md keeps it first
  if (!texts || !who) return null;
  const close = () => setOpen(null);
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", columnGap: t.space[5] }}>
      <Button kind="link" label="Legal notice" onPress={() => setOpen("who")} />
      <Button kind="link" label="Privacy notice" onPress={() => setOpen("privacy")} />
      <Sheet open={open === "who"} onClose={close} title="Legal notice">{who.blocks.map((b, i) => <T key={i} selectable>{b.kind === "p" ? b.text : b.items.join(" ")}</T>)}</Sheet>
      <PrivacySheet doc={texts.privacy} open={open === "privacy"} onClose={close} />
    </View>
  );
}
