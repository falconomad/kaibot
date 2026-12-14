import { parseBook, parseSeries } from "@kaibot/shared/book";
import { homeModel } from "../home/model";
import { RUN, overview, seriesRaw } from "../testkit/fixtures";

const engine = { live: false, asleep: true };
const at = new Date("2026-12-12T15:00:00Z"); // a Saturday: no live pot

test("from the closes alone: the pot is the start plus every day's result, compared with SPY from the same start", () => {
  const m = homeModel(RUN, overview(), undefined, undefined, engine, at);
  expect(m.pot).toBe(95_600);
  expect(m.allTime).toBe(600);
  expect(m.curve).toHaveLength(3);
  expect(m.vsSpy).toMatch(/^(Ahead of|Behind) the S&P 500 by \$/);
  expect(m.vsSame).toBeNull();
  expect(m.label).toBe("Paper pot");
  expect(m.experiment?.text).toBe("Test phase: paper only, testing the systems");
});

test("with the marked series: the same amount in SPY, and the Below peak values", () => {
  const book = parseBook({ session: "2026-12-10", close_equity: 95_600, positions: [] }, RUN.id);
  const m = homeModel(RUN, overview(), book, parseSeries(seriesRaw), engine, at);
  expect(m.sameLine).toBe(true);
  expect(m.vsSame).toMatch(/the same amount in SPY by \$/);
  expect(m.below).toHaveLength(m.curve.length);
  expect(m.endLine).not.toBeNull();
});

test("an ended run says so and has no next action", () => {
  const m = homeModel({ ...RUN, status: "ended" }, overview(), undefined, undefined, engine, at);
  expect(m.label).toBe("Paper pot · run ended");
  expect(m.ended).toBe(true);
  expect(m.next).toBeNull();
});

test("a running experiment is the row above the pot", () => {
  const o = overview({ heartbeat: [{ process: "engine", ts: at.toISOString(), detail: { experiments: [
    { strategy: "momentum_12_1", label: "Experiment: failed the ten-year test", evidence: "failed_gate_b", experiment: true, real_money: false, level: "balanced" },
  ] } as never }] });
  const m = homeModel(RUN, o, undefined, undefined, engine, at);
  expect(m.experiment).toMatchObject({ tone: "exp", text: "Experiment: failed the ten-year test" });
});
