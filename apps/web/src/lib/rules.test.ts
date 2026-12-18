// Decision 25, the rule-card builder (#1341 #1342): the grammar stays the grammar, the words say what the rule does,
// nothing blocks or unblocks a freeze by accident, and a result screen never shows a figure the server did not send.
import { describe, expect, it } from "vitest";
import {
  DEFAULT_FIELDS, ENTER_MAX, ENTER_MIN, LIST_MIN, STAY_MAX, fitToList, holdsMax, listFit, groupOfRule, whyNoExperiment, autoName, budgetFrom, budgetLine, factsLine, fieldsFrom, freezeBlocker,
  addMonths, experimentRefusal, expectedBy, noteLine, lockedRows, mayExperiment, nextMonday, nextMonth, normalise, ordersFrom, readBack, ruleFrom, sentence, sentenceParts, stateLine, tiles, toggleSignal,
  toWire, usedByLine, verdict, withEnter, withStay, type RuleFields,
} from "./rules";

const f = (o: Partial<RuleFields> = {}): RuleFields => ({ ...DEFAULT_FIELDS, signals: ["mom_12_1"], ...o });
const budget = { limit: 3, used: 1, left: 2, resetsOn: "2027-01-01" };
const okList = { name: "AI", accepted: 24, refused: [], checking: 0 };

describe("the grammar (decision 25 section 2 point 1)", () => {
  it("has five fields and none for price, size, stop or exit", () => {
    expect(Object.keys(DEFAULT_FIELDS).sort()).toEqual(["cadence", "enterN", "filter", "list", "listId", "signals", "stayM", "universe", "weekday"]);
    expect(Object.keys(DEFAULT_FIELDS).join()).not.toMatch(/price|size|stop|exit|qty|weight/i);
  });
  it("keeps N in 5..30 and M in N..100 (0073's menu), whatever is stored", () => {
    const x = normalise({ enterN: 3, stayM: 1 });
    expect([x.enterN, x.stayM]).toEqual([ENTER_MIN, ENTER_MIN]);
    expect(normalise({ enterN: 99, stayM: 999 })).toMatchObject({ enterN: ENTER_MAX, stayM: STAY_MAX });
    expect(withEnter(f({ enterN: 20, stayM: 22 }), 25).stayM).toBe(25);
    expect(withStay(f({ enterN: 30 }), 10).stayM).toBe(30);
  });
  it("allows one or two signals from the menu; a third changes nothing (B7-7); unknown ones are dropped", () => {
    expect(toggleSignal(["mom_12_1", "calm"], "near_high")).toEqual(["mom_12_1", "calm"]);
    expect(toggleSignal(["mom_12_1", "calm"], "calm")).toEqual(["mom_12_1"]);
    expect(toggleSignal(["mom_12_1"], "mom_12_1")).toEqual([]);
    expect(normalise({ signals: ["calm", "calm", "rsi" as never, "mom_12_1", "above_avg_100"] }).signals).toEqual(["calm", "mom_12_1"]);
  });
  it("reads the storage's snake_case fields", () => {
    expect(fieldsFrom({ universe: "list", list_name: "AI", signals: ["calm"], enter_n: 20, stay_m: 40, cadence: "monthly", weekday: 4, market_filter: "index_trend" }))
      .toEqual({ universe: "list", list: "AI", listId: null, signals: ["calm"], enterN: 20, stayM: 40, cadence: "monthly", weekday: 4, filter: "index_trend" });
  });
});

