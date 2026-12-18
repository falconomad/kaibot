// B7-2 (#1619): "What it would pick today" shows stocks only: symbols, names and ranks, never a figure about returns.
import { describe, expect, it } from "vitest";
import { previewError, previewFrom, previewRule } from "./rulePreview";
import { DEFAULT_FIELDS } from "./rules";

describe("B7-2 (#1619): the preview's answer", () => {
  it("is 'off' while the function is not in the database", () => {
    expect(previewFrom(null)).toEqual({ kind: "off" });
  });
  it("keeps symbols, names and ranks only, in rank order, and drops anything else the answer carries", () => {
    const p = previewFrom({ as_of: "2026-12-16", universe_size: 493, note: "Market filter today: buying.",
      picks: [{ symbol: "cost", name: "Costco", rank: 2, ret_12m: 31.2 }, { symbol: "AAPL", name: "Apple", rank: 1, score: 0.9 },
        { symbol: "AAPL", rank: 3 }, { symbol: "<b>", rank: 4 }, { name: "no symbol" }], total_return: 12.5 });
    expect(p).toEqual({ kind: "ok", asOf: "2026-12-16", universeSize: 493, note: "Market filter today: buying.", filterToday: null,
      picks: [{ symbol: "AAPL", name: "Apple", rank: 1 }, { symbol: "COST", name: "Costco", rank: 2 }] });
    expect(JSON.stringify(p)).not.toMatch(/ret_12m|score|total_return|31\.2|12\.5/);
  });
  it("reads the server's {code, message} and a thrown error as words", () => {
    expect(previewFrom({ code: "list_missing", message: "The list no longer exists." })).toEqual({ kind: "error", text: "The list no longer exists." });
    expect(previewError(Object.assign(new Error("permission denied"), { code: "42501" }))).toEqual({ kind: "error", text: "permission denied" });
    expect(previewError(Object.assign(new Error("the 60 previews of today are used"), { code: "KB429", hint: "more from midnight New York time (2026-12-18)" })))
      .toEqual({ kind: "error", text: "the 60 previews of today are used; more from midnight New York time (2026-12-18)" });
  });
  it("reads 0086's market filter and its empty answer before the first snapshot", () => {
    const on = previewFrom({ as_of: "2026-12-16", picks: [{ symbol: "KO", name: "Coca-Cola", rank: 1 }], universe_size: 490, note: "n",
      market_filter: { chosen: true, today: "staying_out" } });
    expect(on.kind === "ok" && on.filterToday).toBe("staying_out");
    const none = previewFrom({ as_of: null, picks: [], universe_size: 0, market_filter: { chosen: false, today: null },
      note: "No ranking yet: the daily snapshot is written each evening after the data fetch." });
    expect(none).toMatchObject({ kind: "ok", asOf: null, picks: [], universeSize: null, filterToday: null });
  });
  it("asks only with the five fields, and only once the rule can pick", () => {
    expect(previewRule(DEFAULT_FIELDS)).toBeNull();
    expect(previewRule({ ...DEFAULT_FIELDS, signals: ["calm"], universe: "list", list: "AI", listId: null })).toBeNull();
    const w = previewRule({ ...DEFAULT_FIELDS, signals: ["calm"] })!;
    expect(Object.keys(w).sort()).toEqual(["cadence", "filter", "holds", "signals", "universe"]);
  });
});
