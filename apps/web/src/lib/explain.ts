// Plain language for the engine's codes. Every screen shows these words; the code itself stays in a tooltip
// (`title`), so nothing is lost for debugging. Pure: no React, unit-tested in explain.test.ts.
// Loaded with the first screen: what only a trade's or a setup's page says is in explaintrade.ts.
import { NAME } from "../brand/brand";
export * from "./rulenames";

/** Engine v3 test phase (decision 15). One sentence for Live and Report, with the plan. */
export const TEST_PHASE = {
  text: `${NAME} trades on paper only while its rules are tested: to test the systems, not to make money.`,
  url: "https://claude.ai/artifact/VSQymBFJQznrFhw5W3Gu7Q",
  link: "Read the plan for the rules tested",
} as const;

export const words = (code: string) => code.replace(/_/g, " ");

/** Why a trade closed (trade.exit_reason). */
export const EXIT_TEXT: Record<string, string> = {
  stop: "stop hit", target: "target reached", trail: "trailing stop", time: "closed at the end of the day",
  moc: "sold at the close", manual: "closed by you", daily_stop: "daily loss stop: the day trades sold",
  run_drawdown: "run loss limit: everything sold", carried_over: "closed: left over from an earlier day",
  watchdog: "closed by the watchdog", deadman: "closed by the dead-man check",
};
export const exitText = (code: string | null | undefined) => (code ? EXIT_TEXT[code] ?? words(code) : "open");

/** Commands waiting for the engine (kb_command kinds). */
export const COMMAND_TEXT: Record<string, string> = {
  pause: "pause new trades", resume: "resume new trades", flatten_and_stop: "sell everything and stop", set_level: "change the level",
  new_run: "start a new run", accept_reconcile: "accept the differences between the books and the broker",
};
export const commandText = (code: string) => COMMAND_TEXT[code] ?? words(code);

/** The agent room's and the news triage's cause codes. */
export const CAUSE_TEXT: Record<string, string> = {
  company_news: "company news", sector: "sector move", macro: "macro", noise: "no identifiable cause (noise)", unknown: "unknown",
};
export const causeText = (code: string | null | undefined) => (code ? CAUSE_TEXT[code] ?? words(code) : "—");
