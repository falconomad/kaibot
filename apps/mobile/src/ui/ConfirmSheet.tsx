import { type ReactNode, useState } from "react";
import { View } from "react-native";
import { useTheme } from "../theme";
import { Button, type ButtonKind } from "./Button";
import { Field } from "./Field";
import { Icon } from "./Icon";
import { Sheet } from "./Sheet";
import { T } from "./Text";
import { buzz } from "./platform";

/** The last step before something is sent: what happens, then the one button that does it and the one that does not.
 *  While it is being sent nothing closes the sheet and neither button works twice. */
export function ConfirmSheet({ open, onClose, title, children, confirm, busyLabel = "Sending…", cancel = "Cancel", kind = "destructive", busy = false, disabled = false, error, onConfirm, onCancel }: { open: boolean; onClose: () => void; title: string; children: ReactNode;
  confirm: string; busyLabel?: string; cancel?: string; kind?: ButtonKind; busy?: boolean; disabled?: boolean; error?: ReactNode; onConfirm: () => void; /** the other button's own act; default: close */ onCancel?: () => void }) {
  return (
    <Sheet open={open} onClose={onClose} title={title} busy={busy} footer={<>
      {typeof error === "string" ? <T size="sm" tone="fail" accessibilityRole="alert">{error}</T> : error}
      <Button full kind={kind} label={busy ? busyLabel : confirm} busy={busy} disabled={disabled} onPress={onConfirm} />
      <Button full label={cancel} disabled={busy} onPress={onCancel ?? onClose} />
    </>}>{children}</Sheet>
  );
}

/** How many letters of `words` are typed so far, from the start (leading spaces ignored, any case): the web's `matched`. */
export function typedSoFar(typed: string, words: string): number {
  const x = typed.toLowerCase().replace(/^\s+/, "");
  let m = 0;
  while (m < x.length && m < words.length && x[m] === words[m]) m++;
  return m;
}
/** A confirmation that asks for its words ("turn off", "replace main run"): letter boxes fill as they are typed and the
 *  button works only when they are all there (any case, spaces around ignored: the server checks the same). */
export function TypedConfirm({ open, onClose, title, children, words, confirm, busyLabel = "Saving…", keep, onKeep, busy = false, error, onConfirm }: { open: boolean; onClose: () => void; title: string; children: ReactNode; words: string; confirm: string; busyLabel?: string;
  /** the safe way out, in blue ("Keep the nets on") */ keep: string; onKeep?: () => void; busy?: boolean; error?: ReactNode; onConfirm: (typed: string) => void }) {
  const t = useTheme(), [typed, setTyped] = useState("");
  const m = typedSoFar(typed, words), ok = typed.trim().toLowerCase() === words, wrong = typed.trim().length > 0 && !ok && typed.toLowerCase().replace(/^\s+/, "").length > m;
  if (!open && typed) setTyped(""); // saved or closed: the next question asks for its words again
  const leave = (f: () => void) => () => { setTyped(""); f(); };
  const count = words.split(" ").length, say = ["", "one word", "two words", "three words"][count] ?? "words";
  const left = ok ? "Unlocked. You can save." : wrong ? `Type the ${say} ${words}` : m ? `${words.length - m} to go` : "The lock opens letter by letter.";
  return (
    <Sheet open={open} onClose={leave(onClose)} title={title} busy={busy} footer={<>
      {typeof error === "string" ? <T size="sm" tone="fail" accessibilityRole="alert">{error}</T> : error}
      <Button full kind="destructive" label={busy ? busyLabel : confirm} busy={busy} disabled={!ok} onPress={() => onConfirm(typed)} />
      <Button full kind="primary" label={keep} disabled={busy} onPress={leave(onKeep ?? onClose)} />
    </>}>
      <View style={{ alignSelf: "center", width: 56, height: 56, borderRadius: 28, alignItems: "center", justifyContent: "center", backgroundColor: ok ? t.c.lossTint : t.c.surface2 }}><Icon d="lock" size={28} color={ok ? t.c.loss : t.c.text2} /></View>
      {children}
      <View accessibilityElementsHidden importantForAccessibility="no-hide-descendants" style={{ flexDirection: "row", flexWrap: "wrap", justifyContent: "center", gap: t.space[1] }}>
        {[...words].map((c, i) => c === " " ? <View key={i} style={{ width: t.space[3] }} />
          : <View key={i} style={{ width: 28, height: 34, borderRadius: t.radius.tag, borderWidth: 1, borderColor: i < m ? t.c.loss : t.c.line, backgroundColor: i < m ? t.c.lossTint : t.c.surface2, alignItems: "center", justifyContent: "center" }}><T weight="600" maxFontSizeMultiplier={1.1} tone={i < m ? "text" : "text3"}>{c}</T></View>)}
      </View>
      <Field label={`Type ${words} to confirm`} value={typed} placeholder={words} autoCapitalize="none" autoCorrect={false} autoComplete="off" spellCheck={false} editable={!busy}
        onChangeText={(x) => { if (x.trim().toLowerCase() === words && !ok) buzz("lock"); setTyped(x); }} />
      <T size="sm" tone={wrong ? "fail" : "text2"} accessibilityLiveRegion="polite">{left}</T>
    </Sheet>
  );
}
