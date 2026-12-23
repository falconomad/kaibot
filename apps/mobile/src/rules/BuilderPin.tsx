// What stays in view while a rule is built (the web's BuilderPin): the rule as one sentence, each phrase opening its step, a
// bar per field, and the path of six steps. A phrase that changed lights up once; the change is also said.
import { useEffect, useRef, useState } from "react";
import { View } from "react-native";
import { STEP_LOOK } from "@kaibot/shared/builderPics";
import { HUE_ICONS } from "@kaibot/shared/hueIcons";
import { type RuleFields, sentenceParts } from "@kaibot/shared/rules";
import { STEPS } from "@kaibot/shared/ruleWords";
import { useTheme } from "../theme";
import { StepPath } from "../ui/StepPath";
import { T } from "../ui/Text";
import { say } from "./parts";

export function BuilderPin({ fields, step, done, go }: { fields: RuleFields; step: number; done: boolean[]; go: (i: number) => void }) {
  const t = useTheme(), parts = sentenceParts(fields), now = parts.map((p) => p.text).join("|");
  const was = useRef(now.split("|")), [fresh, setFresh] = useState<string[]>([]);
  useEffect(() => {
    const before = was.current, texts = now.split("|");
    was.current = texts;
    const changed = texts.filter((x) => !before.includes(x));
    if (!changed.length) return;
    setFresh(changed);
    // the numbers of "Holds" are said by their own controls
    say(parts.filter((p) => p.step !== null && p.step !== 2 && changed.includes(p.text)).map((p) => p.text).join(", "));
    const id = setTimeout(() => setFresh([]), t.duration.base * 2);
    return () => clearTimeout(id);
  }, [now]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <View style={{ gap: t.space[1] }}>
      <View style={{ borderWidth: 1, borderColor: t.c.lineStrong, borderRadius: t.radius.row, backgroundColor: t.c.surface, padding: t.space[3] }}>
        <View style={{ position: "absolute", left: t.space[3], right: t.space[3], top: 0, flexDirection: "row", gap: t.space[1] }}>
          {STEP_LOOK.slice(0, 5).map((l, i) => <View key={l.hue} style={{ flex: 1, height: 3, borderRadius: 2, backgroundColor: done[i] ? t.hue(l.hue).h : "transparent" }} />)}
        </View>
        <T size="sm" tone="text2" accessibilityLabel={`Your rule so far: ${parts.map((p) => p.text).join("")}`} style={{ lineHeight: 24 }}>
          {parts.map((p, i) => {
            if (p.step === null) return p.text;
            const h = t.hue(STEP_LOOK[p.step].hue), lit = fresh.includes(p.text);
            return <T key={i} size="sm" weight="600" suppressHighlighting accessibilityRole="link" onPress={() => go(p.step!)} style={{ color: lit ? t.c.text : h.h, backgroundColor: lit ? h.hl : h.ht, textDecorationLine: p.step === step ? "underline" : "none" }}>{p.text}</T>;
          })}
        </T>
      </View>
      <StepPath at={step} go={go} steps={STEPS.map((label, i) => ({ label, icon: HUE_ICONS[i === 5 ? "lock" : STEP_LOOK[i].icon], hue: t.hue(STEP_LOOK[i].hue), done: done[i] }))} />
    </View>
  );
}
