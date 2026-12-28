// The web's tab bar: Home, Portfolio, Rules, Safety, More, from the same table (lib/navmap.ts). The open tab has its icon
// in blue, its label in ink and a short bar at the top edge; Safety carries a dot while a halt is in force or the engine is offline.
import { openPage } from "@/openPage";
import { useGlobalSearchParams, usePathname } from "expo-router";
import { View } from "react-native";
import { MORE_ICON, NAV, TABS, type Tab, tabOf, under } from "@kaibot/shared/navmap";
import { useFrame } from "../run";
import { useTheme } from "../theme";
import { Icon } from "./Icon";
import { Press } from "./Press";
import { T } from "./Text";
import { buzz, useEdges } from "./platform";

/** The last address seen under each tab, so a tab opens where its owner left it; a tap on the open tab goes to its first. */
const UNDER_MORE = ["/more", "/results", "/settings", "/how", "/side"];
const lastIn = new Map<Tab, string>();
export function TabBar() {
  const t = useTheme(), edge = useEdges(), path = usePathname(), here = tabOf(path), facts = useFrame()?.facts;
  // the start page and the sign-in's pages belong to no tab; an address counts with what stands after its "?": a rule being built is named there
  const q = Object.entries(useGlobalSearchParams()).filter((x): x is [string, string] => x[0] !== "id" && typeof x[1] === "string"), search = q.length ? `?${new URLSearchParams(q).toString()}` : "";
  if (here !== "/" && (here !== "/more" || UNDER_MORE.some((p) => under(path, p)))) lastIn.set(here, path + search);
  const dot = facts?.red.length ? "breach" : facts?.dot ?? null;
  return (
    <View accessibilityRole="tablist" accessibilityLabel="Main" style={{ flexDirection: "row", backgroundColor: t.c.bg, borderTopWidth: 1, borderTopColor: t.c.surface2, paddingTop: t.space[2], paddingHorizontal: t.space[1], paddingBottom: edge.bottom }}>
      {TABS.map((to) => {
        const n = NAV.find((x) => x.to === to), label = n?.label ?? "More", on = here === to, mark = to === "/safety" ? dot : null;
        return (
          <Press key={to} scale={0.94} accessibilityRole="tab" accessibilityState={{ selected: on }} accessibilityLabel={mark ? `${label}, ${mark === "breach" ? "halted" : "not running"}` : label}
            onPress={() => { if (!on) buzz("tick"); const last = lastIn.get(to); openPage(to); if (!on && last && last !== to) openPage(last); }} style={{ flex: 1, minHeight: t.size.tabItem, alignItems: "center", justifyContent: "center", gap: t.space[1] }}>
            {on && <View style={{ position: "absolute", top: -t.space[2], width: 28, height: 3, borderBottomLeftRadius: 3, borderBottomRightRadius: 3, backgroundColor: t.c.sea }} />}
            <View><Icon d={n?.icon ?? MORE_ICON} size={22} color={on ? t.c.seaInk : t.c.text3} />
              {mark && <View style={{ position: "absolute", top: -2, right: -4, width: 9, height: 9, borderRadius: 5, borderWidth: 2, borderColor: t.c.bg, backgroundColor: mark === "breach" ? t.c.down : t.c.amber }} />}</View>
            <T size="cap" weight="600" maxFontSizeMultiplier={1.15} numberOfLines={1} style={{ color: on ? t.c.text : t.c.text3, letterSpacing: 0.26 }}>{label}</T>
          </Press>
        );
      })}
    </View>
  );
}
