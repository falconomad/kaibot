// The sentences of the Rules screens that say what a choice means, what locking costs and what does not run yet. One copy for
// the web and the native app (decision 29): a screen imports them, it never writes its own.
import { NAME } from "../brand/brand";
import { KEEP_FACTOR, TWO_SIGNALS, holdsWords, type Budget, type Group, type RuleFields } from "./rules";

export const STEPS = ["Picks from", "Looks for", "Holds", "Decides", "Stays out when", "Why, and your rule in words"] as const;
export const FIELD_HINTS = {
  from: "Which stocks the rule may buy. Nothing is bought until the rule passes its test and you confirm it.",
  look: `Choose one or two. ${TWO_SIGNALS}`,
  hold: "How many stocks it buys, and how long it keeps one.",
  when: "When the rule looks again.",
  out: "A market filter for new buys.",
  why: "One line, in your words. It goes into the written test plan as the idea being tested; nothing reads it to set the rule.",
};
export const PICK_CHOICES = [
  { value: "sp500", title: "The S&P 500", line: "About 500 large US companies." },
  { value: "theme", title: "A theme", line: "Start from stocks grouped by theme; saved as one of your lists." },
  { value: "list", title: "One of my lists", line: "Every ticker must pass the ticker check. A list needs at least as many stocks as the rule holds (5 to 30)." },
] as const;
export const FILTER_CHOICES = [
  { value: "index_trend", title: "When the S&P 500 is below its long average", line: "Below its 200-day average it buys nothing new and keeps what it holds." },
  { value: "none", title: "Never", line: "It always picks, whatever the market does." },
] as const;
export const HAND_PICKED = "A rule on a hand-picked list is exploratory only: its test shows what happened, but it cannot pass.";
/** Under "Looks for": what is still possible with `n` chosen. */
export const signalsLeft = (n: number, max: number) => (n >= max ? "Two at most: remove one first to choose another." : n === 1 ? "You can add one more." : "");
export const neverSells = (size: number, m: number) => `Your list has ${size} stocks, so a line at rank ${m} never sells one.`;
export const holdsNote = (f: RuleFields) => `Every decision day ${NAME} ranks the stocks from best (1) down. It buys ${holdsWords(f).replace(/^up to \d+ stocks: it buys /, "")}.`
  + ` A new rule starts its sell line at ${KEEP_FACTOR} times the number it buys, so a small slip in the ranking does not sell a stock at once.`;
export const MONTH_LOCKED = `After the close of the first trading day of each month. ${NAME} sets this day.`;
export const ORDERS_LOCKED = `Orders always go out near the close of the next session. ${NAME} sets this.`;
export const SLIP_START = "It buys the bright places and keeps a stock while it stays in the tinted ones. Watch one slip.";
export const MARKET_KEY = "Each dot is a decision day. Filled: it may buy. Hollow: no new buys.";
export const IDEA_FIRST = `Describe the idea in a sentence. ${NAME} fills in the five fields for you to check and change; it never sets a price, an amount, a stop or an exit.`;
export const fromExample = (suggested: boolean) => `${suggested ? "Each field marked suggested came from it: change any of them. " : ""}Write your own reason under “Why should this work?”. Testing it uses one of your tests, like any rule.`;
export const draftedNote = (suggested: boolean) => `${suggested ? "Each field marked suggested came from your description: check it, and change it if it is not what you meant. " : "You have changed every suggested field. "}The written test plan says the idea helper was used. Nothing is tested until you lock the rule.`;
export const DISCARD_NOTE = "leaves your drafts. A draft has used no test, so nothing is lost but the draft.";

/** What locking means (the "i" beside the tests left), three paragraphs. */
export const LOCK_MEANS = [
  "Locking writes your rule and its test plan down so they cannot change afterwards. A test is fair only if the rule was fixed before anyone saw how it did.",
  `Then ${NAME} tests it on ten years of past prices, after costs, against the same amount in SPY (an S&P 500 fund). The last part of those years is kept unseen, for one final check.`,
  "Each lock uses one of your tests for the month. Each idea you test makes the bar for \"more than luck\" a little higher: with many tries, one of them looks good by chance.",
];
export const HOLD_MS = 900;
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
/** The four stages of a waiting rule's road, opened. */
export const ROAD_DETAIL = [
  "The rule was free to change until you locked it.",
  `The rule and its written test plan cannot change now. ${NAME} tests the waiting rules once each weekday, up to 3 a day.`,
  "The result says in words whether, after costs, it beat the same amount in SPY by more than luck would explain.",
  "Only a rule that passed can go on as a paper experiment. Nothing runs paper experiments yet; a request is kept.",
];
export const STAGE_WORD = { done: "done", now: "now", next: "later", closed: "closed" } as const;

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

// the library
export const NO_STORAGE = "Rule storage is not ready yet. Drafts are kept on this device only, and no test can start until it is.";
export const COUNT_AGAIN = "The count starts again on the 1st of each month.";
export const EMPTY_GROUP: Record<Group, string> = {
  live: "", experiments: "",
  tested: "No tested rules yet. A rule is tested once you lock it.",
  drafts: "No drafts yet. A draft costs nothing until you test it.",
  retired: "",
};
export const DELETE_ASK = (name: string) => `Delete “${name}”? It was never tested, so no test is given back or used.`;
export const TEMPLATES_NOTE = "Each example only fills in the five fields: no example has been tested for you, and testing one uses one of your tests, like any rule.";