describe("migration 0073's shapes (#1341)", () => {
  const rule = { id: 7, name: "Calm momentum", state: "draft", plan_sha256: "a".repeat(64), can_freeze: false,
    blocked_by: [{ code: "why_missing" }, { code: "tickers_not_accepted", symbols: ["ZZZ"] }],
    fields: { universe: { kind: "list", list_id: 3, list_name: "Five" }, signals: ["mom_12_1", "calm"], holds: { top: 10, keep_until_rank: 20 },
      cadence: { every: "week", day: "wed" }, filter: "index_trend", why: "Calm leaders." },
    readback: [{ key: "picks_from", label: "Picks from", text: "the list Five" }] };
  it("reads the nested fields, the plan hash and what blocks a freeze", () => {
    const r = ruleFrom(rule)!;
    expect(r.fields).toEqual({ universe: "list", list: "Five", listId: 3, signals: ["mom_12_1", "calm"], enterN: 10, stayM: 20, cadence: "weekly", weekday: 3, filter: "index_trend" });
    expect([r.id, r.why, r.planSha?.length, r.canFreeze]).toEqual(["7", "Calm leaders.", 64, false]);
    expect(r.blockedBy).toEqual(["Write one line on why this should work.", "Not accepted by the ticker check: ZZZ. Remove them in Stock lists first."]);
    expect(r.readback).toEqual([{ label: "Picks from", text: "the list Five" }]);
  });
  it("writes exactly the keys kb_rule_save takes, none about size, stops, exits or prices", () => {
    const w = toWire("Calm", ruleFrom(rule)!.fields, " x ");
    expect(Object.keys(w).sort()).toEqual(["cadence", "filter", "holds", "name", "signals", "universe", "why"]);
    expect(w).toMatchObject({ universe: { kind: "list", list_id: 3 }, holds: { top: 10, keep_until_rank: 20 }, cadence: { every: "week", day: "wed" }, why: "x" });
    expect(JSON.stringify(w)).not.toMatch(/size|stop|exit|price/);
    expect(toWire("m", f({ cadence: "monthly" }), "").cadence).toEqual({ every: "month" });
  });
  it("maps frozen / testing / tested and the request's state; a tested rule without a result gets no verdict", () => {
    const st = (state: string, test?: unknown, result?: unknown) => ruleFrom({ ...rule, state, test, result })!.state;
    expect(st("frozen", { state: "queued", idea_no: 1 })).toBe("queued");
    expect(st("frozen", { state: "running" })).toBe("testing");
    expect(st("frozen", { state: "could_not_run" })).toBe("could_not_run");
    expect(st("tested", { state: "done" })).toBe("tested");
    expect(st("tested", { state: "done" }, { verdict: "did_not_pass" })).toBe("did_not_pass");
    expect(ruleFrom({ ...rule, state: "frozen", test: { state: "queued", idea_no: 4 } })!.ideaNo).toBe(4);
  });
  it("reads kb_rule_result's wrapper and #1392's planned result names", () => {
    const r = ruleFrom({ rule: { ...rule, state: "tested" }, plan_text: null, prereg_text: "# plan", result_note: null,
      result: { verdict: "passed", after_costs_vs_spy: 2.5, doubled_costs_vs_spy: 1.2, luck_range: [0.4, 4.6], power_line: { could_detect_pts: 2, shows_pts: 2.5 },
        exposure_pct: 81, holdout: { kept_unseen_from: "2025-06-01", final_check_used: false }, idea_no_programme: 31, chart: [{ date: "2020-01-02", rule: 100, spy_same_exposure: 100 }] } })!;
    expect(r.state).toBe("passed");
    expect(r.preregText).toBe("# plan");
    expect(tiles(r.result).map((t) => t.value)).toEqual(["+2.5% a year", "+1.2% a year", "unlikely", "above 2.0% a year"]);
    expect(r.result?.series).toEqual([{ d: "2020-01-02", rule: 100, spy: 100 }]);
  });
});

