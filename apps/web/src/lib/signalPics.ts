// B7-6 (#1623, W6-34; redrawn #1943): one small chart per "Looks for" signal, keyed by the menu's own ids (0073
// kaibot.rule_signals, lib/rules.ts SIGNALS), on a 140 x 46 grid: the price line, the thing measured as a dashed guide (the
// average, the high, the month left out), and the part that does not count. Shared by the web and the native app.
export interface SignalPath { guide: string; line: string; rest?: string }
export const SIGNAL_PATHS: Record<string, SignalPath> = {
  trend_90: { guide: "M4 42 L136 6", line: "M4 41 L20 38 L36 32 L52 29 L68 24 L84 20 L100 15 L118 12 L136 6" },
  mom_12_1: { guide: "M116 3 V44", line: "M4 40 L24 36 L44 38 L64 24 L84 18 L104 8 L116 7", rest: "M116 7 L126 14 L136 11" },
  mom_6_1: { guide: "M60 3 V44 M116 3 V44", line: "M60 36 L74 28 L88 24 L102 12 L116 8", rest: "M4 30 L24 38 L42 33 L60 36 M116 8 L126 15 L136 12" },
  near_high: { guide: "M4 5 H136", line: "M4 40 L22 22 L40 30 L60 14 L80 22 L100 10 L118 12 L136 7" },
  above_avg_100: { guide: "M4 40 C50 37 90 33 136 28", line: "M4 38 L24 30 L44 33 L64 20 L84 22 L108 9 L136 5" },
  calm: { guide: "M4 14 H136 M4 32 H136", line: "M4 23 C14 19 22 27 34 23 C46 19 54 26 66 23 C78 20 88 26 100 23 C112 20 122 25 136 22" },
};
