// A side run's page (the web's profiles/SideRunPage.tsx; answers and actions are profiles/useSideRun.ts). Its figures
// always carry "simulated". "Make it the main run" sells the main book: it needs the typed words, and while it is being
// sent nothing closes the sheet.
import { useLocalSearchParams, useRouter } from "expo-router";
import { View } from "react-native";
import { dateWord, money } from "@kaibot/shared/fmt";
import { kindChip } from "@kaibot/shared/profiles/runs";
import { SIDE_CAP_GAP } from "@kaibot/shared/profiles/side";
import { PROMOTE_WORDS, SIDE_WORDS, sidePot, useSideRun } from "@kaibot/shared/profiles/useSideRun";
import { useOnce } from "../once";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { TypedConfirm } from "../ui/ConfirmSheet";
import { Screen } from "../ui/Screen";
import { Sheet } from "../ui/Sheet";
import { ErrorState, Loading } from "../ui/States";
import { Figure, T } from "../ui/Text";
import { RunBadge } from "./RunBadges";
import { ProfileChip } from "./RunMenu";

export function SideRunScreen() {
  const t = useTheme(), router = useRouter(), once = useOnce(), id = Number(useLocalSearchParams<{ id: string }>().id), x = useSideRun(id, () => router.replace("/"));
  const back = { label: "Home", to: "/" };
  if (x.res.isPending) return <Screen back={back} title="Side run"><Loading what="the side run" variant="detail" /></Screen>;
  if (!x.data) return <Screen back={back} title="Side run"><ErrorState what="The side run" error={x.res.error ?? new Error("side runs are not in the database yet")} retry={() => void x.res.refetch()} /></Screen>;
  const { run: r, days, positions } = x.data, p = sidePot(r), ask = SIDE_WORDS.ask(r);
  return (
    <Screen back={back} title={r.profile.name} onRefresh={() => x.res.refetch()} testID="side-run">
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: t.space[2] }}>
        <ProfileChip kind={r.profile.kind} label={kindChip(r.profile.kind, r.level)} /><RunBadge kind="side">{x.words}</RunBadge>
        {r.nets_off.length > 0 && <RunBadge kind="nets" count={r.nets_off.length} />}{r.market_filter_off && <RunBadge kind="filter" />}
      </View>
      <Card>
        <T tone="text2" weight="600" accessibilityRole="header">{`Paper pot · ${x.words}`}</T>
        <T size="xl">{p.pot}</T>
        {p.first ? <T>{p.first}</T> : <View style={{ flexDirection: "row", flexWrap: "wrap", columnGap: t.space[2] }}>{p.day && <Figure v={p.day.up ? 1 : -1}>{p.day.t}</Figure>}{p.total && <Figure v={p.total.up ? 1 : -1}>{p.total.t}</Figure>}</View>}
        {r.not_tested && <T tone="text2">{SIDE_WORDS.notTested}</T>}
        {r.note ? <T tone="text2">{r.note}</T> : null}
        <T size="cap" tone="text2">{SIDE_CAP_GAP}</T><T size="cap" tone="text2">{SIDE_WORDS.how(r)}</T>
      </Card>
      {positions.length > 0 &&
        <Card><T weight="600" accessibilityRole="header">{`Holding ${positions.length}`}<T size="sm" tone="text2">{` · ${x.words}`}</T></T>
        <View>{positions.map((h, i) => <View key={h.symbol} accessible style={{ flexDirection: "row", justifyContent: "space-between", paddingVertical: t.space[3], borderTopWidth: i ? 1 : 0, borderTopColor: t.c.line }}><View><T weight="600">{h.symbol}</T><T size="sm" tone="text2">{`since ${dateWord(h.since)}`}</T></View><T weight="600">{money(h.value)}</T></View>)}</View></Card>}
      {days.length > 0 && <T size="cap" tone="text2">{`${days.length} ${days.length === 1 ? "evening" : "evenings"} simulated · ${x.words}`}</T>}
      {r.status === "active" && (
        <View style={{ gap: t.space[2] }}>
          <Button full label={SIDE_WORDS.make} hint="Asks for the words first" onPress={x.ask} />
          <Button full kind="danger" label={SIDE_WORDS.stop} hint="Asks first" onPress={x.askStop} testID="stop-side" />
          {x.stopError && !x.asksStop && <T tone="down" accessibilityRole="alert">{x.stopError}</T>}
        </View>
      )}
      <Sheet open={x.asksStop} onClose={x.keepRunning} busy={x.stop.isPending} title={SIDE_WORDS.stopTitle} testID="stop-side-sheet" footer={<>
        <Button full primary label={SIDE_WORDS.stopKeep} disabled={x.stop.isPending} onPress={x.keepRunning} />
        <Button full kind="danger" label={x.stop.isPending ? SIDE_WORDS.stopping : SIDE_WORDS.stopGo} busy={x.stop.isPending} onPress={x.stopNow} testID="stop-side-go" /></>}>
        <T>{SIDE_WORDS.stopAsk}</T>
        {x.stopError && <T tone="down" accessibilityRole="alert">{x.stopError}</T>}
      </Sheet>
      <TypedConfirm open={x.asking} onClose={x.keep} title={SIDE_WORDS.title} words={PROMOTE_WORDS} confirm={SIDE_WORDS.go} busyLabel={SIDE_WORDS.sending} keep={SIDE_WORDS.keep} busy={x.promote.isPending} error={x.promoteError}
        onConfirm={(typed) => once((o) => x.promote.mutate(typed, o))}><T><T weight="600">{ask[0]}</T>{ask[1]}</T></TypedConfirm>
    </Screen>
  );
}