describe("your rule in words", () => {
  it("uses the Rule page's five labels and says what each field does", () => {
    const w = readBack(f({ signals: ["mom_12_1", "calm"], filter: "index_trend", weekday: 5 }));
    expect(w.map((l) => l.label)).toEqual(["Picks from", "Looks for", "Holds", "Decides", "Stays out when"]);
    // B7-7: two signals count equally (strategies/user_rule.py; 0073's read-back says the same), never "also pass"
    expect(w[1].text).toContain("and the calmest (the smallest daily swings) (each stock gets one rank per signal; the two ranks count equally)");
    expect(w[1].text).not.toMatch(/also/);
    expect(w[2].text).toBe("up to 30 stocks: it buys from the 30 best-ranked. It keeps a stock it holds while the stock stays in the top 60, and sells it once it drops below");
    expect(w[3].text).toContain("after Friday's close");
    expect(w[3].text).toContain("(Monday)");
    expect(w[4].text).toContain("below its 200-day average");
  });
  it("has no number about the future (no return, no trade count)", () => {
    const all = readBack(f()).map((l) => l.text).join(" ") + sentence(f());
    expect(all).not.toMatch(/return|a year|trades a|per month|%/);
  });
  it("C7-3 (#1612): the sentence comes in parts, each phrase tied to its builder step", () => {
    const two = f({ signals: ["mom_12_1", "calm"], filter: "index_trend", weekday: 5 });
    expect(sentence(two)).toBe("Each week after Friday's close, from the S&P 500, hold the 30 stocks with the strongest 12-month trend (skipping the last month)"
      + " and the calmest (the smallest daily swings), the two counted equally; keep each while it stays in the top 60. It buys nothing new while the S&P 500 is below its 200-day average.");
    const steps = sentenceParts(two).filter((p) => p.step !== null).map((p) => [p.step, p.text.slice(0, 12)]);
    expect(steps).toEqual([[3, "Each week af"], [0, "from the S&P"], [2, "the 30 stock"], [1, "with the str"], [2, "keep each wh"], [4, "It buys noth"]]);
    expect(sentenceParts(f({ signals: [] })).some((p) => p.step === 1)).toBe(false);
    expect(sentence(f({ signals: [], cadence: "monthly" }))).toBe("Each month after its first session, from the S&P 500, hold the 30 stocks; keep each while it stays in the top 60. No market filter.");
  });
  it("names a rule nobody named", () => {
    expect(autoName(f())).toBe("12-month trend, weekly");
    expect(autoName(f({ signals: [], cadence: "monthly" }))).toBe("New rule, monthly");
  });
  it("the locked panel comes from the level", () => {
    const rows = lockedRows("conservative");
    expect(rows.map((r) => r.label)).toContain("The stop line");
    expect(rows.find((r) => r.label === "Invested share")?.value).toBe("up to 30% of the pot in stocks");
  });
});

