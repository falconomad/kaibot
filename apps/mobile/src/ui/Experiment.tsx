// The experiment's label and its one sheet (the web's components/Experiment.tsx): a lab note, neutral with a dashed edge
// and the flask, never a brand colour.
import { View } from "react-native";
import { NAME } from "@kaibot/shared/brand";
import { type Experiment, type multiDayFrom, parseRetired, retiredText } from "@kaibot/shared/experiment";
import { experimentView, noDecisionText } from "@kaibot/shared/experimentwords";
import { ruleName } from "@kaibot/shared/explain";
import { useTheme } from "../theme";
import { Icon } from "./Icon";
import { KV } from "./KV";
import { Tag } from "./Pill";
import { Sheet } from "./Sheet";
import { T } from "./Text";

export function ExpTag({ children }: { children: string }) {
  const t = useTheme();
  return <Tag dashed icon={<Icon d="flask" size={14} color={t.c.expText} />}>{children}</Tag>;
}
export function ExperimentBody({ e, md }: { e: Experiment; md?: ReturnType<typeof multiDayFrom> }) {
  const v = experimentView(e), st = md?.rules.find((r) => r.rule === e.strategy) ?? null, gone = parseRetired(st?.note ?? "");
  return (
    <>
      <ExpTag>{v.text}</ExpTag>
      <T>{v.tip}</T>
      {(v.cap || v.stop) && <View><>{v.cap && <KV k="Most it may hold" first>{v.cap}</KV>}{v.stop && <KV k="Stop line" first={!v.cap}>{v.stop}</KV>}</></View>}
      {st?.retired ? <T tone="amber">{retiredText(ruleName(e.strategy), gone.fellPct, gone.session)}</T> : st?.note ? <T tone="text2">{noDecisionText(st.note)}</T> : null}
      <T size="sm" tone="text2">{`There is no trade-by-trade control: ${NAME} decides on its own within these limits.`}</T>
    </>
  );
}
export function ExperimentSheet({ e, md, open, onClose }: { e: Experiment; md?: ReturnType<typeof multiDayFrom>; open: boolean; onClose: () => void }) {
  return <Sheet open={open} onClose={onClose} title={ruleName(e.strategy)}><ExperimentBody e={e} md={md} /></Sheet>;
}
