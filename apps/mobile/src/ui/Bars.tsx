// Bars against a cap (the web's components/Bars.tsx): the figure first, a neutral fill, the cap as one labelled line. A
// bar at 90% of the cap or more says "near the cap" in words too. A table stands behind it.
import { useState } from "react";
import { View } from "react-native";
import { nearCap } from "@kaibot/shared/sectors";
import { useTheme } from "../theme";
import { Button } from "./Button";
import { Table } from "./Table";
import { T } from "./Text";

export interface BarRow { key: string; label: string; pct: number }
export function Bars({ rows, cap, max = 50, label, table }: { rows: BarRow[]; cap: number | null; max?: number; label: string; table: { head: string[]; rows: string[][] } }) {
  const t = useTheme(), [asTable, setAsTable] = useState(false), w = (v: number) => `${Math.max(0, Math.min(100, (v / max) * 100))}%` as const;
  return (
    <View style={{ gap: t.space[2] }}>
      <Button kind="link" label={asTable ? "Show bars" : "Show table"} accessibilityLabel={`${asTable ? "Show bars" : "Show table"}: ${label}`} onPress={() => setAsTable(!asTable)} style={{ alignSelf: "flex-end" }} />
      {asTable ? <Table label={label} head={table.head} rows={table.rows} /> : (
        <View accessibilityLabel={label} style={{ gap: t.space[2] }}>
          {rows.map((r) => {
            const near = cap !== null && nearCap(r.pct, cap), fig = `${r.pct.toFixed(1)}%${near ? " · near the cap" : ""}`;
            return (
              <View key={r.key} accessible accessibilityLabel={`${r.label}: ${fig}`} style={{ gap: t.space[1] }}>
                <View style={{ flexDirection: "row", justifyContent: "space-between", gap: t.space[3] }}><T style={{ flex: 1 }}>{r.label}</T><T tone={near ? "amber" : "text"}>{fig}</T></View>
                <View style={{ height: 12, justifyContent: "center" }}>
                  <View style={{ width: w(r.pct), height: 12, backgroundColor: t.c.control, borderTopRightRadius: t.radius.tag, borderBottomRightRadius: t.radius.tag }} />
                  {cap !== null && <View style={{ position: "absolute", left: w(cap), top: -4, bottom: -4, width: 1, backgroundColor: t.c.text2 }} />}
                </View>
              </View>
            );
          })}
          {cap !== null && <View accessibilityElementsHidden importantForAccessibility="no-hide-descendants" style={{ height: 22 }}><View style={{ position: "absolute", left: w(cap), width: 100, marginLeft: -50, alignItems: "center" }}><T size="sm" tone="text2">{`${cap}% cap`}</T></View></View>}
        </View>
      )}
    </View>
  );
}
