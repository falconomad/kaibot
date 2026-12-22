// One class per profile (COLOURS.md 3): the hue of a profile wherever its name shows (profiles.css / badge.css read
// --pf-hue, --pf-tint, --pf-line from it).
import type { ProfileKind } from "./types";

export const KIND_COLOUR: Record<ProfileKind, string> = { default: "pf-k-default", guided: "pf-k-guided", flexible: "pf-k-flexible", custom: "pf-k-custom" };

/** Each profile's icon (COLOURS.md 3): default auto, Guided compass, Flexible sliders, Custom wrench. */
export const KIND_ICON: Record<ProfileKind, string> = {
  default: "M12 3 V6 M5 9 H19 V19 H5 Z M9 13 V14.5 M15 13 V14.5 M2.5 13 V15 M21.5 13 V15",
  guided: "M12 3 A9 9 0 1 0 12 21 A9 9 0 1 0 12 3 M15.5 8.5 L13.5 13.5 L8.5 15.5 L10.5 10.5 Z",
  flexible: "M4 7 H12 M18 7 H20 M4 17 H6 M12 17 H20 M15 4 A3 3 0 1 0 15 10 A3 3 0 1 0 15 4 M9 14 A3 3 0 1 0 9 20 A3 3 0 1 0 9 14",
  custom: "M14.7 6.3 a1 1 0 0 0 0 1.4 l1.6 1.6 a1 1 0 0 0 1.4 0 l3.3 -3.3 a6 6 0 0 1 -7.9 7.9 l-6.2 6.2 a2.1 2.1 0 0 1 -3 -3 l6.2 -6.2 a6 6 0 0 1 7.9 -7.9 Z",
};
