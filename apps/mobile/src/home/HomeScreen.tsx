// Home, natively: the same content as the web's Home first screen (page_map_v5 section 2, "Home"): the pot, its change,
// the same amount in SPY, the next action, the pot chart ($ / % / Below peak), and the experiment row. Loading, empty
// (no run yet), error and offline states as the web has them.
import { useState } from "react";
import { Modal, Pressable, View } from "react-native";
import { money, signedMoney } from "@kaibot/shared/fmt";
import { engineState } from "@kaibot/shared/engine";
import type { KbApi } from "@kaibot/shared/kbapi";
import { useOnline } from "../net";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { PotChart } from "../ui/PotChart";
import { Card } from "../ui/Card";
import { Screen as Page } from "../ui/Screen";
import { EmptyState as Empty, ErrorState, Loading, OfflineNote as OfflineStrip } from "../ui/States";
import { T, toneOf } from "../ui/Text";
import { type ExperimentRow, homeModel } from "./model";
import { useHome } from "./useHome";

const Screen = (p: Parameters<typeof Page>[0]) => <Page anchor="home" {...p} />;

export function HomeScreen({ kb, now }: { kb: KbApi; now?: () => Date }) {
  const online = useOnline();
  const h = useHome(kb);
  const [refreshing, setRefreshing] = useState(false);
  const refresh = () => { setRefreshing(true); void h.refetch().finally(() => setRefreshing(false)); };
  const lastRead = h.overview.dataUpdatedAt || h.runs.dataUpdatedAt || null;
  const offline = !online ? <OfflineStrip since={lastRead} /> : null;

  if (h.runs.isError && !h.runs.data) return <Screen>{offline}<ErrorState what="The runs" error={h.runs.error} retry={() => void h.runs.refetch()} /></Screen>;
  if (h.runs.data && !h.run)
    return <Screen onRefresh={refresh} refreshing={refreshing}>{offline}<Empty title="No run yet">There is no paper run yet. Start one on the web app, in Settings › Runs; the native screen for it comes later.</Empty></Screen>;
  if (h.overview.isError && !h.overview.data)
    return <Screen>{offline}<ErrorState what="The run overview" error={h.overview.error} retry={() => void h.overview.refetch()} /></Screen>;
  if (!h.run || !h.overview.data || (h.run.kind === "paper" && h.book.isPending && h.book.fetchStatus !== "idle"))
    return <Screen>{offline}{online || h.runs.data ? <Loading what="Home" /> : null}</Screen>;

  const t0 = now ? now() : new Date();
  const engine = engineState(h.overview.data, h.run, undefined, t0.getTime(), { offline: !online, dbDown: false, since: lastRead });
  const m = homeModel(h.run, h.overview.data, h.book.data, h.series.data, engine, t0);
  return (
    <Screen onRefresh={refresh} refreshing={refreshing}>
      {offline}
      {m.experiment && <StatusRow row={m.experiment} />}
      <View accessibilityLabel="Paper pot" style={{ gap: 4 }}>
        <T size="cap" tone="text3" accessibilityRole="header">{m.label}</T>
        <T size="hero" testID="pot">{money(m.pot)}</T>
        <View style={{ flexDirection: "row", flexWrap: "wrap", columnGap: 12 }}>
          <T size="sm" tone={toneOf(m.allTime)}>{signedMoney(m.allTime)} all time</T>
          {m.day && <T size="sm" tone={toneOf(m.day.pnl)}>{signedMoney(m.day.pnl)} {m.day.label}</T>}
        </View>
        <T size="sm" tone="text2" testID="vs">{m.vsSame ?? m.vsSpy}</T>
        {m.next && <T size="sm" tone="text2" testID="next">{m.next}</T>}
        {!engine.live && !engine.asleep && h.run.kind === "paper" && !m.ended && <T size="sm" tone="amber">{engine.note}</T>}
      </View>
      <Card>
        <PotChart data={m.curve} start={h.run.amount_usd} below={m.below} endLine={m.endLine} same={m.sameLine}
          caption={m.vsSame !== null ? `The same amount in SPY: ${m.sameNote}.` : null} />
      </Card>
    </Screen>
  );
}

/** One status row; its explanation opens in a sheet (the web's StatusRow and Sheet). */
function StatusRow({ row }: { row: ExperimentRow }) {
  const t = useTheme();
  const [open, setOpen] = useState(false);
  const bg = { exp: t.c.expBg, warn: t.c.amberTint, info: t.c.accentTint, neutral: t.c.surface2 }[row.tone];
  return (
    <>
      <Pressable accessibilityRole="button" accessibilityHint="Opens the explanation" onPress={() => setOpen(true)}
        style={{ minHeight: t.size.tap, borderRadius: t.radius.row, backgroundColor: bg, paddingHorizontal: t.space[4], paddingVertical: t.space[3],
          flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: t.space[2] }}>
        <T size="sm" style={{ flex: 1 }} tone={row.tone === "warn" ? "amber" : "text"}>{row.text}</T>
        <T size="lg" tone="text3" accessibilityElementsHidden importantForAccessibility="no">›</T>
      </Pressable>
      <Modal visible={open} animationType="slide" transparent onRequestClose={() => setOpen(false)}>
        <View style={{ flex: 1, justifyContent: "flex-end", backgroundColor: t.c.scrim }}>
          <View accessibilityViewIsModal style={{ backgroundColor: t.c.surface, borderTopLeftRadius: t.radius.card, borderTopRightRadius: t.radius.card,
            padding: t.space[6], gap: t.space[3] }}>
            <T size="lg" weight="600" accessibilityRole="header">{row.title}</T>
            <T>{row.body}</T>
            <Button label="Close" onPress={() => setOpen(false)} />
          </View>
        </View>
      </Modal>
    </>
  );
}
