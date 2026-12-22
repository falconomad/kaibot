// Where every page is and which tab it belongs to (page map v6). No DOM: the web's components/Shell.tsx and the phone
// app's tab bar read the same table.

/** Page map v6 (#1600, docs/design/page_map_v6.md): where the names lead. Rules opens the library (`/rule/rules`) with
 *  the current rule's card first; its Lists segment is `/rule/lists`; the current rule's own page is `/rule`. */
export const DEST = { results: "/results", rule: "/rule", rules: "/rule/rules", lists: "/rule/lists" } as const;

// Page map v6 (docs/design/page_map_v6.md; #1600, the owner's decision of 17 Dec 2026). Five places: Home, Portfolio
// (open and closed positions, and Activity), Rules (the current rule, the rules library, stock lists and themes),
// Safety, and More (Results, Settings, Help, Sign out). Desktop: Home, Portfolio, Rules, Safety and Results as links,
// Settings, Help and Sign out under the account menu (⚙). Tablets (761-1099 px): the first four, Results under More ▾.
// Phones: the tab bar Home · Portfolio · Rules · Safety · More.
export const NAV: { to: string; label: string; icon: string }[] = [
  { to: "/", label: "Home", icon: "M3 11 L12 4 L21 11 V20 H14 V14 H10 V20 H3 Z" },
  { to: "/positions", label: "Portfolio", icon: "M4 7 H20 M4 12 H20 M4 17 H14" },
  { to: DEST.rules, label: "Rules", icon: "M4 7 H14 M18 7 H20 M4 17 H8 M12 17 H20 M16 5 A2 2 0 1 0 16 9 A2 2 0 1 0 16 5 M10 15 A2 2 0 1 0 10 19 A2 2 0 1 0 10 15" },
  { to: "/safety", label: "Safety", icon: "M12 3 L20 6 V12 C20 16.5 16.5 20 12 21 C7.5 20 4 16.5 4 12 V6 Z" },
  { to: DEST.results, label: "Results", icon: "M5 20 V12 M12 20 V5 M19 20 V9" },
];
export const MORE_ICON = "M5 12 H5.01 M12 12 H12.01 M19 12 H19.01";
/** The phone's tabs, by the address each one opens first. */
export const TABS = ["/", "/positions", DEST.rules, "/safety", "/more"] as const;
export type Tab = (typeof TABS)[number];
/** The addresses under each tab other than Home: the tab is the active one on all of them. Anything else is under More
 *  (Results, Settings, Help and the old addresses that redirect there). */
export const UNDER: Record<Exclude<Tab, "/" | "/more">, string[]> = {
  "/positions": ["/positions", "/activity", "/portfolio", "/trades", "/tape", "/holdings"],
  [DEST.rules]: ["/rule", "/rules", "/strategy", "/gate"],
  "/safety": ["/safety", "/health"],
};
export const under = (path: string, p: string) => path === p || path.startsWith(p + "/");
/** Which tab a page belongs to. */
export function tabOf(path: string): Tab {
  if (path === "/") return "/";
  for (const [tab, ps] of Object.entries(UNDER)) if (ps.some((p) => under(path, p))) return tab as Tab;
  return "/more";
}
/** Pages reached from More: the More tab is the active one on them (Results, Settings, Help). */
export const UNDER_MORE = ["/more", "/results", "/report", "/settings", "/how"];

/** The pages a tab or a segment opens: a fade, never a push, whatever their depth (page map v6). */
export const TAB_PAGES = ["/", "/positions", "/activity", DEST.rules, DEST.lists, "/rule", "/safety", "/more", "/results", "/settings", "/how"];
/** v4 PR 7: a detail page (two path segments: /positions/12, /rule/rules/new) is a push; a tab is a fade. */
export const navKind = (path: string) => (!TAB_PAGES.includes(path) && path.split("/").filter(Boolean).length >= 2 ? "push" : "tab");

