// The sectors to tap, on the builder's first step (the web's profiles/custom/Bubbles.tsx; places and sizes: pics.ts).
import { View, useWindowDimensions } from "react-native";
import Animated, { useAnimatedStyle } from "react-native-reanimated";
import { SECTOR_ICON } from "@kaibot/shared/profiles/custom/iconpaths";
import { BUBBLES, BUBBLE_BOX } from "@kaibot/shared/profiles/custom/pics";
import { sectorCount, sectorName, stocksWord } from "@kaibot/shared/profiles/custom/universe";
import { useTheme } from "../theme";
import { Icon } from "../ui/Icon";
import { Press } from "../ui/Press";
import { T } from "../ui/Text";
import { buzz } from "../ui/platform";
import { useMove } from "./move";

const fill = { position: "absolute", left: 0, right: 0, top: 0, bottom: 0 } as const;
/** The sectors as circles sized by their count; all eleven is the whole S&P 500. */
export function SectorBubbles({ picked, exclude, onTap, disabled = false }: { picked: string[]; exclude: string[]; onTap: (code: string) => void; disabled?: boolean }) {
  const { w, h } = BUBBLE_BOX, room = Math.min(420, useWindowDimensions().width - 64), small = Math.min(1, room / 361), pct = (n: number, of: number) => `${(n / of) * 100}%` as const;
  return (
    <View accessibilityLabel="Sectors" style={{ width: "100%", maxWidth: 420, alignSelf: "center", aspectRatio: w / h }}>
      {BUBBLES.map((b) => <View key={b.k} style={{ position: "absolute", left: pct(b.x, w), top: pct(b.y, h), width: pct(b.d, w), aspectRatio: 1 }}><Bubble b={b} on={picked.includes(b.k)} n={sectorCount(b.k, exclude)} disabled={disabled} small={small} tap={() => onTap(b.k)} /></View>)}
    </View>
  );
}
function Bubble({ b, on, n, disabled, small, tap }: { b: (typeof BUBBLES)[number]; on: boolean; n: number; disabled: boolean; /** the words shrink with the circles on a narrow phone; the full name is spoken */ small: number; tap: () => void }) {
  const t = useTheme(), k = t.hue(b.k), x = useMove(on ? 1.02 : 0), grow = useAnimatedStyle(() => ({ transform: [{ scale: x.get() }] })), ink = on ? t.c.bg : k.h;
  return (
    <Press onPress={() => { buzz("tick"); tap(); }} disabled={disabled} scale={0.94} accessibilityRole="checkbox" accessibilityLabel={`${sectorName(b.k)}, ${stocksWord(n)}`} accessibilityState={{ checked: on, disabled }} style={{ width: "100%", height: "100%", borderRadius: 999, borderWidth: 2, borderColor: k.h, overflow: "hidden", alignItems: "center", justifyContent: "center" }}>
      <Animated.View style={[fill, { backgroundColor: k.h, borderRadius: 999 }, grow]} />
      <View><Icon d={SECTOR_ICON[b.k]} size={Math.round(17 * small)} color={ink} /></View><T size="cap" weight="600" maxFontSizeMultiplier={1} numberOfLines={b.l.includes(" ") && b.d < 84 ? 2 : 1} adjustsFontSizeToFit minimumFontScale={0.7} style={{ color: ink, fontSize: 12.6 * small, lineHeight: 14 * small, textAlign: "center", paddingHorizontal: 2 }}>{b.l}</T><T size="cap" weight="600" maxFontSizeMultiplier={1} style={{ color: ink, fontSize: 12.6 * small, lineHeight: 14 * small }}>{n}</T>
    </Press>
  );
}
