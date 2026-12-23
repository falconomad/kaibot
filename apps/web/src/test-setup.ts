// Vitest setup (vite.config.ts test.setupFiles). #1328: dates leave out the year when it is this year; the fixtures are
// set in 2026, so "this year" is 2026 in the tests, whatever year they run in.
import { setYearClock } from "./lib/fmt";

setYearClock(() => new Date("2026-12-12T12:00:00Z"));

// The shell's sheet is fetched after the first screen (components/SheetLater.tsx): in the tests it is there already.
import { loadSheet } from "./components/SheetLater";
await loadSheet();
