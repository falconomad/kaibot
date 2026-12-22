// One class per profile (COLOURS.md 3): the hue of a profile wherever its name shows (profiles.css / badge.css read
// --pf-hue, --pf-tint, --pf-line from it).
import type { ProfileKind } from "./types";

export const KIND_COLOUR: Record<ProfileKind, string> = { default: "pf-k-default", guided: "pf-k-guided", flexible: "pf-k-flexible", custom: "pf-k-custom" };
