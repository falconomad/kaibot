// Audit loop, round 19 on the phones (the web's: apps/web/src/auditloop19.dom.test.tsx).
import { fireEvent, screen } from "@testing-library/react-native";
import { StyleSheet } from "react-native";
import { parseBook } from "@kaibot/shared/book";
import { healthOf } from "../../../web/src/testkit.auditloop16";
import { both, raw17, runOf } from "../../../web/src/testkit.auditloop17";
import { PortfolioScreen } from "../portfolio/PortfolioScreen";
import { RUN, overview } from "../testkit/fixtures";
import { draw, makeFrame } from "../testkit/render";
import { PriceChart } from "../ui/PriceChart";

jest.mock("../webapi", () => ({ optionalRpc: jest.fn(async () => null), api: new Proxy({}, { get: () => () => new Promise(() => {}) }) }));

type Node = string | null | { type: string; props: Record<string, unknown>; children: Node[] | null };

test("R19-APP-2: the chart names the day of the first buy and the average, and its point is that day's close", async () => {
  const pts = ["2026-11-17", "2026-11-18", "2026-11-19", "2026-11-20", "2026-12-03", "2026-12-04"].map((session, i) => ({ session, close: [99, 100, 101, 103, 111, 112][i], avg: null }));
  await draw(<PriceChart pts={pts} mark={{ session: "2026-11-18", price: 106.92 }} />);
  const chart = screen.getByRole("image");
  expect(chart.props.accessibilityLabel).toBe("Price $112.00 at the last close; first bought 18 Nov, average $106.92");
  await fireEvent(chart, "layout", { nativeEvent: { layout: { width: 330, height: 180, x: 0, y: 0 } } });
  const left = StyleSheet.flatten(screen.getByText("First bought 18 Nov · average $106.92").props.style).left as number;
  expect(left).toBeGreaterThanOrEqual(0); expect(left + 260).toBeLessThanOrEqual(330);  // on the chart, whole
  const all = (n: Node): Exclude<Node, string | null>[] => (n === null || typeof n === "string" ? [] : [n, ...(n.children ?? []).flatMap(all)]), drawn = all(screen.toJSON() as Node);
  const dot = drawn.find((n) => n.type === "RNSVGCircle")!.props, line = drawn.filter((n) => n.type === "RNSVGPath").at(-1)!.props.d as string;
  expect(line.split(/[ML]/)[2]).toBe(`${Number(dot.cx).toFixed(1)},${Number(dot.cy).toFixed(1)}`);  // $100, on the line
});

test.each(both([["its own run", 0], ["a newer run", 1]] as const))("R19, remark: only the shown run's own comparison clears its last close: %s (%s %s)", async (_what, more, engine) => {
  const r = raw17("split-fixed", engine), run = { ...RUN, ...runOf(r) } as typeof RUN, h = healthOf(r), book = parseBook(r.kb_book, r.run);
  jest.useFakeTimers({ now: new Date(r.now), doNotFake: ["setTimeout", "clearTimeout", "setInterval", "clearInterval", "setImmediate", "clearImmediate", "queueMicrotask", "nextTick", "performance", "requestAnimationFrame", "cancelAnimationFrame"] });
  const beat = { ...r.beat, detail: { ...r.beat.detail, run_id: r.run + more } }, o = { ...overview(), run, heartbeat: [beat], halts_today: [], pending_commands: [] } as never;  // made by hand: the engine's check-in, of another run
  await draw(<PortfolioScreen />, { frame: makeFrame(o, run), seeds: [{ key: ["health"], data: { ...h, heartbeat: [beat] } }, { key: ["book", run.id], data: book }, { key: ["runProfile", run.id], data: { run_id: run.id, profile: null } }] });
  expect(screen.queryAllByTestId("book-checks")).toHaveLength(more);
  jest.useRealTimers();
});
