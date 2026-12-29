// P7-7 (#1638): the app's frame in the page itself, so the first paint is the app's shape (header, PAPER, the navigation,
// the tab bar) and not an empty, softly lit page while the script loads. The build writes it into index.html's #root
// (vite.config.ts appFrame); React draws the same markup (components/BootFrame.tsx) for as long as the gate waits for
// the session and the ownership check, so nothing changes on screen when React starts. The shell's own loading state
// (components/Shell.tsx, S7-6 #1646) has the same places, so the page area is the only thing that fills in: until then plain bars stand there, never an empty page.
//
// Plain markup with the app's own classes (app.css): no inline style and no script, so the Content-Security-Policy is
// unchanged. Nothing in it is a link or a button yet (it is aria-hidden and inert); one "Loading" status speaks for it.
// The logo's box is kept (same size, so PAPER does not move) but drawn empty: the logo draws itself in once, when React
// starts (components/Logo.tsx), as it always has.
//
// This file is read by vite.config.ts at build time: no imports from the app (the tab labels and icons are checked
// against components/Shell.tsx by bootframe.dom.test.tsx).

/** The desktop and tablet links (Shell.tsx NAV, page map v6): the fifth folds into More ▾ on tablets. */
export const FRAME_NAV = ["Home", "Portfolio", "Rules", "Safety", "Results"] as const;
/** The phone's tab bar (Shell.tsx TABS), with each tab's icon path. */
export const FRAME_TABS: readonly (readonly [string, string])[] = [
  ["Home", "M3 11 L12 4 L21 11 V20 H14 V14 H10 V20 H3 Z"],
  ["Portfolio", "M4 7 H20 M4 12 H20 M4 17 H14"],
  ["Rules", "M4 7 H14 M18 7 H20 M4 17 H8 M12 17 H20 M16 5 A2 2 0 1 0 16 9 A2 2 0 1 0 16 5 M10 15 A2 2 0 1 0 10 19 A2 2 0 1 0 10 15"],
  ["Safety", "M12 3 L20 6 V12 C20 16.5 16.5 20 12 21 C7.5 20 4 16.5 4 12 V6 Z"],
  ["More", "M5 11 a1 1 0 1 0 .01 0 Z M12 11 a1 1 0 1 0 .01 0 Z M19 11 a1 1 0 1 0 .01 0 Z"],
];
const SHOWN = 4;

const icon = (d: string, size = 22) =>
  `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="${d}"/></svg>`;
const GEAR = "M12 15 A3 3 0 1 0 12 9 A3 3 0 1 0 12 15 Z M19.4 15 a1.65 1.65 0 0 0 .33 1.82 l.06 .06 a2 2 0 1 1 -2.83 2.83 l-.06 -.06 a1.65 1.65 0 0 0 -1.82 -.33 a1.65 1.65 0 0 0 -1 1.51 V21 a2 2 0 1 1 -4 0 v-.09 A1.65 1.65 0 0 0 9 19.4 a1.65 1.65 0 0 0 -1.82 .33 l-.06 .06 a2 2 0 1 1 -2.83 -2.83 l.06 -.06 A1.65 1.65 0 0 0 4.68 15 a1.65 1.65 0 0 0 -1.51 -1 H3 a2 2 0 1 1 0 -4 h.09 A1.65 1.65 0 0 0 4.6 9 a1.65 1.65 0 0 0 -.33 -1.82 l-.06 -.06 a2 2 0 1 1 2.83 -2.83 l.06 .06 A1.65 1.65 0 0 0 9 4.68 a1.65 1.65 0 0 0 1 -1.51 V3 a2 2 0 1 1 4 0 v.09 a1.65 1.65 0 0 0 1 1.51 a1.65 1.65 0 0 0 1.82 -.33 l.06 -.06 a2 2 0 1 1 2.83 2.83 l-.06 .06 A1.65 1.65 0 0 0 19.4 9 a1.65 1.65 0 0 0 1.51 1 H21 a2 2 0 1 1 0 4 h-.09 a1.65 1.65 0 0 0 -1.51 1 Z";

/** The frame's markup. `box`: the wordmark's box (brand/mark.ts), so the empty logo has the logo's size. */
export function frameHtml(box: readonly number[]): string {
  const links = FRAME_NAV.map((l, i) => `<a${i >= SHOWN ? ' class="nav-fold"' : ""}>${l}</a>`).join("");
  const tabs = FRAME_TABS.map(([l, d]) => `<a><span class="tab-ico">${icon(d)}</span>${l}</a>`).join("");
  return `<div class="shell shell-pending boot-frame" aria-hidden="true" inert="">`
    + `<header class="top"><div class="brand-lockup"><span class="brand"><svg class="logo logo-word" viewBox="${box.join(" ")}"></svg></span>`
    + `<span class="pill">PAPER</span></div>`
    + `<nav class="topnav">${links}<div class="navmenu nav-more"><button type="button" class="navmenu-btn" tabindex="-1">More <span>▾</span></button></div></nav>`
    + `<a class="navmenu-btn intel">Intel <span class="tag">Beta</span></a>`
    + `<div class="spacer"></div>`
    + `<span class="chip engine-chip"><span class="boot-dot"></span><b>Checking…</b></span>`
    + `<div class="navmenu account-menu end hide-sm"><button type="button" class="navmenu-btn" tabindex="-1">${icon(GEAR)}</button></div>`
    + `</header><div class="body body-pending"><main><div class="boot-sk">${"<span class=\"sk\"></span>".repeat(6)}</div></main></div><nav class="tabbar">${tabs}</nav></div>`
    + `<p class="sr-only" role="status">Loading</p>`;
}

/** Where the build puts the frame in index.html. */
export const FRAME_SLOT = "<!--app-frame-->";
