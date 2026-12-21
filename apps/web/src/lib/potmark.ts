// P7-19 (#1678): the moment the pot is on the screen with the server's figures, for lib/vitals (kept apart so Home's
// first load carries only these few lines).
export const POT_MARK = "kb-pot";

/** Mark it once per start (Home calls it when the overview has come from the server, not from the last visit). */
export function markPot(): void {
  try { if (!performance.getEntriesByName(POT_MARK).length) performance.mark(POT_MARK); } catch { /* no User Timing */ }
}
