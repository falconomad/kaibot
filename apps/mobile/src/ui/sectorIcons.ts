import { HUE_ICONS } from "@kaibot/shared/hueIcons";
import { SECTOR_ICON } from "@kaibot/shared/hues";

/** A sector's icon as a path string, by its fund's ticker; "other" for the rest. */
export const SECTOR_ICON_PATH: Record<string, string> = { other: HUE_ICONS.layers, ...Object.fromEntries(Object.entries(SECTOR_ICON).map(([k, n]) => [k, HUE_ICONS[n as keyof typeof HUE_ICONS]])) };
/** A sector the app has a hue and an icon for; anything else is "other", in grey (never an empty bar). */
export const knownSector = (s: string | null | undefined) => (s && s !== "other" && Object.prototype.hasOwnProperty.call(SECTOR_ICON, s) ? s : "other");
