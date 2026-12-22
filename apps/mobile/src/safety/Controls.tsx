// Pause buying and Sell everything (the web's pages/Controls.tsx). What is sent, when, and every word is the web's own
// hook (lib/useControls.ts): this file only draws it. The confirmation: a tap never sells; while the command is being
// sent nothing closes the sheet, the phone's back button included (ui/Sheet `busy`), so it is never left half sent.
import { useRouter } from "expo-router";
import { View } from "react-native";
import { FLATTEN_MORE, FLATTEN_TEXT, CONTROL_WORDS, type ControlsState, endedText, useControls } from "@kaibot/shared/useControls";
import type { Overview, Run } from "@kaibot/shared/types";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { FillCard } from "../ui/Card";
import { Icon } from "../ui/Icon";
import { Press } from "../ui/Press";
import { Sheet } from "../ui/Sheet";
import { T } from "../ui/Text";
import { CardHead, IconChip, TonePanel } from "../ui/Tile";
import { TILE_ICON } from "@kaibot/shared/tileicons";

export function Controls({ run, overview }: { run: Run; overview: Overview }) {
  const t = useTheme(), c = useControls(run, overview), router = useRouter();
  const onFill = { backgroundColor: t.c.surface, minHeight: t.size.tap };
  return (
    <FillCard tone="blue" testID="controls" style={{ gap: t.space[3] }}>
      <CardHead icon="sliders">Controls</CardHead>
      <T size="sm" tone="text2">{CONTROL_WORDS.lead}</T>
      {c.ended ? <T>{endedText(run)}</T> : (
        <>
          <Button full label={c.toggling ? CONTROL_WORDS.sending : c.pc.label} busy={c.busy} onPress={c.togglePause} style={onFill} testID="pause"
            icon={c.toggling ? undefined : <Icon d={TILE_ICON[c.pc.kind === "pause" ? "pause" : "play"]} size={18} stroke={3} color={t.c.warnText} />} />
          {c.flat === "none" && <Button full kind="danger" label={CONTROL_WORDS.sell} hint="Asks first" onPress={() => c.setConfirm(true)} style={onFill} testID="sell-all" />}
          <Press accessibilityRole="link" onPress={() => router.push("/rule")} style={{ minHeight: t.size.tap, justifyContent: "center", alignSelf: "flex-start" }}><T size="sm" tone="accent">{CONTROL_WORDS.level}</T></Press>
        </>
      )}
      {c.line && <T size="sm" tone={c.line.tone === "warn" ? "amber" : "text2"} accessibilityLiveRegion="polite" testID="pause-line">{c.line.text}</T>}
      <FlattenSheet c={c} />
      {c.levelLine && <T size="cap" tone="text2">{c.levelLine}</T>}
      {c.flat !== "none" && !c.ended && (
        <TonePanel tone={c.flat === "sent" ? "blue" : "amber"}><T size="sm"><T size="sm" weight="600">{FLATTEN_TEXT[c.flat]}</T>{c.flat === "waiting" ? ` ${FLATTEN_MORE}` : ""}</T></TonePanel>
      )}
      {c.error && <T size="sm" tone="down" accessibilityRole="alert">{c.error}</T>}
      {c.waitingFor && <T size="cap" tone="text2">{c.waitingFor}</T>}
    </FillCard>
  );
}

/** #1323: what is sold, when the orders go out, and that the run cannot be resumed. The button never waits for the book
 *  (#1971): it is the emergency sale, and the engine sells from its own books. */
function FlattenSheet({ c }: { c: ControlsState }) {
  const w = c.words();
  return (
    <Sheet open={c.confirm} onClose={() => c.setConfirm(false)} busy={c.busy} title={w.title} start={<IconChip icon="warn" tone="red" size="l" />} testID="sell-sheet"
      footer={<>
        <Button full primary label={CONTROL_WORDS.keep} disabled={c.busy} onPress={() => c.setConfirm(false)} />
        <Button full kind="danger" label={c.busy ? CONTROL_WORDS.sending : w.confirm} busy={c.busy} onPress={c.sellEverything} testID="sell-confirm" />
      </>}>
      <T>{w.what}{c.holdsLoading && <T tone="text2">{` ${CONTROL_WORDS.loading}`}</T>}</T>
      {w.when ? <T>{w.when}</T> : null}
      <T weight="600">{w.ends}</T>
      {c.error && <T size="sm" tone="down" accessibilityRole="alert">{c.error}</T>}
      <View />
    </Sheet>
  );
}
