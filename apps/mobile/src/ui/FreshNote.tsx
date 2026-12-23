import type { Freshness } from "@kaibot/shared/freshness";
import { T } from "./Text";
/** How old a figure is, in words, only while it is not live (the web's components/Fresh.tsx): amber once stale. */
export function FreshNote({ f, what }: { f: Freshness | null | undefined; what?: string }) {
  if (!f || f.state === "live" || !f.text) return null;
  return <T size="cap" tone={f.state === "stale" ? "amber" : "text2"} accessibilityLiveRegion="polite" accessibilityLabel={what ? `${what}: ${f.text}` : f.text}>{f.text}</T>;
}
