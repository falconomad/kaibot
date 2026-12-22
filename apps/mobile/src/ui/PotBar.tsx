// The pot as one bar (the web's PotBar): each stock in its sector's hue, cash grey. The bar is a drawing; the chips
// below are the targets and show one sector at a time.
import { useState } from "react";
import { View } from "react-native";
import { sectorName } from "@kaibot/shared/sectors";
import { useTheme } from "../theme";
import { Icon } from "./Icon";
import { Chip } from "./Pill";
import { T } from "./Text";
import { face } from "./platform";
import { SECTOR_ICON_PATH, knownSector } from "./sectorIcons";

export interface PotBarStock { symbol: string; value: number; sector: string | null }
export function PotBar({ stocks, cash, pot, only, onOnly }: { stocks: PotBarStock[]; cash: number | null; pot: number; only: string | null; onOnly: (sector: string | null) => void }) {
  const t = useTheme(), [w, setW] = useState(0);
  if (!(pot > 0) || !stocks.length) return null;
  const pct = (v: number) => (v / pot) * 100, by = new Map<string, number>();
  for (const s of stocks) by.set(knownSector(s.sector), (by.get(knownSector(s.sector)) ?? 0) + s.value);
  const legend = [...by.entries()].sort((a, b) => b[1] - a[1]), pick = (k: string) => onOnly(only === k ? null : k), hasCash = cash !== null && cash > 0;
  const total = stocks.reduce((n, s) => n + s.value, 0) + (hasCash ? cash : 0), wide = (v: number) => (w * v) / total;
  const grey = { h: t.c.lineStrong, ht: t.c.surface2, hl: t.c.lineStrong };
  const seg = (key: string, group: string, v: number, name: string, c: typeof grey, ink: string) => {
    const dim = only !== null && only !== group, fits = wide(v) >= name.length * 9 + 8;
    return <View key={key} style={{ flexGrow: v, flexBasis: 0, minWidth: 4, alignItems: "center", justifyContent: "center", backgroundColor: dim ? c.ht : c.h }}>{fits && <T maxFontSizeMultiplier={1} style={{ fontSize: 13, lineHeight: 16, fontFamily: face("700"), color: dim ? t.c.text2 : ink }}>{name}</T>}</View>;
  };
  return (
    <View style={{ gap: t.space[3] }}>
      <View accessible accessibilityRole="image" accessibilityLabel={`The pot by stock: ${stocks.map((s) => `${s.symbol} ${pct(s.value).toFixed(0)}%`).join(", ")}${hasCash ? `, cash ${pct(cash).toFixed(0)}%` : ""}.`}
        onLayout={(e) => setW(e.nativeEvent.layout.width)} style={{ flexDirection: "row", gap: 2, height: 52, borderRadius: t.radius.row, overflow: "hidden" }}>
        {stocks.map((s) => seg(s.symbol, knownSector(s.sector), s.value, s.symbol, t.hue(knownSector(s.sector)), t.c.paper))}{hasCash && seg("cash", "cash", cash, "Cash", grey, t.c.ink)}
      </View>
      <View accessibilityLabel="Show one sector" style={{ flexDirection: "row", flexWrap: "wrap", gap: t.space[2] }}>
        {legend.map(([k, v]) => { const c = t.hue(k); return <Chip small key={k} label={`${k === "other" ? "Other" : sectorName(k)} ${pct(v).toFixed(0)}%`} on={only === k} colors={c} onPress={() => pick(k)} icon={<Icon d={SECTOR_ICON_PATH[k] ?? SECTOR_ICON_PATH.other} size={16} color={c.h} />} />; })}
        {hasCash && <Chip small label={`Cash ${pct(cash).toFixed(0)}%`} on={only === "cash"} colors={{ ...grey, h: t.c.text2 }} onPress={() => pick("cash")} icon={<Icon d={SECTOR_ICON_PATH.XLF} size={16} color={t.c.text2} />} />}
      </View>
    </View>
  );
}
/** Whether a row shows under the filter (null: every row). */
export const inFilter = (only: string | null, sector: string | null) => only === null || knownSector(sector) === only;
