// More (the web's pages/More.tsx): Results, Settings and Help in one card, the colour in their pictures, then Sign out.
import { useState } from "react";
import { NAME } from "@kaibot/shared/brand";
import { PIC } from "@kaibot/shared/tileicons";
import { ILL } from "@kaibot/shared/profiles/ill";
import { runFacts, useRunProfile } from "@kaibot/shared/profiles/runs";
import { useAuth } from "../auth";
import { useRunCtx } from "../run";
import { useTheme } from "../theme";
import { Big, ListCard, ListRow, Note } from "../ui/Cards";
import { Screen } from "../ui/Screen";
import { Picture } from "../ui/Tile";

export function MoreScreen() {
  const t = useTheme(), { run } = useRunCtx(), kind = runFacts(run, useRunProfile(run.id, run.kind === "paper").data).kind;
  return (
    <Screen anchor="more" title="More" testID="more">
      <ListCard label="More pages">
        <Big><ListRow to="/results" title="Results" sub="How it has done, week by week" lead={<Picture shapes={PIC.bars} hue={t.tone("cyan").c} />} /></Big>
        <Big><ListRow to="/settings" title="Settings" sub="Appearance, devices, people, sign-in, runs and profiles" lead={<Picture shapes={ILL[kind]} hue={t.profile(kind).hue} />} /></Big>
        <Big><ListRow to="/how" title="Help" sub={`How ${NAME} decides, and the words`} lead={<Picture shapes={PIC.book} hue={t.tone("violet").c} />} /></Big>
      </ListCard>
      <ListCard><SignOutRow sub="Also turns off notifications on this device" /></ListCard>
      <Note mid>Paper trading only · simulated money</Note>
    </Screen>
  );
}
export function SignOutRow({ sub }: { sub: string }) {
  const { signOut } = useAuth(), [busy, setBusy] = useState(false);
  return <ListRow icon="out" title={busy ? "Signing out…" : "Sign out"} sub={sub} onAct={() => { if (busy) return; setBusy(true); void signOut().finally(() => setBusy(false)); }} testID="sign-out" />;
}
