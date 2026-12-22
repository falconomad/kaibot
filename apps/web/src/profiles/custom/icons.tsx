// The Custom wizard's icons (the prototype's kit.py ICON paths, 24 x 24, stroked). Decorative: every one sits beside
// words that say the same.
export const ICON = {
  stocks: "M12 4 L20 8.5 L12 13 L4 8.5 Z M4 12.5 L12 17 L20 12.5 M4 16.5 L12 21 L20 16.5",
  trend: "M3 17 L9 11 L13 15 L21 7 M15 7 H21 V13",
  sell: "M12 17 V5 M7 9.5 L12 4.5 L17 9.5 M5 20.5 H19",
  gauge: "M4.5 18 A9 9 0 1 1 19.5 18 M12 14 L16 9.5 M12 13 A1.5 1.5 0 1 0 12 16 A1.5 1.5 0 1 0 12 13",
  safety: "M12 3 L20 6 V12 C20 16.5 16.5 20 12 21 C7.5 20 4 16.5 4 12 V6 Z",
  shieldoff: "M12 3 L20 6 V12 C20 16.5 16.5 20 12 21 C7.5 20 4 16.5 4 12 V6 Z M4 4 L20 20",
  check: "M5 12 L10 17 L19 7",
  wrench: "M14.7 6.3 a1 1 0 0 0 0 1.4 l1.6 1.6 a1 1 0 0 0 1.4 0 l3.3 -3.3 a6 6 0 0 1 -7.9 7.9 l-6.2 6.2 a2.1 2.1 0 0 1 -3 -3 l6.2 -6.2 a6 6 0 0 1 7.9 -7.9 Z",
  list: "M9 6 H20 M9 12 H20 M9 18 H20 M4.5 6 H4.51 M4.5 12 H4.51 M4.5 18 H4.51",
  x: "M6 6 L18 18 M18 6 L6 18",
  minus: "M5 12 H19",
  plus: "M12 5 V19 M5 12 H19",
  lock: "M6 11 H18 V20 H6 Z M8.5 11 V8 A3.5 3.5 0 0 1 15.5 8 V11",
  stopsq: "M7 7 H17 V17 H7 Z",
  auto: "M12 3 V6 M5 9 H19 V19 H5 Z M9 13 V14.5 M15 13 V14.5 M2.5 13 V15 M21.5 13 V15",
  db: "M5 6 C5 3.5 19 3.5 19 6 C19 8.5 5 8.5 5 6 V18 C5 20.5 19 20.5 19 18 V6 M5 12 C5 14.5 19 14.5 19 12",
  pause: "M9 6 V18 M15 6 V18",
} as const;

/** The eleven sectors' icons (COLOURS.md 4), by ETF code. */
export const SECTOR_ICON: Record<string, string> = {
  XLK: "M7 7 H17 V17 H7 Z M10 3.5 V7 M14 3.5 V7 M10 17 V20.5 M14 17 V20.5 M3.5 10 H7 M3.5 14 H7 M17 10 H20.5 M17 14 H20.5",
  XLC: "M12 11 A2 2 0 1 0 12 15 A2 2 0 1 0 12 11 M12 15 V21 M7.5 17.5 A6.5 6.5 0 0 1 7.5 8.5 M16.5 8.5 A6.5 6.5 0 0 1 16.5 17.5 M4.5 20 A10.5 10.5 0 0 1 4.5 6 M19.5 6 A10.5 10.5 0 0 1 19.5 20",
  XLY: "M5 8 H19 L20 21 H4 Z M8.5 10.5 V7 A3.5 3.5 0 0 1 15.5 7 V10.5",
  XLV: "M12 20 C4 14.5 3 11 3 8.8 A4.8 4.8 0 0 1 12 6.8 A4.8 4.8 0 0 1 21 8.8 C21 11 20 14.5 12 20 Z",
  XLRE: "M5 21 V4 H15 V21 M15 10 H19 V21 M3 21 H21 M8.5 8 H11.5 M8.5 12 H11.5 M8.5 16 H11.5",
  XLI: "M3 21 V11 L9 14 V11 L15 14 V4 H20 V21 Z M8 17.5 H8.01 M12 17.5 H12.01 M16 17.5 H16.01",
  XLE: "M12 21 C7.5 21 5.5 17.8 5.5 14.8 C5.5 10.5 9.5 9 10 3.5 C14 5.5 18.5 9.5 18.5 14.8 C18.5 17.8 16.5 21 12 21 Z M12 21 C10 19.5 10 16.5 12 14.5 C14 16.5 14 19.5 12 21",
  XLP: "M3 4 H6 L8.5 15.5 H18 L20.5 7.5 H7 M9.5 19.5 H9.51 M17 19.5 H17.01",
  XLU: "M9 3 V8 M15 3 V8 M6.5 8 H17.5 V11 A5.5 5.5 0 0 1 6.5 11 Z M12 16.5 V21",
  XLF: "M3.5 9 L12 4 L20.5 9 Z M6 12 V17 M10 12 V17 M14 12 V17 M18 12 V17 M3.5 20.5 H20.5",
  XLB: "M12 3 L20 7.5 V16.5 L12 21 L4 16.5 V7.5 Z M4 7.5 L12 12 L20 7.5 M12 12 V21",
};

export function Icon({ d, size = 18, className }: { d: string; size?: number; className?: string }) {
  return (
    <svg className={className ? `cp-ic ${className}` : "cp-ic"} width={size} height={size} viewBox="0 0 24 24" aria-hidden="true">
      <path d={d} />
    </svg>
  );
}
