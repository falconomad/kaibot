// R9 "Describe an idea" (#1457): the drafter's answer is used only when it is a rule card inside the grammar.
import { describe, expect, it } from "vitest";
import { DEFAULT_FIELDS } from "./rules";
import { IDEA_EXAMPLES, IDEA_MAX, NOT_A_CARD, applyDraft, changeText, draftError, draftFrom, isDraft, keyOfEdit, refusalWords } from "./ruleDraft";

const card = {
  name: "Steady risers", universe: { kind: "sp500" }, signals: ["trend_90"], holds: { top: 20, keep_until_rank: 40 },
  cadence: { every: "month" }, filter: "index_trend", why: "Steady risers keep rising for a while.",
};
const answer = (draft: unknown, extra: Record<string, unknown> = {}) => ({ draft, suggested: Object.keys(draft as object ?? {}), refused: null, logged_id: 17, ...extra });

describe("draftFrom", () => {
  it("reads a full card, marks every filled field suggested and keeps the log row", () => {
    const a = draftFrom(answer(card), "  buy steady risers monthly  ");
    expect(a.kind).toBe("draft");
    if (a.kind !== "draft") return;
    expect(a.draft.fields).toMatchObject({ universe: "sp500", signals: ["trend_90"], enterN: 20, stayM: 40, cadence: "monthly", filter: "index_trend" });
    expect(a.draft.name).toBe("Steady risers");
    expect(a.draft.suggested).toEqual(["name", "universe", "signals", "holds", "cadence", "filter", "why"]);
    expect(a.draft.loggedId).toBe("17");
    expect(a.draft.text).toBe("buy steady risers monthly");
  });
  it("a partial draft fills only what it has; the rest stays as the builder had it", () => {
    const a = draftFrom(answer({ signals: ["calm"], cadence: { every: "week", day: "fri" } }), "calm ones, fridays");
    if (a.kind !== "draft") throw new Error(a.kind);
    const f = applyDraft({ ...DEFAULT_FIELDS, enterN: 10, stayM: 12 }, a.draft);
    expect(f).toMatchObject({ signals: ["calm"], cadence: "weekly", weekday: 5, enterN: 10, stayM: 12, filter: "none" });
    expect(a.draft.suggested).toEqual(["signals", "cadence"]);
  });
  it("refuses the whole answer when any key is not a field of the card (no price, size, stop or exit)", () => {
    for (const bad of [
      { ...card, stop: 0.08 }, { ...card, size: 0.1 }, { ...card, price: 120 }, { ...card, exit: "trail" },
      { ...card, holds: { top: 20, keep_until_rank: 40, size_pct: 5 } }, { ...card, cadence: { every: "week", day: "tue", at: "09:31" } },
      { ...card, universe: { kind: "sp500", max_price: 50 } },
    ]) expect(draftFrom(answer(bad), "x").kind).toBe("invalid");
  });
  it("refuses values outside the grammar", () => {
    for (const bad of [
      { signals: [] }, { signals: ["a", "b", "c"] }, { signals: ["not_on_menu"] }, { signals: ["calm", "calm"] },
      { holds: { top: 3, keep_until_rank: 10 } }, { holds: { top: 20, keep_until_rank: 10 } }, { holds: { top: 20, keep_until_rank: 500 } },
      { holds: { top: 20.5, keep_until_rank: 40 } }, { cadence: { every: "day" } }, { cadence: { every: "week", day: "sat" } },
      { cadence: { every: "month", day: "mon" } }, { filter: "vix" }, { name: "" }, { name: "x".repeat(41) }, { why: "y".repeat(281) },
      { universe: { kind: "list", list_id: 99 } }, { universe: { kind: "nasdaq" } },
    ]) expect(draftFrom(answer(bad), "x").kind, JSON.stringify(bad)).toBe("invalid");
  });
  it("a list is taken only when it is one of the owner's lists", () => {
    const a = draftFrom(answer({ universe: { kind: "list", list_id: 4 } }), "my chips", [{ id: 4, name: "Chips" }]);
    expect(a.kind === "draft" && a.draft.fields).toMatchObject({ universe: "list", list: "Chips", listId: 4 });
  });
  it("the drafter's sentence wins over a draft, and is said as one sentence naming what is missing", () => {
    const a = draftFrom({ draft: null, suggested: [], refused: "That needs something kaibo does not have: options prices", logged_id: 3 }, "sell puts");
    expect(a).toEqual({ kind: "refused", text: "That needs something kaibo does not have: options prices" });
    expect(refusalWords("That needs something kaibo does not have: options prices")).toBe("That needs something kaibo does not have: options prices.");
    expect(refusalWords("Earnings call transcripts.")).toBe("That needs something kaibo does not have: earnings call transcripts.");
  });
  it("an empty or malformed answer fills nothing", () => {
    expect(draftFrom(null, "x").kind).toBe("invalid");
    expect(draftFrom({ draft: {}, suggested: [], refused: null }, "x").kind).toBe("invalid");
    expect(draftFrom({ draft: [], refused: null }, "x").kind).toBe("invalid");
    expect(NOT_A_CARD).toMatch(/nothing was filled/);
  });
  it("only keys the drafter filled are marked, even if it lists more", () => {
    const a = draftFrom(answer({ filter: "none" }, { suggested: ["filter", "holds", "stop"] }), "x");
    expect(a.kind === "draft" && a.draft.suggested).toEqual(["filter"]);
  });
});

