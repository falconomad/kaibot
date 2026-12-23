import type { GroupId } from "../lib/safetynets";

/** The groups' icons (COLOURS.md 3): stocks, buy, sell, gauge, shield; safety nets in the green "net on" tone. */
export const GROUP_ICON: Record<GroupId, string> = {
  stocks: "M12 4 L20 8.5 L12 13 L4 8.5 Z M4 12.5 L12 17 L20 12.5 M4 16.5 L12 21 L20 16.5",
  buys: "M12 4 V16 M7 11.5 L12 16.5 L17 11.5 M5 20.5 H19",
  sells: "M12 17 V5 M7 9.5 L12 4.5 L17 9.5 M5 20.5 H19",
  limits: "M4.5 18 A9 9 0 1 1 19.5 18 M12 14 L16 9.5 M12 13 A1.5 1.5 0 1 0 12 16 A1.5 1.5 0 1 0 12 13",
  nets: "M12 3 L20 6 V12 C20 16.5 16.5 20 12 21 C7.5 20 4 16.5 4 12 V6 Z",
};
