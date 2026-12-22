// More (the web's pages/More.tsx): Results, Settings and Help as large tiles, then Sign out.
import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "expo-router";
import { useState } from "react";
import type { SeriesPoint } from "@kaibot/shared/book";
import { NAME } from "@kaibot/shared/brand";
import { PIC, TILE_ICON } from "@kaibot/shared/tileicons";
import { ILL } from "@kaibot/shared/profiles/ill";
import { runFacts, useRunProfile } from "@kaibot/shared/profiles/runs";
import { useAuth } from "../auth";
import { useRunCtx } from "../run";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { Icon } from "../ui/Icon";
import { Screen } from "../ui/Screen";
import { T } from "../ui/Text";
import { IconChip, MiniChart, Picture, TileCard } from "../ui/Tile";

export function MoreScreen() {
  const t = useTheme(), router = useRouter(), { run } = useRunCtx();
  // the pot's line from the figures Home already read; none is asked for here
  const series = useQueryClient().getQueryData<SeriesPoint[]>(["equity_series", run.id]), values = Array.isArray(series) ? series.map((p) => p.closeEquity) : [];
  const kind = runFacts(run, useRunProfile(run.id, run.kind === "paper").data).kind, go = (to: string) => () => router.navigate(to as never);
  return (
    <Screen anchor="more" title="More" testID="more">
      <TileCard big role="link" tone="cyan" title="Results" sub="How it has done, week by week" pic={values.length > 1 ? <MiniChart values={values} /> : <IconChip icon="trend" size="l" tone="cyan" />} onPress={go("/results")} />
      <TileCard big role="link" tone="blue" title="Settings" sub="Appearance, devices, people, sign-in, runs and profiles" pic={<Picture shapes={ILL[kind]} hue={t.profile(kind).hue} size={76} />} onPress={go("/settings")} />
      <TileCard big role="link" tone="violet" title="Help" sub={`How ${NAME} decides, and the words`} pic={<Picture shapes={PIC.book} hue={t.tone("violet").c} size={76} />} onPress={go("/how")} />
      <T size="sm" tone="text2">Paper trading only · simulated money</T>
      <SignOut />
      <T size="cap" tone="text2">Signing out also turns off notifications on this device.</T>
    </Screen>
  );
}
export function SignOut({ full = false }: { full?: boolean }) {
  const { signOut } = useAuth(), [busy, setBusy] = useState(false);
  return <Button full={full} label="Sign out" busy={busy} icon={<Icon d={TILE_ICON.out} size={18} />} onPress={() => { setBusy(true); void signOut().finally(() => setBusy(false)); }} />;
}
