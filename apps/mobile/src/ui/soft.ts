// The "Soft" button faces (owner's pick, 23 Dec 2026; docs/design/buttons_soft.md), as the web's app.css "controls" draws
// them: no outline, a raised face with a small shadow that turns inward under the finger. For buttons only: cards, rows and
// open groups stay flat.
import type { ViewStyle } from "react-native";
import type { Theme } from "../theme";

/** `raised` any button, `main` the likely action, `end` the last step of a sale, `on` a filter that is chosen (ink),
 *  `thumb` the chosen part of a picker. */
export type Face = "raised" | "main" | "end" | "on" | "thumb";

export function face(t: Theme, f: Face, down = false, disabled = false): ViewStyle {
  const { c, shadow: s } = t;
  const [bg, lift] = { raised: [c.raised, s.lift], main: [c.main2, s.liftMain], end: [c.end2, s.liftEnd], on: [c.text, s.lift], thumb: [c.thumb, s.lift] }[f];
  return { borderWidth: 0, backgroundColor: disabled && f === "raised" ? c.surface2 : bg, // white on a white card without its shadow
    backgroundImage: f === "main" ? `linear-gradient(180deg, ${c.main1}, ${c.main2})` : f === "end" ? `linear-gradient(180deg, ${c.end1}, ${c.end2})` : undefined,
    boxShadow: disabled ? undefined : down ? s.press : lift };
}
/** The words on a face. */
export const faceInk = (t: Theme, f: Face) => ({ raised: t.c.text, main: t.c.onMain, end: t.c.onMain, on: t.c.bg, thumb: t.c.text })[f];
/** The groove a picker's thumb sits in. */
export const groove = (t: Theme): ViewStyle => ({ flexDirection: "row", gap: t.space[1], padding: t.space[1], borderWidth: 1, borderColor: t.c.line, borderRadius: t.radius.pill, backgroundColor: t.c.groove });
