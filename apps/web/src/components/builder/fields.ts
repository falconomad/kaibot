// #1943: the rule's six steps, each with its icon and its hue class (components/hues.css; Product, 22 Dec: a picked card takes
// its field's colour).
import type { IconName } from "../HueIcon";
export const STEP_LOOK: { hue: string; icon: IconName }[] = [
  { hue: "hue-from", icon: "globe" }, { hue: "hue-look", icon: "eye" }, { hue: "hue-hold", icon: "layers" },
  { hue: "hue-when", icon: "cal" }, { hue: "hue-out", icon: "umb" }, { hue: "hue-why", icon: "pen" },
];
