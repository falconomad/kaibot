// @vitest-environment jsdom
// Owner's recording, 26 Dec 2026: the stock sheet jumped as its answers came in. The price chart has its own room before its
// answer, with it and without closes; the summary's grey card has the lines of the real one; the sheet holds its height.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { PriceChartBlock } from "./components/PriceChart";
import { Sheet } from "./components/Sheet";
import { StockSummary } from "./components/StockSummary";

const api = vi.hoisted(() => ({ priceHistory: vi.fn(), stockSummary: vi.fn() }));
vi.mock("./lib/api", () => ({ api }));
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let el: HTMLElement, root: Root;
beforeEach(() => { el = document.body.appendChild(document.createElement("div")); root = createRoot(el); });
afterEach(async () => { await act(async () => root.unmount()); el.remove(); });
const draw = async (x: React.ReactNode) => { await act(async () => root.render(<QueryClientProvider client={new QueryClient()}>{x}</QueryClientProvider>)); };
const heights = () => [...el.querySelector(".pricechart")!.children].map((e) => (e as HTMLElement).style.height || e.getAttribute("viewBox")?.split(" ")[3] || e.className.split(" ")[0]);

it("the chart's room is the chart's own, waiting, with no closes and with an error", async () => {
  let answer: (v: unknown) => void = () => {};
  api.priceHistory.mockImplementation(() => new Promise((r) => { answer = r; }));
  await draw(<PriceChartBlock symbol="HCA" />);
  expect(el.querySelector("[role=status]")!.getAttribute("aria-label")).toBe("Loading the price history");
  const waiting = heights();
  expect(waiting).toEqual(["linkish", "legend", "160px"]);
  answer({ points: [] });
  await act(async () => { await vi.waitFor(() => expect(el.textContent).toContain("Price history: not enough closes yet.")); });
  expect(heights()).toEqual(waiting);
  api.priceHistory.mockRejectedValue(new Error("offline"));
  await draw(<PriceChartBlock symbol="HLT" />);
  await act(async () => { await vi.waitFor(() => expect(el.textContent).toContain("Try again")); });
  expect(heights()).toEqual(waiting);
  api.priceHistory.mockResolvedValue({ points: [{ session: "2026-12-23", close: 510 }, { session: "2026-12-24", close: 515.47 }] });
  await draw(<PriceChartBlock symbol="MCK" />);
  await act(async () => { await vi.waitFor(() => expect(heights()).toEqual(["linkish", "legend", "160"])); });
});

it("the summary in grey has the card's lines, not two bars", async () => {
  api.stockSummary.mockReturnValue(new Promise(() => {}));
  await draw(<StockSummary symbol="HCA" />);
  expect(el.querySelectorAll(".ss-sk .ss-body").length).toBe(10);
  expect(el.querySelectorAll(".ss-sk .ss-meta").length).toBe(5);
});

it("a sheet with answers to come holds its height", async () => {
  await draw(<Sheet open hold="tall" onClose={() => {}} title="HCA">x</Sheet>);
  expect(document.querySelector(".sheet-root")!.classList).toContain("hold-tall");
});
