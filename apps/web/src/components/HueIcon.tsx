// #1943: the line icons of the Rules screens (sectors, themes, the rule's fields), from the approved prototype's set.
// Decoration: the word is always beside it.
const PATHS = {
  cloud: "M7 18.5 A4.5 4.5 0 0 1 7 9.5 A5.5 5.5 0 0 1 17.5 10.5 A4 4 0 0 1 17.5 18.5 Z",
  chip: "M7 7 H17 V17 H7 Z M10 3.5 V7 M14 3.5 V7 M10 17 V20.5 M14 17 V20.5 M3.5 10 H7 M3.5 14 H7 M17 10 H20.5 M17 14 H20.5",
  spark: "M12 3 L13.8 9.2 L20 11 L13.8 12.8 L12 19 L10.2 12.8 L4 11 L10.2 9.2 Z",
  laptop: "M5 5 H19 V15 H5 Z M2.5 19 H21.5",
  antenna: "M12 11 A2 2 0 1 0 12 15 A2 2 0 1 0 12 11 M12 15 V21 M7.5 17.5 A6.5 6.5 0 0 1 7.5 8.5 M16.5 8.5 A6.5 6.5 0 0 1 16.5 17.5 M4.5 20 A10.5 10.5 0 0 1 4.5 6 M19.5 6 A10.5 10.5 0 0 1 19.5 20",
  bag: "M5 8 H19 L20 21 H4 Z M8.5 10.5 V7 A3.5 3.5 0 0 1 15.5 7 V10.5",
  heart: "M12 20 C4 14.5 3 11 3 8.8 A4.8 4.8 0 0 1 12 6.8 A4.8 4.8 0 0 1 21 8.8 C21 11 20 14.5 12 20 Z",
  bank: "M3.5 9 L12 4 L20.5 9 Z M6 12 V17 M10 12 V17 M14 12 V17 M18 12 V17 M3.5 20.5 H20.5",
  wallet: "M4 7.5 A2.5 2.5 0 0 1 6.5 5 H17 V8 M4 7.5 V17.5 A2 2 0 0 0 6 19.5 H20 V8 H6 A2 2 0 0 1 4 7.5 M16 13.7 H16.01",
  factory: "M3 21 V11 L9 14 V11 L15 14 V4 H20 V21 Z M8 17.5 H8.01 M12 17.5 H12.01 M16 17.5 H16.01",
  flame: "M12 21 C7.5 21 5.5 17.8 5.5 14.8 C5.5 10.5 9.5 9 10 3.5 C14 5.5 18.5 9.5 18.5 14.8 C18.5 17.8 16.5 21 12 21 Z M12 21 C10 19.5 10 16.5 12 14.5 C14 16.5 14 19.5 12 21",
  cart: "M3 4 H6 L8.5 15.5 H18 L20.5 7.5 H7 M9.5 19.5 H9.51 M17 19.5 H17.01",
  building: "M5 21 V4 H15 V21 M15 10 H19 V21 M3 21 H21 M8.5 8 H11.5 M8.5 12 H11.5 M8.5 16 H11.5",
  plug: "M9 3 V8 M15 3 V8 M6.5 8 H17.5 V11 A5.5 5.5 0 0 1 6.5 11 Z M12 16.5 V21",
  cube: "M12 3 L20 7.5 V16.5 L12 21 L4 16.5 V7.5 Z M4 7.5 L12 12 L20 7.5 M12 12 V21",
  globe: "M12 3 A9 9 0 1 0 12 21 A9 9 0 1 0 12 3 M3 12 H21 M12 3 C15 6 15 18 12 21 C9 18 9 6 12 3",
  eye: "M2 12 C5 6.5 9 5 12 5 C15 5 19 6.5 22 12 C19 17.5 15 19 12 19 C9 19 5 17.5 2 12 Z M12 9 A3 3 0 1 0 12 15 A3 3 0 1 0 12 9",
  cal: "M4 6 H20 V20 H4 Z M4 10 H20 M8 3 V7 M16 3 V7",
  umb: "M12 3 V4 M3 13 A9 9 0 0 1 21 13 Z M12 13 V18.5 A2 2 0 0 0 16 18.5",
  lock: "M6 11 H18 V20 H6 Z M8.5 11 V8 A3.5 3.5 0 0 1 15.5 8 V11",
  bolt: "M13 3 L5 13.5 H11 L10 21 L19 10 H12.5 Z",
  moon: "M19 14.5 A8 8 0 1 1 9.5 5 A6.5 6.5 0 0 0 19 14.5 Z",
  send: "M21 3 L10 14 M21 3 L14 21 L10 14 L3 10 Z",
  play: "M8 5 L19 12 L8 19 Z",
  clock: "M12 3 A9 9 0 1 0 12 21 A9 9 0 1 0 12 3 M12 7 V12 L15 14",
  pen: "M4 20 L5 15.5 L16 4.5 L19.5 8 L8.5 19 Z",
  layers: "M12 3 L21 8 L12 13 L3 8 Z M3 12.5 L12 17.5 L21 12.5 M3 17 L12 22 L21 17",
};
export type IconName = keyof typeof PATHS;

export function HueIcon({ name, size = 18, width = 2 }: { name: IconName; size?: number; width?: number }) {
  return <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth={width} strokeLinecap="round" strokeLinejoin="round"><path d={PATHS[name]} /></svg>;
}
