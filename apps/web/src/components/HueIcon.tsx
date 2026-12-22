// #1943: the line icons of the Rules screens (sectors, themes, the rule's fields), drawn from lib/hueIcons.ts.
// Decoration: the word is always beside it.
import { HUE_ICONS, type IconName } from "../lib/hueIcons";

export type { IconName };
export function HueIcon({ name, size = 18, width = 2 }: { name: IconName; size?: number; width?: number }) {
  return <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth={width} strokeLinecap="round" strokeLinejoin="round"><path d={HUE_ICONS[name]} /></svg>;
}
