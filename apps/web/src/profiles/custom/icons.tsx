// The Custom wizard's icons (the prototype's kit.py ICON paths, 24 x 24, stroked). Decorative: every one sits beside
// words that say the same. The paths are iconpaths.ts, shared with the phone app.
export { ICON, SECTOR_ICON } from "./iconpaths";

export function Icon({ d, size = 18, className }: { d: string; size?: number; className?: string }) {
  return (
    <svg className={className ? `cp-ic ${className}` : "cp-ic"} width={size} height={size} viewBox="0 0 24 24" aria-hidden="true">
      <path d={d} />
    </svg>
  );
}
