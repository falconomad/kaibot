// @vitest-environment jsdom
// D7-13 (polish_p3_v5.md): a position's tab title is "<TICKER> · Portfolio · kaibo · paper", so the tab and what a screen
// reader says on arrival name the stock. Its address carries an id, so the title waits for the trade's data; until then
// the section's title ("Portfolio") stands.
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, Suspense, useEffect } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { pageTitle, usePageName } from "./components/Shell";
import { TradeDetailPage } from "./pages/TradeDetail";

vi.mock("./lib/api", () => import("./pages/testkit-api"));
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root | null = null;
afterEach(async () => { await act(async () => root?.unmount()); root = null; document.title = ""; });

/** The page area's Suspense (the page's lazy parts suspend), inside the shell's own title effect (Shell.tsx), around the page as in the app: the page's effect runs first. */
function Titled({ children }: { children: React.ReactNode }) {
  const { pathname } = useLocation();
  useEffect(() => { document.title = pageTitle(pathname); }, [pathname]);
  return <>{children}</>;
}
const mount = async (ui: React.ReactNode, path: string, client = new QueryClient({ defaultOptions: { queries: { retry: false } } })) => {
  const el = document.createElement("div"); document.body.append(el);
  window.history.replaceState(null, "", path); // the hook compares with the address bar, as in the app
  root = createRoot(el);
  await act(async () => root!.render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[path]}>
    <Routes><Route path="/positions/:id" element={<Titled><Suspense fallback={<p>suspended</p>}>{ui}</Suspense></Titled>} /><Route path="*" element={<Titled>{ui}</Titled>} /></Routes>
  </MemoryRouter></QueryClientProvider>));
  return client;
};

function Page({ name }: { name: string | null }) { usePageName(useLocation().pathname, name); return <p>page</p>; }

describe("a page's own title", () => {
  it("the section's title until the page knows its name, then the name; gone again when the page goes", async () => {
    await mount(<Page name={null} />, "/positions/7");
    expect(document.title).toBe("Portfolio · kaibo · paper");
    await act(async () => root!.render(<QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={["/positions/7"]}>
      <Routes><Route path="*" element={<Titled><Page name="NVDA · Portfolio" /></Titled>} /></Routes></MemoryRouter></QueryClientProvider>));
    expect(document.title).toBe("NVDA · Portfolio · kaibo · paper");
    expect(pageTitle("/positions/7")).toBe("NVDA · Portfolio · kaibo · paper");
    expect(pageTitle("/positions/8")).toBe("Portfolio · kaibo · paper"); // only its own address
    await act(async () => root!.unmount()); root = null;
    expect(pageTitle("/positions/7")).toBe("Portfolio · kaibo · paper");
  });

  it("a named page on its first draw: the shell's effect keeps the page's name, it does not overwrite it", async () => {
    await mount(<Page name="AAPL · Portfolio" />, "/positions/9");
    expect(document.title).toBe("AAPL · Portfolio · kaibo · paper");
  });

  it("a position's page names its ticker once the trade has loaded", async () => {
    const run = { id: 1, created_at: "2026-11-02T14:00:00Z", amount_usd: 10000, status: "running", end_reason: null, peak_equity: null, kind: "paper", label: "Paper 1" };
    const trade = { id: 7, run_id: 1, signal_id: null, strategy: "spy_late_momentum", symbol: "AAPL", entry_ts: "2026-11-17T15:00:00Z", exit_ts: null, qty: 3,
      entry_px: 200, exit_px: null, stop_px: 195, target_px: 210, risk_usd: 15, exit_reason: null, pnl_usd: null, verdict: null };
    const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
    client.setQueryData(["stockSummary", "AAPL"], null);
    await mount(<TradeDetailPage />, "/positions/7", client);
    expect(document.title).toBe("Portfolio · kaibo · paper"); // still loading: the section's title
    await act(async () => { client.setQueryData(["trade", "7"], { trade, run, gate: null, room: null, fills: [] }); });
    for (let i = 0; i < 20 && !document.body.textContent?.includes("AAPL"); i++) await act(async () => { await new Promise((r) => setTimeout(r, 50)); });
    expect(document.title).toBe("AAPL · Portfolio · kaibo · paper");
  });
});
