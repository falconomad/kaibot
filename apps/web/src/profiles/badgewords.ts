// The run badges' words (profiles v1 section 3.8), for both apps.
export type BadgeKind = "nets" | "filter" | "side";
export function badgeText(kind: BadgeKind, count = 0): string {
  return kind === "nets" ? `Safety nets off · ${count}` : kind === "filter" ? "Market filter off" : "Side run: simulated, not sent to Alpaca";
}
