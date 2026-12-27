// R9 "Describe an idea" (#1457): the drafter's answer is used only when it is a rule card inside the grammar.
import { describe, expect, it } from "vitest";
import { draftError, draftFrom, refusalWords } from "./ruleDraft";

const card = {
  name: "Steady risers", universe: { kind: "sp500" }, signals: ["trend_90"], holds: { top: 20, keep_until_rank: 40 },
  cadence: { every: "month" }, filter: "index_trend", why: "Steady risers keep rising for a while.",
};
const answer = (draft: unknown, extra: Record<string, unknown> = {}) => ({ draft, suggested: Object.keys(draft as object ?? {}), refused: null, logged_id: 17, ...extra });

describe("draftFrom", () => {
  it("a partial draft fills only what it has", () => {
    const a = draftFrom(answer({ signals: ["calm"], cadence: { every: "week", day: "fri" } }), "calm ones, fridays");
    if (a.kind !== "draft") throw new Error(a.kind);
    expect(a.draft.suggested).toEqual(["signals", "cadence"]);
  });
  it("an empty or malformed answer fills nothing", () => {
    expect(draftFrom(null, "x").kind).toBe("invalid");
    expect(draftFrom({ draft: {}, suggested: [], refused: null }, "x").kind).toBe("invalid");
    expect(draftFrom({ draft: [], refused: null }, "x").kind).toBe("invalid");
  });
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
    expect(refusalWords("That needs something kaibo does not have: options prices")).toBe("This cannot be filled in from a sentence: options prices. If the 12 steps have it, set it there: start from an empty rule. Or leave it out of the sentence.");
    expect(refusalWords("Earnings call transcripts.")).toMatch(/^This cannot be filled in from a sentence: earnings call transcripts\. /);
    expect(refusalWords("That needs something kaibo does not have: VIX data")).toContain("sentence: VIX data. ");
  });
  it("only keys the drafter filled are marked, even if it lists more", () => {
    const a = draftFrom(answer({ filter: "none" }, { suggested: ["filter", "holds", "stop"] }), "x");
    expect(a.kind === "draft" && a.draft.suggested).toEqual(["filter"]);
  });
});


describe("draftError (the Edge Function's {code, message, hint})", () => {
  it("KB429 names the cap and shows its hint", () => {
    expect(draftError({ code: "KB429", message: "the drafter's 20 drafts for today are used", hint: "again tomorrow (New York time)" }))
      .toBe("The drafter's 20 drafts for today are used. Try again tomorrow (New York time), or fill in the steps yourself");
    expect(draftError({ code: "KB429", message: "the $150 AI allowance is used", hint: "it does not reset; the owner decides on more credit" }))
      .toBe("The $150 AI allowance is used. It does not reset; the owner decides on more credit, or fill in the steps yourself");
    expect(draftError({ code: "KB429" })).toBe("The drafter has used its allowance for now. Try again later, or fill in the steps yourself");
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

