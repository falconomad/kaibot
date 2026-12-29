// Pause buying and Sell everything (the web's pages/Controls.tsx). What is sent, when, and every word is the web's own
// hook (lib/useControls.ts): this file only draws it. The confirmation: a tap never sells; while the command is being
// sent nothing closes the sheet, the phone's back button included (ui/Sheet `busy`), so it is never left half sent.
import { View } from "react-native";
import { unreadSale } from "@kaibot/shared/controlwords";
import { FLATTEN_MORE, CONTROL_WORDS, type ControlsState, endedText, useControls } from "@kaibot/shared/useControls";
import type { Overview, Run } from "@kaibot/shared/types";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { ListCard, ListRow } from "../ui/Cards";
import { Icon } from "../ui/Icon";
import { Sheet } from "../ui/Sheet";
import { T } from "../ui/Text";
import { StatusRow } from "../ui/StatusRow";
import { IconChip } from "../ui/Tile";
import { SELL_NOTE, pauseCaption } from "@kaibot/shared/safetycards";
import { TILE_ICON } from "@kaibot/shared/tileicons";

export function Controls({ run, overview, dbDown, unread, caption = pauseCaption(false, true) }: { run: Run; /** undefined: not read */ overview: Overview | undefined; dbDown?: boolean; /** the list of runs could not be read again */ unread?: boolean; /** what holds under the button now (lib/safetycards.ts) */ caption?: string }) {
  const t = useTheme(), c = useControls(run, overview, dbDown), small = { textAlign: "center" as const, paddingHorizontal: t.space[5] };
  return (
    <View testID="controls" style={{ gap: t.space[2] }}>
      {c.ended ? <T>{endedText(run)}</T> : (
        <>
          <Button full primary label={c.toggling ? CONTROL_WORDS.sending : c.main.label} busy={c.busy} disabled={!c.main.on} onPressIn={c.onMain.down} onPressOut={c.onMain.up} onPress={c.onMain.tap} testID="pause"
            icon={c.toggling ? undefined : <Icon d={TILE_ICON[c.main.kind === "pause" ? "pause" : "play"]} size={19} stroke={2.6} color={t.c.onMain} />} />
          <T size="cap" tone="text2" style={small}>{caption}</T>
        </>
      )}
      {c.line && <T size="cap" tone={c.line.tone === "warn" ? "amber" : "text2"} style={small} accessibilityLiveRegion="polite" testID="pause-line">{c.line.text}</T>}
      {c.back && !c.ended && <Button small label={c.back.label} disabled={c.busy} onPressIn={c.onBack.down} onPressOut={c.onBack.up} onPress={c.onBack.tap} style={{ alignSelf: "center" }} testID="take-back" />}
      {c.moved && <T size="sm" tone="amber" accessibilityRole="alert">{c.moved}</T>}
      {c.error && <T size="sm" tone="down" accessibilityRole="alert">{c.error}</T>}
      {c.sellRow && <View style={{ marginTop: t.space[3] }}><ListCard><ListRow danger icon="exit" tone="red" title={c.sellRow} sub={SELL_NOTE} label={c.sellRow} hint={SELL_NOTE} onPress={() => c.setConfirm(true)} testID="sell-all" /></ListCard></View>}
      <FlattenSheet c={c} unread={unread ? unreadSale(run) : null} />
      {c.flatText && !c.ended && (
        <StatusRow tone={c.flat === "sent" ? "info" : "warn"}><T size="sm"><T size="sm" weight="600">{c.flatText}</T>{c.flat === "waiting" ? ` ${FLATTEN_MORE}` : ""}</T></StatusRow>
      )}
      {c.levelLine && <T size="cap" tone="text2" style={small}>{c.levelLine}</T>}
      {c.waitingFor && <T size="cap" tone="text2" style={small}>{c.waitingFor}</T>}
    </View>
  );
}

/** #1323: what is sold, when the orders go out, and that the run cannot be resumed. The button never waits for the book
 *  (#1971): it is the emergency sale, and the engine sells from its own books. */
function FlattenSheet({ c, unread }: { c: ControlsState; unread: string | null }) {
  const w = c.words();
  return (
    <Sheet open={c.confirm} onClose={() => c.setConfirm(false)} busy={c.busy} title={w.title} start={<IconChip icon="warn" tone="red" size="l" />} testID="sell-sheet"
      footer={<>
        <Button full primary label={CONTROL_WORDS.keep} disabled={c.busy} onPress={() => c.setConfirm(false)} />
        <Button full kind="danger" label={c.busy ? CONTROL_WORDS.sending : w.confirm} busy={c.busy} onPress={c.sellEverything} testID="sell-confirm" />
      </>}>
      <T>{w.what}{c.holdsLoading && <T tone="text2">{` ${CONTROL_WORDS.loading}`}</T>}</T>
      {w.when ? <T>{w.when}</T> : null}
      {c.againNote ? <T tone="amber">{c.againNote}</T> : null}
      {w.behind ? <T tone="amber">{w.behind}</T> : null}
      <T weight="600">{w.ends}</T>
      {unread ? <T tone="amber">{unread}</T> : null}
      {c.error && <T size="sm" tone="down" accessibilityRole="alert">{c.error}</T>}
      <View />
    </Sheet>
  );
}