describe("what blocks Freeze and test", () => {
  it("a missing signal, a missing why, no storage, a used-up budget", () => {
    expect(freezeBlocker(f({ signals: [] }), "x", null, budget, true)).toMatch(/looks for/);
    expect(freezeBlocker(f(), "  ", null, budget, true)).toMatch(/why/);
    expect(freezeBlocker(f(), "x", null, budget, false)).toMatch(/not ready yet/);
    expect(freezeBlocker(f(), "x", null, { ...budget, left: 0 }, true)).toBe("No tests left this month. Next test available on Fri 1 Jan 2027.");
    expect(freezeBlocker(f(), "x", null, budget, true)).toBeNull();
    // X7-1 (#1671): a why or name the frozen plan would misread is refused before a test is spent
    expect(freezeBlocker(f(), "Momentum >> value", null, budget, true)).toBe("“Why should this work?” must be without << or >>.");
    expect(freezeBlocker(f(), "ok", null, budget, true, "## Forged")).toMatch(/^The name must be not starting with #/);
  });
  it("a list with a refused ticker, one still checking, or fewer than 20 accepted", () => {
    const L = f({ universe: "list", list: "AI", enterN: 20, stayM: 40 });
    expect(freezeBlocker(L, "x", { ...okList, refused: ["FSLY"] }, budget, true)).toMatch(/refused ticker \(FSLY\)/);
    expect(freezeBlocker(L, "x", { ...okList, checking: 2 }, budget, true)).toMatch(/Checking 2 tickers/);
    expect(freezeBlocker(L, "x", { ...okList, accepted: LIST_MIN - 1 }, budget, true)).toMatch(/A rule holds at least 5, so its list needs at least 5/);
    // B7-4 (#1621): the server's rule, said before the end: a list needs at least as many stocks as the rule holds
    expect(freezeBlocker({ ...L, enterN: 30 }, "x", okList, budget, true))
      .toBe("“AI” has 24 accepted stocks and the rule holds 30. A list needs at least as many stocks as the rule holds: hold 24 or fewer, or add stocks.");
    expect(freezeBlocker({ ...L, enterN: 24 }, "x", okList, budget, true)).toBeNull();
    expect(freezeBlocker(L, "x", okList, budget, true)).toBeNull();
    expect(freezeBlocker(f({ universe: "list", list: null }), "x", null, budget, true)).toMatch(/Choose one of your lists/);
  });
  it("C7-13 (#1676): says which rules pick from a list", () => {
    const r = (id: string, name: string, state: string, list: string | null) =>
      ruleFrom({ id, name, state, fields: { universe: list ? { kind: "list", list_id: 1, list_name: list } : { kind: "sp500" }, signals: ["calm"],
        holds: { top: 10, keep_until_rank: 20 }, cadence: { every: "month" }, filter: "none" } })!;
    const rules = [r("1", "Calm AI", "draft", "AI"), r("2", "Old", "retired", "AI"), r("3", "Tested AI", "tested", "AI"), r("4", "Index", "draft", null)];
    expect(usedByLine(rules, "AI")).toBe("Used by: Calm AI (draft), Tested AI (frozen, keeps its own copy)");
    expect(usedByLine(rules, "Other")).toBeNull();
  });
  it("the budget line never invents a count", () => {
    expect(budgetLine(null)).toBe("Tests left this month: not available yet (3 a month)");
    expect(budgetLine(budgetFrom({ limit: 3, used: 1 }))).toBe("Tests left this month: 2 of 3 · new count on the 1st");
    // C7-12 (#1676): always says when the count starts again
    expect(budgetLine(budgetFrom({ limit: 3, used: 1, resets_on: "2027-01-01" }))).toMatch(/^Tests left this month: 2 of 3 · new count on Fri 1 Jan( 2027)?$/);
    expect(budgetFrom({ limit: 3 })).toBeNull();
    expect(nextMonth(new Date("2026-12-12T20:00:00Z"))).toBe("2027-01-01");
  });
});

describe("results (R6): words first, four tiles, nothing invented", () => {
  const raw = { id: 7, name: "Quality dip", state: "did_not_pass", idea_no: 5, fields: { signals: ["calm"] },
    result: { tested_on: "2027-03-03", after_costs: 1.1, double_costs: 0.2, luck_lo: -2, luck_hi: 4.1, detectable: 3, deepest_fall: 18, spy_deepest_fall: 24, invested_avg: 82, trades_week: 6 } };
  it("did not pass, ahead but within luck", () => {
    const r = ruleFrom(raw)!;
    expect(verdict(r)).toEqual({ head: "Did not pass.", body: "After costs it was ahead of the same amount in SPY, but not by more than luck would explain." });
    const t = tiles(r.result);
    expect(t).toHaveLength(4);
    expect(t.map((x) => x.value)).toEqual(["+1.1% a year", "+0.2% a year", "yes", "above 3.0% a year"]);
    expect(factsLine(r.result)).toBe("Deepest fall 18% (SPY 24%) · invested on average 82% · about 6 trades a week");
    expect(stateLine(r)).toBe("Did not pass (Wed 3 Mar 2027) · idea 5 of yours");
  });
  it("a figure the server did not send is a dash with 'not available yet'", () => {
    const t = tiles(ruleFrom({ ...raw, result: { tested_on: "2027-03-03" } })!.result);
    expect(t.every((x) => x.value === "—" && x.note === "not available yet")).toBe(true);
    expect(tiles(null)).toHaveLength(4);
  });
  it("queued says when tests start; could not run says what is missing", () => {
    // B7-5 / W6-28: no fixed date; the next weekday after the lock (New York date); no promise of a notification
    const q = ruleFrom({ ...raw, state: "queued", frozen_at: "2026-12-17T21:30:00Z", result: null })!;
    expect(verdict(q).head).toBe("Waiting for its test: expected by Fri 18 Dec.");
    expect(verdict(q).body).toContain("once each weekday, up to 3 a day");
    expect(verdict(q).body).not.toMatch(/tells you|will tell|16 Dec|switched on/);
    expect(stateLine(q)).toMatch(/^Locked · waiting for its test, expected by Fri 18 Dec/);
    expect(verdict(ruleFrom({ ...raw, state: "queued", result: null })!).head).toBe("Waiting for its test.");
    const cnr = verdict(ruleFrom({ ...raw, state: "could_not_run", result: { missing: "prices for CRWV" } })!).body;
    expect(cnr).toMatch(/^Missing: prices for CRWV\./);
    expect(cnr).toContain("This used one of your tests for the month; it is not given back."); // W6-26
  });
  it("B7-5: expected by skips the weekend; a draft is not 'locked' (W6-35); the server's note is a sentence (W6-28)", () => {
    expect(expectedBy("2026-12-18T22:00:00Z")).toBe("2026-12-21"); // Fri evening New York -> Mon
    expect(expectedBy("2026-12-19T03:00:00Z")).toBe("2026-12-21"); // still Fri 22:00 in New York
    expect(expectedBy(null)).toBeNull();
    expect(verdict(ruleFrom({ ...raw, state: "draft" })!).head).toBe("Draft.");
    expect(noteLine("not run yet: the request waits in the queue for the test runner's next run")).toBe("Not run yet: the request waits in the queue for the test runner's next run.");
    expect(noteLine("  ")).toBeNull();
  });
  it("only a rule that passed may start a paper experiment", () => {
    expect(mayExperiment(ruleFrom({ ...raw, state: "passed" })!)).toBe(true);
    for (const s of ["did_not_pass", "queued", "could_not_run", "draft", "retired"]) expect(mayExperiment(ruleFrom({ ...raw, state: s })!)).toBe(false);
  });
  it("an unknown state reads as a draft; a row without an id is dropped", () => {
    expect(ruleFrom({ ...raw, state: "live_money" })!.state).toBe("draft");
    expect(ruleFrom({ name: "x" })).toBeNull();
  });
});

describe("R7 and R8", () => {
  it("an experiment starts on the next Monday", () => {
    expect(nextMonday(new Date("2026-12-12T20:00:00Z"))).toBe("2026-12-14");
    expect(nextMonday(new Date("2026-12-14T08:00:00Z"))).toBe("2026-12-21");
  });
  it("an order list drops rows without a stock or a positive amount", () => {
    const o = ordersFrom({ week: "2027-01-11", orders: [{ side: "buy", symbol: "cost", shares: 6, reason: "new" }, { side: "buy", symbol: "X", shares: 0 }, { side: "sell" }] });
    expect(o?.orders).toEqual([{ side: "buy", symbol: "COST", shares: 6, reason: "new", sharePct: null }]);
    expect(ordersFrom({ orders: [] })).toBeNull();
  });
});

// 0073 refuses names over 40 characters (`length(name) between 1 and 40`)
import { copyName, fitName, NAME_MAX } from "./rules";
describe("rule names fit the storage", () => {
  it("NAME_MAX is the storage's 40; long names and copies are cut with an ellipsis", () => {
    expect(NAME_MAX).toBe(40);
    const f = DEFAULT_FIELDS;
    expect(fitName("  ", f).length).toBeGreaterThan(0);
    expect(fitName("x".repeat(60), f)).toHaveLength(40);
    expect(copyName("Quality dip")).toBe("Quality dip (copy)");
    expect(copyName("y".repeat(40)).length).toBeLessThanOrEqual(40);
    expect(copyName("y".repeat(40)).endsWith("… (copy)")).toBe(true);
  });
});

describe("R7 refusals (#1474): every server error is one plain sentence", () => {
  const err = (code: string, message = "x", hint?: string) => Object.assign(new Error(message), { code, hint });
  const kb412 = (hint: string) => err("KB412", `only a rule that passed its own test can run as a paper experiment (this rule: ${hint})`, hint);
  it.each([
    ["draft", "This rule is still a draft. Lock it and let its test run first."],
    ["queued", "This rule's test hasn't run yet, so it can't run as a paper experiment."],
    ["testing", "This rule's test is still running, so it can't run as a paper experiment yet."],
    ["could_not_run", "This rule's test couldn't run, so it can't run as a paper experiment."],
    ["no_result", "This rule's test has no result yet, so it can't run as a paper experiment."],
    ["did_not_pass", "This rule didn't pass its test, so it can't run as a paper experiment."],
    ["retired", "This rule is retired, so it can't run as a paper experiment."],
  ])("KB412 %s", (hint, sentence) => { expect(experimentRefusal(kb412(hint))).toBe(sentence); });
  it("KB412 with an unknown or missing hint still says why in words", () => {
    expect(experimentRefusal(kb412("something_new"))).toBe("Only a rule that passed its own test can run as a paper experiment.");
    expect(experimentRefusal(err("KB412"))).toBe("Only a rule that passed its own test can run as a paper experiment.");
  });
  it("22023 names the field that was refused", () => {
    expect(experimentRefusal(err("22023", "p_ends_on: a date after today and at most a year ahead"))).toBe("Choose an end date after today and at most a year ahead.");
    expect(experimentRefusal(err("22023", "p_confirm_first: 1 to 52 weeks"))).toBe("The weeks you confirm first must be between 1 and 52.");
    expect(experimentRefusal(err("22023", "p_idem: this key was used for another rule"))).toBe("This request didn't go through. Reload the page and try again.");
    expect(experimentRefusal(err("22023", "p_idem: 8 to 64 letters, digits, - or _"))).toBe("This request didn't go through. Reload the page and try again.");
    expect(experimentRefusal(err("22023", "anything else"))).toBe("Something in the form wasn't accepted. Check the end date and try again.");
  });
  it("55000, P0002 and 42501", () => {
    expect(experimentRefusal(err("55000", "this rule already has a paper experiment"))).toBe("This rule already has a paper experiment.");
    expect(experimentRefusal(err("P0002", "no such rule"))).toBe("This rule isn't saved under your account, so nothing was started.");
    expect(experimentRefusal(err("42501", "not authorised"))).toBe("Only the owner can start a paper experiment. Sign in again and retry.");
  });
  it("anything else never shows the raw error", () => {
    for (const e of [new Error("TypeError: Failed to fetch"), err("XX000", "internal: boom"), "weird", null, undefined]) {
      const s = experimentRefusal(e);
      expect(s).toBe("Nothing was started. Check your connection and try again.");
    }
  });
});

describe("B7-4 (#1621): one list-size rule, the server's", () => {
  it("is 'at least as many stocks as the rule holds', never the old floor of 20", () => {
    expect(LIST_MIN).toBe(ENTER_MIN);
    expect(holdsMax(null)).toBe(30);
    expect(holdsMax(24)).toBe(24);
    expect(holdsMax(40)).toBe(30);
    expect(holdsMax(3)).toBe(5);
    expect(listFit(24)).toBe("a rule from it can hold up to 24");
    expect(listFit(3)).toMatch(/^too small for a rule: a rule holds at least 5/);
  });
  it("brings 'Buys from the top' down to the list's size, and the keep line stays at or below it", () => {
    expect(fitToList(f({ enterN: 30, stayM: 54 }), 24)).toMatchObject({ enterN: 24, stayM: 54 });
    expect(fitToList(f({ enterN: 10, stayM: 20 }), 24)).toMatchObject({ enterN: 10, stayM: 20 });
    expect(fitToList(f({ enterN: 30 }), 3).enterN).toBe(30); // too small for any rule: left to the blocker
    expect(fitToList(f({ enterN: 30 }), null).enterN).toBe(30);
  });
});

describe("0087 (#1583 #1582): the list's verdict and the experiment request", () => {
  const base = { id: 3, name: "Calm leaders", state: "tested", fields: { universe: { kind: "sp500" }, signals: ["calm"], holds: { top: 20, keep_until_rank: 40 }, cadence: { every: "month" }, filter: "none" } };
  it("kb_rules' test.verdict says passed / did not pass without the whole result (#1583)", () => {
    const passed = ruleFrom({ ...base, test: { state: "done", has_result: true, verdict: "passed", tested_on: "2026-12-18", idea_no: 3 } })!;
    expect(passed.state).toBe("passed");
    expect(stateLine(passed)).toBe("Passed on its own (Fri 18 Dec) · idea 3 of yours");
    const failed = ruleFrom({ ...base, fields: { ...base.fields, universe: { kind: "list", list_id: 3, list_name: "AI" } },
      test: { state: "done", has_result: true, verdict: "did_not_pass", tested_on: "2026-12-18", exploratory_only: true } })!;
    expect(stateLine(failed)).toBe("Did not pass (Fri 18 Dec) · exploratory only");
    // an older server: no verdict in the list, but it says a result exists
    expect(stateLine(ruleFrom({ ...base, test: { state: "done", has_result: true } })!)).toBe("Tested · open to see the result");
    expect(stateLine(ruleFrom({ ...base, test: { state: "done", has_result: false } })!)).toBe("Tested · the result is not available yet");
  });
  it("reads the cannot-pass reasons, in words, from the result or the test", () => {
    const r = ruleFrom({ rule: { ...base, test: { state: "done", verdict: "did_not_pass" } },
      result: { verdict: "did_not_pass", exploratory_only: false, cannot_pass_because: ["The random control was not run.", { text: "Fills at the closing print." }, 3] } })!;
    expect(r.cannotPassBecause).toEqual(["The random control was not run.", "Fills at the closing print."]);
    expect(r.exploratoryOnly).toBe(false);
  });
  it("a requested experiment is listed under Paper experiments, says nothing runs it, and blocks a second start (#1582)", () => {
    const r = ruleFrom({ ...base, test: { state: "done", verdict: "passed", may_experiment: false, why_not_experiment: null },
      experiment: { id: 1, rule_id: 3, state: "requested", ends_on: "2027-04-05", confirm_first: 4, requested_at: "2026-12-17T20:00:00Z", runs_on_paper: false } })!;
    expect(groupOfRule(r)).toBe("experiments");
    expect(stateLine(r)).toBe("Paper experiment requested · nothing runs it yet");
    expect(mayExperiment(r)).toBe(false);
    const stopped = ruleFrom({ ...base, test: { state: "done", verdict: "passed" }, experiment: { state: "stopped", runs_on_paper: false } })!;
    expect(groupOfRule(stopped)).toBe("tested");
    expect(mayExperiment(stopped)).toBe(false);
    expect(whyNoExperiment(stopped)).toMatch(/cancelled; a rule has one request only/);
    const handPicked = ruleFrom({ ...base, test: { state: "done", verdict: "passed", may_experiment: false, why_not_experiment: "hand_picked" } })!;
    expect(mayExperiment(handPicked)).toBe(false);
    expect(whyNoExperiment(handPicked)).toMatch(/exploratory only/);
    expect(experimentRefusal(Object.assign(new Error("x"), { code: "KB412", hint: "earlier_rules" }))).toMatch(/earlier, looser test/);
  });
});

describe("W6-35 (#1599): small leftovers", () => {
  it("an order side that is not plainly buy or sell hides the whole list; SELL in capitals is a sale", () => {
    expect(ordersFrom({ week: "2027-01-11", orders: [{ side: "SELL", symbol: "A", shares: 1 }] })!.orders[0].side).toBe("sell");
    expect(ordersFrom({ week: "2027-01-11", orders: [{ side: "buy", symbol: "A", shares: 1 }, { side: "short", symbol: "B", shares: 1 }] })).toBeNull();
    expect(ordersFrom({ week: "2027-01-11", orders: [{ symbol: "A", shares: 1 }] })).toBeNull();
  });
  it("addMonths stays inside the target month", () => {
    expect(addMonths("2026-08-31", 6)).toBe("2027-02-28");
    expect(addMonths("2026-12-21", 3)).toBe("2027-03-21");
    expect(addMonths("2027-01-31", 1)).toBe("2027-02-28");
  });
  it("B7-12: a draft retired before it was ever locked is a discarded draft and leaves the library", async () => {
    const { discarded } = await import("./rules");
    expect(discarded(ruleFrom({ id: 1, name: "x", state: "retired", fields: {} })!)).toBe(true);
    expect(discarded(ruleFrom({ id: 1, name: "x", state: "retired", frozen_at: "2026-12-10T10:00:00Z", fields: {} })!)).toBe(false);
  });
});
