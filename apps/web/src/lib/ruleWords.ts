// The sentences of the Rules screens that say what a choice means, what locking costs and what does not run yet. One copy for
// the web and the native app (decision 29): a screen imports them, it never writes its own.
import { NAME } from "../brand/brand";
import { type Budget } from "./rules";
export const LOCK = {
  title: "Lock this rule and test it?", plan: "The written test plan, as it will be locked", agree: "What you agree to",
  judged: `${NAME} judges the result after costs against the same amount in SPY, on ten years of past prices. The last part of those years is kept unseen.`,
  tick1: "After the test this rule cannot be edited. A changed rule is a new rule and a new test.",
  tick2: (b: Budget | null, ideasTested: number | null) => `This uses 1 of my ${b?.limit ?? 3} tests this month${b ? ` (${b.left} left)` : ""}. ${ideasTested !== null ? `It is your idea number ${ideasTested + 1}. Each` : "Each"} idea tested makes the bar for “more than luck” a little higher for all my ideas.`,
  hold: "Hold to lock", holding: "Keep holding", busy: "Locking…", holdLabel: "Hold to lock and run the test", without: "Lock without holding", keep: "Keep as draft", tickBoth: "Tick both to lock.",
  noStorage: "Locking needs the rule storage, which is not ready yet. Nothing was used; your draft is kept.",
  refused: (why: string) => `Not locked: ${why}. Nothing was used.`,
  done: "Locked. Its test is next.", doneNote: (b: Budget | null | undefined) => `The rule and its written test plan are kept as they are.${b ? ` Tests left this month: ${b.left} of ${b.limit}.` : ""}`,
  follow: "Follow its test", back: "Back to Rules",
  already: "It was already locked: your first press went through and used 1 test. Nothing more was used.",
};

export const EXPERIMENT = {
  weeksMin: 5, weeksMax: 26, weeksStart: 13,
  off: `Paper experiments are not switched on yet. Starting one records your request; nothing runs it, no order list comes and nothing is traded until that part of ${NAME} exists. You can cancel the request on the rule's page.`,
  about: "A labelled paper experiment: paper money only, with an end date. It never trades real money.",
  confirm: (n: number) => `I confirm each of the first ${n} weekly order lists before they are sent.`,
  requested: `Your request is recorded, but nothing in ${NAME} runs a paper experiment yet. No order list will come and nothing is traded until that part is switched on; ${NAME} will say so here.`,
};
export const LISTS_INTRO = `A list or a theme picks which stocks a rule may buy. Nothing trades from a list: a rule that picks from it must first pass its test, and ${NAME} buys only after you confirm.`;
export const THEMES_INTRO = "Tap one to see its stocks. Pick one or more and save them as your own list.";
export const FILTERS_ON = "Every ticker must be tradable at the broker, trade enough each day, have a tight spread, cost $5 or more and have enough history. These cannot be switched off.";
export const LIST_EDIT_NOTE = "A change here reaches a draft; a frozen rule keeps the list it was tested with.";
