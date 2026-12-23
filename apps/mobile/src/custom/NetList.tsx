// The Safety nets of the Custom page (the web's profiles/custom/NetList.tsx): one list, each net with its switch. Its words open
// the whole sentence and what switching it off risks. A net that is off says so in amber, in the chip, the words and the warning.
import { useState } from "react";
import { type HostInstance, View } from "react-native";
import { label, risk, sentence } from "@kaibot/shared/profiles/custom/model";
import { type NetView, netViews } from "@kaibot/shared/profiles/custom/netlist";
import { type RowCtx, SOON, riskTail, rowState } from "@kaibot/shared/profiles/custom/rowstate";
import { useTheme } from "../theme";
import { ListCard, ListRow } from "../ui/Cards";
import { Sheet } from "../ui/Sheet";
import { T } from "../ui/Text";
import { Toggle } from "../ui/Toggle";
import { RiskBox } from "./rows";

export function NetList({ ctx, mark }: { ctx: RowCtx; /** where a refused setting is, to bring it into view */ mark: (key: string, v: HostInstance | null) => void }) {
  const [about, setAbout] = useState<NetView | null>(null), [shown, setShown] = useState(false);
  return (
    <>
      <ListCard label="Safety nets">{netViews(ctx.caps, ctx.eff).map((n) => <View key={n.f.key} collapsable={false} ref={(v) => { mark(n.f.key, v); }}><Net n={n} ctx={ctx} open={() => { setAbout(n); setShown(true); }} /></View>)}</ListCard>
      <Sheet open={shown} onClose={() => setShown(false)} title={about ? label(about.f) : ""}>{about && <><T>{sentence(about.f)}</T>{risk(about.f) ? <T tone="text2">{risk(about.f)}</T> : null}</>}</Sheet>
    </>
  );
}
function Net({ n, ctx, open }: { n: NetView; ctx: RowCtx; open: () => void }) {
  const t = useTheme(), { f, warn, live } = n, key = f.key, { was } = rowState(f, ctx), err = ctx.errors[key];
  const words = `${warn ? "Switched off. " : ""}${n.short}${live || n.unused ? "" : `. ${SOON}`}`;
  return (
    <View>
      {was !== null && <View style={{ position: "absolute", left: 0, top: t.space[3], bottom: t.space[3], width: 3, borderRadius: 2, backgroundColor: t.c.pCustom }} />}
      <ListRow icon={n.icon} tone={n.tone} title={label(f)} sub={warn ? <T size="cap" tone="amber">{words}</T> : words} label={`${label(f)}. ${words}`} hint="Opens the details" chevron={false} onPress={open}
        extra={<View style={{ justifyContent: "center", paddingRight: t.space[3] }}><Toggle name={label(f)} on={ctx.eff[key] !== false} disabled={!live || ctx.busy} onChange={(on) => { if (live && !ctx.busy) ctx.set(key, on); }} /></View>} />
      {(was !== null || err || warn) && <View style={{ gap: t.space[2], paddingHorizontal: t.space[4], paddingBottom: t.space[3] }}>
        {was !== null && <T size="cap" tone="text2">{`was ${was}`}</T>}
        {err ? <T size="cap" tone="down" accessibilityRole="alert">{err}</T> : null}
        {warn && <RiskBox><T size="sm" weight="600" tone="amber">Net off. </T>{`${risk(f)}${riskTail(ctx, was)}`}</RiskBox>}
      </View>}
    </View>
  );
}
