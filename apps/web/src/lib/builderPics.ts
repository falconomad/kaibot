// #1943: how far a finger goes before a swipe moves on. Shared by the web and the native app.

/** A swipe that moves on: at least 44 px sideways, and more sideways than up or down. */
export const swipeStep = (dx: number, dy: number): -1 | 0 | 1 => (Math.abs(dx) > 44 && Math.abs(dx) > Math.abs(dy) ? (dx < 0 ? 1 : -1) : 0);
