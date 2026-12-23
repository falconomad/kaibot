// A group's company tiles, stacked (the web's components/TileStack.tsx): each covers the one before by 4, the rest is "+N".
// `open` fans them all out in rows. Decoration: the card beside it says the count and the tickers.
import { View } from "react-native";
import Animated, { ZoomIn } from "react-native-reanimated";
import { useTheme } from "../theme";
import { CompanyTile } from "./CompanyTile";
import { T } from "./Text";
import { useStill } from "./motion";

/** `full`: the most tiles drawn when all fit; past that, `show` tiles and "+N". `ring`: the colour they lie on. */
export function TileStack({ symbols, full = 5, show = 4, open = false, ring, size = 36 }: { symbols: string[]; full?: number; show?: number; open?: boolean; ring?: string; size?: number }) {
  const t = useTheme(), still = useStill(), edge = ring ?? t.c.surface;
  const drawn = open || symbols.length <= full ? symbols : symbols.slice(0, show), more = symbols.length - drawn.length;
  return (
    <View accessibilityElementsHidden importantForAccessibility="no-hide-descendants" style={{ flexDirection: "row", alignItems: "center", flexWrap: open ? "wrap" : "nowrap", gap: open ? t.space[2] : 0 }}>
      {drawn.map((s, i) => (
        <Animated.View key={`${s}${open}`} entering={open && !still ? ZoomIn.duration(t.duration.slow).delay(Math.min(i * 18, 160)) : undefined}
          style={{ borderWidth: 1, borderColor: edge, backgroundColor: edge, borderRadius: t.radius.input, marginLeft: !open && i ? -t.space[1] : 0 }}><CompanyTile symbol={s} size={size} whole /></Animated.View>
      ))}
      {more > 0 && <T size="cap" weight="700" tone="text2" style={{ marginLeft: t.space[1] }}>{`+${more}`}</T>}
    </View>
  );
}