describe("the builder's side", () => {
  it("an edit names the field that loses its tag", () => {
    expect(keyOfEdit(DEFAULT_FIELDS, { ...DEFAULT_FIELDS, enterN: 10 })).toEqual(["holds"]);
    expect(keyOfEdit(DEFAULT_FIELDS, { ...DEFAULT_FIELDS, weekday: 4, filter: "index_trend" })).toEqual(["cadence", "filter"]);
    expect(keyOfEdit(DEFAULT_FIELDS, DEFAULT_FIELDS)).toEqual([]);
  });
  it("a draft handed over in the address's state is checked before use", () => {
    const a = draftFrom(answer(card), "x");
    expect(a.kind === "draft" && isDraft(a.draft)).toBe(true);
    expect(isDraft({ fields: {}, suggested: ["stop"], text: "x", name: null, why: null, loggedId: null })).toBe(false);
    expect(isDraft("nope")).toBe(false);
  });
});

describe("draftError (the Edge Function's {code, message, hint})", () => {
  it("KB429 names the cap and shows its hint", () => {
    expect(draftError({ code: "KB429", message: "the drafter's 20 drafts for today are used", hint: "again tomorrow (New York time)" }))
      .toBe("The drafter's 20 drafts for today are used. Try again tomorrow (New York time), or fill in the five fields yourself");
    expect(draftError({ code: "KB429", message: "the $150 AI allowance is used", hint: "it does not reset; the owner decides on more credit" }))
      .toBe("The $150 AI allowance is used. It does not reset; the owner decides on more credit, or fill in the five fields yourself");
    expect(draftError({ code: "KB429" })).toBe("The drafter has used its allowance for now. Try again later, or fill in the five fields yourself");
  });
  it("KB503, 42501 and 22023 in words", () => {
    expect(draftError({ code: "KB503", message: "anything" })).toBe("the drafter could not answer just now");
    expect(draftError({ code: "42501", message: "not authorised" })).toBe("Only the owner can use the drafter");
    expect(draftError({ code: "22023", message: "the text is empty" })).toBe("The description was not taken: the text is empty");
  });
  it("anything else: its message", () => {
    expect(draftError({ code: "fetch", message: "the drafter could not be reached" })).toBe("the drafter could not be reached");
  });
});

describe("C7-9 (#1617): examples to tap and the follow-up", () => {
  it("has 4 to 5 examples, each short and with no price, size, stop, exit or figure", () => {
    expect(IDEA_EXAMPLES.length).toBeGreaterThanOrEqual(4);
    expect(IDEA_EXAMPLES.length).toBeLessThanOrEqual(5);
    for (const e of IDEA_EXAMPLES) {
      expect(e.length).toBeLessThan(80);
      expect(e).not.toMatch(/%|\$|price|size|stop|exit|return|profit|loss/i);
    }
  });
  it("sends the card in words, then the change; never longer than the box takes", () => {
    const f = { ...DEFAULT_FIELDS, signals: ["mom_12_1", "calm"] };
    const t = changeText(f, "  make it   monthly ");
    expect(t).toMatch(/^The rule now: Each week after Tuesday's close, from the S&P 500, hold the 30 stocks/);
    expect(t.endsWith(" Change: make it monthly")).toBe(true);
    const long = changeText({ ...f, universe: "list", list: "x".repeat(40) }, "y".repeat(160));
    expect(long.length).toBeLessThanOrEqual(IDEA_MAX);
    expect(long.endsWith(`Change: ${"y".repeat(160)}`)).toBe(true);
  });
});
