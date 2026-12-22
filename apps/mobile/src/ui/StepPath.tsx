import { View } from "react-native";
import { type HueColours, useTheme } from "../theme";
import { Icon } from "./Icon";
import { Press } from "./Press";
import { buzz } from "./platform";

export interface PathStep { label: string; icon: string; hue: HueColours; done: boolean }
/** The path of a form's steps on one line: a done step in its hue, the open one filled. Every step can be tapped. */
export function StepPath({ steps, at, go, line }: { steps: PathStep[]; at: number; go: (i: number) => void; /** colours the part already walked */ line?: string }) {
  const t = useTheme();
  return (
    <View accessibilityRole="tablist" accessibilityLabel="Steps" style={{ flexDirection: "row" }}>
      <View style={{ position: "absolute", left: `${50 / steps.length}%`, right: `${50 / steps.length}%`, top: t.size.tabItem / 2 - 1, height: 2, backgroundColor: t.c.lineStrong }} />
      {line && <View style={{ position: "absolute", left: `${50 / steps.length}%`, width: `${(100 / steps.length) * at}%`, top: t.size.tabItem / 2 - 1, height: 2, backgroundColor: line }} />}
      {steps.map((s, i) => {
        const on = i === at;
        return (
          <Press key={s.label} accessibilityRole="tab" accessibilityState={{ selected: on }} accessibilityLabel={`Step ${i + 1} of ${steps.length}: ${s.label}`} onPress={() => { if (!on) buzz("tick"); go(i); }}
            style={{ flex: 1, minHeight: t.size.tabItem, alignItems: "center", justifyContent: "center" }}>
            <View style={{ width: 32, height: 32, borderRadius: 16, borderWidth: 2, alignItems: "center", justifyContent: "center", borderColor: on || s.done ? s.hue.h : t.c.control, backgroundColor: on ? s.hue.h : s.done ? s.hue.ht : t.c.surface, transform: [{ scale: on ? 1.16 : 1 }] }}>
              <Icon d={s.icon} size={16} color={on ? t.c.bg : s.done ? s.hue.h : t.c.text2} /></View>
          </Press>
        );
      })}
    </View>
  );
}
