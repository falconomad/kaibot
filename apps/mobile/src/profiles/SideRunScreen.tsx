// A side run's page (the web's profiles/SideRunPage.tsx; answers and actions are profiles/useSideRun.ts). Its figures
// always carry "simulated". "Make it the main run" sells the main book: it needs the typed words, and while it is being
// sent nothing closes the sheet.
import { useLocalSearchParams, useRouter } from "expo-router";
import { type ReactNode, useState } from "react";
import { View } from "react-native";
import { companyName } from "@kaibot/shared/companies";
import { dateWord, money } from "@kaibot/shared/fmt";
import { kindChip } from "@kaibot/shared/profiles/runs";
import { SIDE_CAP_GAP } from "@kaibot/shared/profiles/side";
import { PROMOTE_WORDS, SIDE_WORDS, sidePot, useSideRun } from "@kaibot/shared/profiles/useSideRun";
import { VIEW_ICON } from "@kaibot/shared/rulesview";
import { useOnce } from "../once";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { ListCard, ListRow, SectionHead } from "../ui/Cards";
import { CompanyTile } from "../ui/CompanyTile";
import { TypedConfirm } from "../ui/ConfirmSheet";
import { Pill } from "../ui/Pill";
import { Screen } from "../ui/Screen";
import { Sheet } from "../ui/Sheet";
import { ErrorState, Loading } from "../ui/States";
import { T } from "../ui/Text";
import { useWhenShown } from "../ui/platform";
import { RunBadge } from "./RunBadges";
import { ProfileChip } from "./RunMenu";

const Small = ({ children }: { children: string }) => <T size="cap" tone="text2" style={{ lineHeight: 19 }}>{children}</T>;
const Line = ({ children }: { children: ReactNode }) => <View style={{ borderTopWidth: 1, borderTopColor: useTheme().c.line }}>{children}</View>;
export function SideRunScreen() {
  const [about, setAbout] = useState(false), t = useTheme(), router = useRouter(), once = useOnce(), id = Number(useLocalSearchParams<{ id: string }>().id), x = useSideRun(id, useWhenShown(() => router.replace("/")));
  const back = { label: "Home", to: "/" };
  if (x.res.isPending) return <Screen back={back} title="Side run"><Loading what="the side run" variant="detail" /></Screen>;
  if (!x.data) return <Screen back={back} title="Side run"><ErrorState what="The side run" error={x.res.error ?? new Error("side runs are not in the database yet")} retry={() => void x.res.refetch()} /></Screen>;
  const { run: r, days, positions } = x.data, p = sidePot(r), ask = SIDE_WORDS.ask(r, x.none), over = SIDE_WORDS.over(x.data);
  return (
    <Screen back={back} title={r.profile.name} onRefresh={() => x.res.refetch()} testID="side-run">
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: t.space[2], marginTop: -t.space[2] }}>
        <ProfileChip kind={r.profile.kind} label={kindChip(r.profile.kind, r.level)} /><RunBadge kind="side">{SIDE_WORDS.tag}</RunBadge>
        {r.nets_off.length > 0 && <RunBadge kind="nets" count={r.nets_off.length} />}{r.market_filter_off && <RunBadge kind="filter" />}
      </View>
      <View style={{ borderRadius: 20, borderWidth: 1, borderColor: t.c.line, backgroundColor: t.c.surface, overflow: "hidden" }}>
        <View style={{ padding: t.space[4] }}><View accessible accessibilityLabel={`Paper pot, ${x.words}: ${p.pot}`}><T size="cap" tone="text2">Paper pot</T><T size="hero" weight="600" adjustsFontSizeToFit numberOfLines={1}>{p.pot}</T></View>
          {p.first ? <T size="sm" tone="text2">{p.first}</T> : <View style={{ flexDirection: "row", flexWrap: "wrap", gap: t.space[2], marginTop: t.space[2] }}>{p.total && <Pill v={p.total.up ? 1 : -1} size="cap">{p.total.t}</Pill>}{p.day && <Pill v={p.day.up ? 1 : -1} size="cap">{p.day.t}</Pill>}</View>}</View>
        <Line><ListRow icon={VIEW_ICON.info} title={<Small>{SIDE_WORDS.short}</Small>} label={SIDE_WORDS.short} hint="Opens the details" onPress={() => setAbout(true)} /></Line>
        {over && <Line><ListRow icon={VIEW_ICON.box} title={over} /></Line>}
        {r.note ? <Line><ListRow icon={VIEW_ICON.doc} title={<Small>{r.note}</Small>} /></Line> : null}
      </View>
      {(positions.length > 0 || days.length > 0) && <SectionHead count={days.length ? `${days.length} ${days.length === 1 ? "evening" : "evenings"} simulated` : undefined}>{`Holding ${positions.length}`}</SectionHead>}
      {positions.length > 0 && <ListCard label="Holding">{positions.map((h) => { const nm = companyName(h.symbol), since = `since ${dateWord(h.since)}`; return (
        <ListRow key={h.symbol} lead={<CompanyTile symbol={h.symbol} size={40} />} title={nm} sub={nm === h.symbol ? since : `${h.symbol} · ${since}`} end={<T size="sm" weight="600">{money(h.value)}</T>} />); })}</ListCard>}
      {r.status === "active" && <>
        <Button full label={SIDE_WORDS.make} hint="Asks for the words first" onPress={x.ask} />
        <ListCard label="Stop"><ListRow icon={VIEW_ICON.cross} tone="red" danger title={SIDE_WORDS.stop} sub={SIDE_WORDS.first} label={SIDE_WORDS.stop} hint="Asks first" onPress={x.askStop} testID="stop-side" /></ListCard>
        {x.stopError && !x.asksStop && <T tone="down" accessibilityRole="alert">{x.stopError}</T>}
      </>}
      <Sheet open={about} onClose={() => setAbout(false)} title={SIDE_WORDS.about}><T>{SIDE_WORDS.how(r)}</T><T>{SIDE_CAP_GAP}</T><T tone="text2">{`${x.words}.${r.not_tested ? ` ${SIDE_WORDS.notTested}` : ""}`}</T></Sheet>
      <Sheet open={x.asksStop} onClose={x.keepRunning} busy={x.stop.isPending} title={SIDE_WORDS.stopTitle} testID="stop-side-sheet" footer={<>
        <Button full primary label={SIDE_WORDS.stopKeep} disabled={x.stop.isPending} onPress={x.keepRunning} />
        <Button full kind="danger" label={x.stop.isPending ? SIDE_WORDS.stopping : SIDE_WORDS.stopGo} busy={x.stop.isPending} onPress={x.stopNow} testID="stop-side-go" /></>}>
        <T>{SIDE_WORDS.stopAsk}</T>
        {x.stopError && <T tone="down" accessibilityRole="alert">{x.stopError}</T>}
      </Sheet>
      <TypedConfirm open={x.asking} onClose={x.keep} title={SIDE_WORDS.title} words={PROMOTE_WORDS} confirm={SIDE_WORDS.go(x.none)} busyLabel={SIDE_WORDS.sending} keep={SIDE_WORDS.keep(x.none)} busy={x.promote.isPending} error={x.promoteError}
        onConfirm={(typed) => once(() => x.promote.mutateAsync(typed))}><T><T weight="600">{ask[0]}</T>{ask[1]}</T></TypedConfirm>
    </Screen>
  );
}
