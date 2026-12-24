// A company's tile (the web's StockBadge): its logo on its own colour, or its ticker on a tint. Logos come from the
// dashboard's own address (/api/logo), never from an outside host; without that address (.env) the ticker shows.
// While the logo is on its way the tile is grey, as on the web: the ticker is only for a stock with no logo (owner, 24 Dec 2026).
import { Image } from "expo-image";
import { useEffect, useState } from "react";
import { View } from "react-native";
import { lookupDomain, ownLogoUrl, peekDomain } from "@kaibot/shared/logos";
import { initials, logoSources, scaled, tintOf } from "@kaibot/shared/tile";
import { WEB_URL } from "../env";
import { useLogoFill } from "../logofill";
import { patient } from "../patient";
import { type Tone, useTheme } from "../theme";
import { Icon } from "./Icon";
import { Bar } from "./Skeleton";
import { T } from "./Text";
import { face } from "./platform";

const broken = new Set<string>(), drawn = new Set<string>();   // images that failed, and those that were on screen once: drawn again without the grey
/** Over the whole tile until its logo is here. */
function Grey() {
  const t = useTheme();
  return <View testID="tile-wait" style={{ position: "absolute", top: 0, bottom: 0, left: 0, right: 0, backgroundColor: t.c.surface }}><Bar h="100%" /></View>;
}
const own = patient((u, i) => fetch(u, i)), fromOwn = (path: string, init?: RequestInit) => own(`${WEB_URL}${path}`, init);

export function CompanyTile({ symbol, size: base = 40, label = false, whole = false }: { symbol: string; size?: number; /** it stands alone: read its ticker aloud */ label?: boolean; whole?: boolean }) {
  const t = useTheme(), size = scaled(base);
  const [, again] = useState(0);
  const found = peekDomain(symbol);
  useEffect(() => {
    if (found || !WEB_URL) return;
    let live = true;
    void lookupDomain(symbol, fromOwn).then(() => { if (live) again((n) => n + 1); });
    return () => { live = false; };
  }, [symbol, found]);
  const src = WEB_URL && found ? logoSources(symbol, found.domain).find((s) => ownLogoUrl(s).startsWith("/") && !broken.has(s)) : undefined;
  const k = useLogoFill(symbol, src, fromOwn);
  const a11y = label ? { accessible: true, accessibilityRole: "image" as const, accessibilityLabel: symbol } : { accessibilityElementsHidden: true, importantForAccessibility: "no-hide-descendants" as const };
  const f = initials(symbol, size, whole);
  const box = { width: src ? size : f.width, height: size, borderRadius: size * 0.22, overflow: "hidden" as const, alignItems: "center" as const, justifyContent: "center" as const, borderWidth: 1, borderColor: src ? t.pick(["#FFFFFF14", "#00000014"]) : "#FFFFFF14" };
  if (WEB_URL && !found) return <View {...a11y} style={[box, { width: size, borderColor: t.c.line }]}><Grey /></View>;
  if (!src)
    return (
      <View {...a11y} style={[box, { backgroundColor: t.pick(tintOf(symbol)) }]}>
        <T allowFontScaling={false} style={{ fontSize: f.font, lineHeight: Math.round(f.font * 1.2), fontFamily: face("700"), letterSpacing: -0.2 }}>{f.text}</T>
      </View>
    );
  return (
    <View {...a11y} style={[box, { backgroundColor: k.bg }]}>
      <Image source={{ uri: `${WEB_URL}${ownLogoUrl(src)}` }} contentFit="contain" cachePolicy="disk" transition={t.duration.base} style={{ width: size * (1 - k.pad / 50), height: size * (1 - k.pad / 50) }}
        onLoad={() => { if (!drawn.has(src)) { drawn.add(src); again((n) => n + 1); } }} onError={() => { broken.add(src); again((n) => n + 1); }} />
      {!drawn.has(src) && <Grey />}
    </View>
  );
}
/** The same tile for a row with no company (a halt, a note): an icon on a tone's tint. */
export function SystemTile({ d, tone = "grey", size: base = 36 }: { d: string; tone?: Tone; size?: number }) {
  const t = useTheme(), c = t.tone(tone), size = scaled(base);
  return <View style={{ width: size, height: size, borderRadius: size * 0.22, alignItems: "center", justifyContent: "center", backgroundColor: c.t, borderWidth: 1, borderColor: t.c.line }}><Icon d={d} size={Math.round(size * 0.46)} color={c.c} /></View>;
}
/** A stock's tile with a mark at its corner: bought (blue, arrow in) or sold (violet, arrow out). */
export function SideTile({ symbol, side, size = 40 }: { symbol: string; side: "buy" | "sell" | "alert" | null; size?: number }) {
  const t = useTheme(), c = t.tone(side === "buy" ? "blue" : side === "alert" ? "amber" : "violet");
  return (
    <View><CompanyTile symbol={symbol} size={size} />
      {side && <View style={{ position: "absolute", right: -4, bottom: -4, width: 21, height: 21, borderRadius: 11, borderWidth: 2, borderColor: t.c.surface, backgroundColor: c.t, alignItems: "center", justifyContent: "center" }}>
        <Icon d={side === "buy" ? "arrowIn" : side === "alert" ? "M12 5 V13 M12 18.5 H12.01" : "arrowOut"} size={12} color={c.c} stroke={3} /></View>}
    </View>
  );
}
