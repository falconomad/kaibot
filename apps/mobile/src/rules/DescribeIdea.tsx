// "Describe an idea" (the web's DescribeIdea): the owner's words become a draft of the rule card, or one sentence that says why
// not. Nothing is tested here and there is no price, size, stop or exit to set. `ChangeIdea` sends the card and one change.
import { useMutation } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { TextInput, View } from "react-native";
import { NAME } from "@kaibot/shared/brand";
import { CANNOT_SET, DRAFTER_OFF, DRAFT_COSTS, type Draft, type DraftAnswer, IDEA_EXAMPLES, IDEA_MAX, NOT_A_CARD, changeText, draftError, draftFrom, refusalWords } from "@kaibot/shared/ruleDraft";
import type { RuleFields } from "@kaibot/shared/rules";
import { rulesRpc } from "@kaibot/shared/rulesRpc";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { Press } from "../ui/Press";
import { Sheet } from "../ui/Sheet";
import { T } from "../ui/Text";
import { Btn, Actions, Banner, Label, Note, say } from "./parts";
import { useField } from "./Field";

type Answer = DraftAnswer | { kind: "off" };
type Lists = { id: number; name: string }[];
/** What is said back for an answer that is not a draft. */
const answerWords = (a: Answer) => (a.kind === "refused" ? refusalWords(a.text) : a.kind === "invalid" ? NOT_A_CARD : a.kind === "off" ? DRAFTER_OFF : "");
async function askDrafter(text: string, words: string, lists: Lists): Promise<Answer> {
  const raw = await rulesRpc.draftRule(text);
  return raw === null ? { kind: "off" } : draftFrom(raw, words, lists);
}

export function DescribeIdea({ open, onClose, onDraft, lists }: { open: boolean; onClose: () => void; onDraft: (d: Draft) => void; lists: Lists }) {
  const t = useTheme(), field = useField(), [text, setText] = useState("");
  const [turns, setTurns] = useState<{ asked: string; said: string }[]>([]);
  const add = (asked: string, said: string) => { setTurns((x) => [...x, { asked, said }]); say(said); };
  const ask = useMutation({
    mutationFn: (s: string) => askDrafter(s, s, lists),
    onSuccess: (a, s) => { if (a.kind === "draft") { onClose(); onDraft(a.draft); return; } add(s, answerWords(a)); },
    onError: (e, s) => add(s, `Couldn't draft this: ${draftError(e)}. Nothing was saved.`),
  });
  // each opening starts a new conversation; the words typed stay
  const [was, setWas] = useState(open), { reset } = ask;
  if (open !== was) { setWas(open); if (open) setTurns([]); }
  useEffect(() => { if (open) reset(); }, [open, reset]);
  const s = text.trim(), off = ask.data?.kind === "off";
  return (
    <Sheet open={open} onClose={onClose} title="Describe an idea" footer={
      <View style={{ flexDirection: "row", gap: t.space[3] }}>
        <Button label={off ? "Fill in the fields myself" : "Cancel"} onPress={onClose} style={{ flexShrink: 1 }} />
        <Button primary label={ask.isPending ? "Drafting…" : "Draft the rule"} busy={ask.isPending} disabled={!s || off} onPress={() => ask.mutate(s)} style={{ flex: 1 }} />
      </View>}>
      <T>{`Write the idea in a sentence or two, or start from an example. ${NAME} fills in the rule card as a draft for you to check and change.`}</T>
      <Banner tone="warn" style={{ borderRadius: t.radius.input, paddingHorizontal: t.space[3], paddingVertical: t.space[2] }}>{CANNOT_SET}</Banner>
      {turns.length > 0 && (
        <View accessibilityLabel="This conversation" style={{ gap: t.space[3] }}>
          {turns.map((x, i) => (
            <View key={i} style={{ gap: t.space[2] }}>
              <View accessible accessibilityLabel={`You: ${x.asked}`} style={{ alignSelf: "flex-end", maxWidth: "88%", backgroundColor: t.c.surface2, borderRadius: t.radius.input, padding: t.space[3] }}><T size="sm">{x.asked}</T></View>
              <View accessible accessibilityLabel={`${NAME}: ${x.said}`} style={{ alignSelf: "flex-start", maxWidth: "88%", borderWidth: 1, borderColor: t.c.line, borderRadius: t.radius.input, padding: t.space[3] }}><T size="sm">{x.said}</T></View>
            </View>
          ))}
        </View>
      )}
      {!off && (
        <View accessibilityLabel="Examples" style={{ flexDirection: "row", flexWrap: "wrap", gap: t.space[2] }}>
          {IDEA_EXAMPLES.map((e, i) => {
            const h = t.hue(["look", "when", "hold"][i % 3]), on = text === e;
            return <Press key={e} onPress={() => setText(e)} accessibilityState={{ selected: on }} style={{ maxWidth: "100%", minHeight: t.size.tap, justifyContent: "center", paddingHorizontal: t.space[3], paddingVertical: t.space[2], borderRadius: t.radius.input, borderWidth: on ? 2 : 1, borderColor: on ? h.h : h.hl, backgroundColor: h.ht }}><T size="sm" weight="500">{e}</T></Press>;
          })}
        </View>
      )}
      <Label>{turns.length ? "Try again, or say it another way" : "Your idea"}</Label>
      <TextInput {...field} accessibilityLabel={turns.length ? "Try again, or say it another way" : "Your idea"} multiline maxLength={IDEA_MAX} value={text} onChangeText={setText}
        placeholder="e.g. Buy the steadiest risers in the S&P 500, look once a month, and stay out when the market is weak." style={[field.style, { minHeight: 96, textAlignVertical: "top" }]} />
      <Note>{`${text.length} of ${IDEA_MAX}`}</Note>
      <Note>{DRAFT_COSTS}</Note>
    </Sheet>
  );
}

/** After a draft: one line that sends the card as it is, in words, and the owner's change to the same drafter. */
export function ChangeIdea({ fields, lists, onDraft, before }: { fields: RuleFields; lists: Lists; onDraft: (d: Draft) => void; before: string }) {
  const field = useField(), [text, setText] = useState(""), [said, setSaid] = useState<string | null>(null);
  const tell = (w: string) => { setSaid(w); say(w); };
  const ask = useMutation({
    mutationFn: (s: string) => askDrafter(changeText(fields, s), `${before} · then: ${s}`, lists),
    onSuccess: (a) => { if (a.kind === "draft") { onDraft(a.draft); setText(""); tell("Changed. Check the fields marked suggested."); return; } tell(answerWords(a)); },
    onError: (e) => tell(`Couldn't change it: ${draftError(e)}. Nothing was changed.`),
  });
  const s = text.trim(), send = () => { if (s && !ask.isPending) ask.mutate(s); };
  return (
    <View style={{ gap: 8 }}>
      <Actions>
        <TextInput {...field} accessibilityLabel="Change something in this draft" value={text} maxLength={160} autoComplete="off" returnKeyType="send" onSubmitEditing={send} onChangeText={(v) => { setText(v); setSaid(null); }}
          placeholder="Change something… e.g. make it monthly" style={[field.style, { flexGrow: 1, flexBasis: 200 }]} />
        <Btn label={ask.isPending ? "Asking…" : "Ask"} disabled={!s || ask.isPending} onPress={send} />
      </Actions>
      {said && <Note>{said}</Note>}
    </View>
  );
}
