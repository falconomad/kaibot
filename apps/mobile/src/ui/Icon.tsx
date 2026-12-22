// The web's icons are plain path strings on a 24 box, drawn with a 2 px round stroke; this draws the same strings.
import Svg, { Path } from "react-native-svg";
import { useTheme } from "../theme";

export const ICONS = {
  chevron: "M9 5 L16 12 L9 19", chevronDown: "M6 9 L12 15 L18 9", back: "M15 5 L8 12 L15 19", close: "M6 6 L18 18 M18 6 L6 18", check: "M5 12.5 L10 17.5 L19 7",
  plus: "M12 5 V19 M5 12 H19", minus: "M5 12 H19", calendar: "M4 6 H20 V20 H4 Z M4 10 H20 M8 3 V7 M16 3 V7", empty: "M4 13 H8 L10 16 H14 L16 13 H20 M4 13 L6.5 6 H17.5 L20 13 V19 H4 Z",
  flask: "M9 3h6M10 3v6l-5 9a2 2 0 0 0 1.8 3h10.4a2 2 0 0 0 1.8-3l-5-9V3M7.5 15h9", arrowIn: "M12 5 V18 M6.5 12.5 L12 18 L17.5 12.5", arrowOut: "M12 19 V6 M6.5 11.5 L12 6 L17.5 11.5",
  search: "M11 4 A7 7 0 1 0 11 18 A7 7 0 1 0 11 4 M16 16 L20.5 20.5", lock: "M6 11 H18 V20 H6 Z M8.5 11 V8 A3.5 3.5 0 0 1 15.5 8 V11", undo: "M8 5 L4 9 L8 13 M4 9 H14 A5.5 5.5 0 0 1 14 20 H9",
} as const;
export type IconKey = keyof typeof ICONS;
/** `d`: a name above, or any 24-box path string (the shared icon tables: NAV, KIND_ICON, hueIcons). Decorative: the words
 *  beside it say what it means. */
export function Icon({ d, size = 22, color, stroke = 2 }: { d: IconKey | (string & {}); size?: number; color?: string; stroke?: number }) {
  const t = useTheme();
  const path = (ICONS as Record<string, string>)[d] ?? d;
  return (
    <Svg width={size} height={size} viewBox="0 0 24 24" fill="none" accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      <Path d={path} stroke={color ?? t.c.text2} strokeWidth={stroke} strokeLinecap="round" strokeLinejoin="round" />
    </Svg>
  );
}
