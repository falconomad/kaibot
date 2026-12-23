// Saving with a net off (profiles_v1.md 3.9): the typed words and what the sheet says at each letter, for both apps.
import { CONFIRM_WORDS, isTurnOff } from "./model";

/** How many letters of "turn off" are typed so far, from the start (leading spaces ignored, any case). */
export function matched(typed: string): number {
  const t = typed.toLowerCase().replace(/^\s+/, "");
  let m = 0;
  while (m < t.length && m < CONFIRM_WORDS.length && t[m] === CONFIRM_WORDS[m]) m++;
  return m;
}

export function confirmView(typed: string, nets: number, busy: boolean) {
  const ok = isTurnOff(typed), m = matched(typed);
  const wrong = typed.trim().length > 0 && !ok && typed.toLowerCase().replace(/^\s+/, "").length > m;
  return { ok, m, wrong, title: `Save with ${nets} safety net${nets === 1 ? "" : "s"} off?`,
    left: ok ? "Unlocked. You can save." : wrong ? "Type the two words turn off" : m ? `${CONFIRM_WORDS.length - m} to go` : "The lock opens letter by letter.",
    button: busy ? "Saving…" : `Save with ${nets} net${nets === 1 ? "" : "s"} off` };
}
export const CONFIRM_LABELS = { type: "Type turn off to confirm", keep: "Keep the nets on" } as const;
