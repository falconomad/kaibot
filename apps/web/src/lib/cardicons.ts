// The icons that the clean-up's cards (components/Cards.tsx, the phone app's ui/Cards.tsx) add to the filled tiles' set,
// 24 x 24 and stroked, and the mark before a state's word: a state is never told by its colour alone.
export const CARD_ICON = {
  exit: "M14 4 H19 V20 H14 M10 8 L6 12 L10 16 M6 12 H15",
  db: "M5 6 C5 3.5 19 3.5 19 6 C19 8.5 5 8.5 5 6 V18 C5 20.5 19 20.5 19 18 V6 M5 12 C5 14.5 19 14.5 19 12",
  wallet: "M4 7 H20 V19 H4 Z M4 7 L16 4 V7 M16 13 H16.01",
  stops: "M12 17 V5 M7 9.5 L12 4.5 L17 9.5 M5 20.5 H19",
  empty: "M4 13 H8 L10 16 H14 L16 13 H20 M4 13 L6.5 6 H17.5 L20 13 V19 H4 Z",
  shieldTick: "M12 3 L20 6 V12 C20 16.5 16.5 20 12 21 C7.5 20 4 16.5 4 12 V6 Z M8.5 12 L11 14.5 L15.5 9.5",
} as const;
export type CardIcon = keyof typeof CARD_ICON;
export const STATE_MARK = { green: "M5 12.5 L10 17.5 L19 7", red: "M12 4 L21 20 H3 Z M12 10 V14.5 M12 17.2 H12.01", amber: "M9 9.2 A3.2 3.2 0 1 1 12 12.6 V14.2 M12 18 H12.01", grey: "M6 12 H18" } as const;
export type StateTone = keyof typeof STATE_MARK;
