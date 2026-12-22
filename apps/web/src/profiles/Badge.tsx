// Profiles v1 section 3.8: the run badges, one component, three kinds. "Safety nets off · N" and "Market filter off"
// in the warning tone (never the red alarm), "Side run: simulated" neutral. Always text; the glyph is decoration.
// A badge that opens its list is a button. Small and in the first load (Home shows it): its CSS is badge.css.
import type { ReactNode } from "react";
import "./badge.css";
import { badgeText, type BadgeKind } from "./badgewords";
export { badgeText, type BadgeKind } from "./badgewords";

const SHIELD_OFF = "M12 3 L20 6 V12 C20 16.5 16.5 20 12 21 C7.5 20 4 16.5 4 12 V6 Z M4 4 L20 20";

export function RunBadge({ kind, count = 0, onOpen, children }: { kind: BadgeKind; count?: number; onOpen?: () => void; children?: ReactNode }) {
  const body = <>{kind !== "side" && <svg className="kb-badge-g" width="14" height="14" viewBox="0 0 24 24" aria-hidden="true"><path d={SHIELD_OFF} /></svg>}
    {children ?? badgeText(kind, count)}</>;
  const cls = `kb-badge ${kind === "side" ? "sim" : "wn"}`;
  return onOpen ? <button type="button" className={cls} aria-haspopup="dialog" onClick={onOpen}>{body}</button> : <span className={cls}>{body}</span>;
}
