import { usePathname } from "expo-router";
import { useState } from "react";
import { View } from "react-native";
import { headerName, runFacts, useRunProfile } from "@kaibot/shared/profiles/runs";
import type { Overview, Run } from "@kaibot/shared/types";
import { useTheme } from "../theme";
import { Icon } from "../ui/Icon";
import { Press } from "../ui/Press";
import { T } from "../ui/Text";
import { RunMenu } from "./RunMenu";

/** The header's run switcher: the run's name without its amount and its profile as a dot in its hue; its spoken
 *  name says both. It opens the runs. */
export function RunSwitch({ run, runs, pickRun, overview }: { run: Run; runs: Run[]; pickRun?: (id: number) => void; overview?: Overview }) {
  const t = useTheme(), rp = useRunProfile(run.kind === "paper" ? run.id : null), f = runFacts(run, rp.data), wizard = usePathname() === "/profiles/custom", p = t.profile(wizard ? "custom" : f.kind), [open, setOpen] = useState(false);
  // while the Custom wizard sets up a new profile, the pill says so, as on the web
  const name = run.label ?? `Run ${run.id}`;
  return (
    <>
      <Press onPress={() => setOpen(true)} accessibilityLabel={`Run: ${name}${wizard ? ", Custom · new" : f.chip && `, ${f.chip}`}. Change run`}
        style={{ flexDirection: "row", alignItems: "center", gap: t.space[1], minHeight: t.size.tap, maxWidth: 190, flexShrink: 1, borderRadius: t.radius.pill, borderWidth: 1, borderColor: p.line, backgroundColor: p.tint, paddingLeft: t.space[2], paddingRight: t.space[1] }}>
        <T size="sm" weight="600" numberOfLines={1} style={{ flexShrink: 1 }}>{headerName(name).short}</T>
        <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[1], flexShrink: 0 }}><View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: p.hue }} /><Icon d="chevronDown" size={16} /></View>
      </Press>
      <RunMenu open={open} onClose={() => setOpen(false)} run={run} runs={runs} pickRun={pickRun} overview={overview} />
    </>
  );
}
