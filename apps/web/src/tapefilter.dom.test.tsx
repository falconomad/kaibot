// @vitest-environment jsdom
// N7-12 (#1675): Activity's chips (All, Orders, Decisions, Alerts) are in the address (?show=orders), replaced so they add
// no history entry: back from a row's page, a reload or a shared link keeps the chip.
import { afterEach, describe, expect, it, vi } from "vitest";
import { Route, useLocation, useNavigate, useNavigationType } from "react-router-dom";
import { activate, all, client, doing, mount, press, q, settle, unmount } from "./a11y/dom";
import { KeptPages } from "./components/KeptPages";
import type { TapeItem } from "./lib/api";
import { Tape } from "./pages/Activity";
import { ctxFor, emptyOverview, paperRun } from "./pages/testkit";

vi.mock("./lib/api", async () => {
  const kit = await import("./pages/testkit-api");
  const never = () => new Promise<never>(() => {});
  return { ...kit, api: new Proxy({}, { get: () => never }) };
});
vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });

const run = paperRun();
const fill: TapeItem = { kind: "fill", source: "multi_day", ts: "2026-11-18T21:00:07Z", side: "buy", qty: 1, venue_px: 1, shadow_px: null, fees: null,
  tag: null, symbol: "X", strategy: "trend_momentum", coid: "kb1-trend_momentum-X-20261118-buy-1", trade_id: null, exit_reason: null, pnl_usd: null };

function Where() {
  const { pathname, search } = useLocation();
  return <output id="where" data-nav={useNavigationType()}>{pathname + search}</output>;
}
const health = { key: ["health"], data: { now: "2026-11-30T15:00:00Z", heartbeat: [],
    halts: [], events: [], deadman: { armed: true, jobs: [], runs: [] }, pending_commands: [] } };
const start = (path: string) => mount(<><Tape /><Where /></>, { path, route: "/activity", ctx: ctxFor(run, { overview: emptyOverview(run) }),
  seeds: [{ key: ["tape", run.id], data: [fill], infinite: true }, health] });
const chip = (label: string) => all<HTMLButtonElement>(".act-tools button").find((b) => b.textContent?.trim() === label);
const where = () => q("#where")!;

let go: (to: string) => void = () => {};
function Nav() { go = useNavigate(); return null; }
/** Activity as the app holds it: kept while another page is shown. */
const kept = () => mount(<><Nav /><KeptPages context={ctxFor(run, { overview: emptyOverview(run) })} /></>, { path: "/activity",
  children: <><Route path="activity" element={<Tape />} /><Route path="positions" element={<p>positions</p>} /></>,
  ctx: ctxFor(run, { overview: emptyOverview(run) }), seeds: [{ key: ["tape", run.id], data: [fill, { ...fill, symbol: "PG", coid: "kb1-trend_momentum-PG-20261118-buy-1" }], infinite: true }, health] });

afterEach(unmount);

describe("Activity's chip is in the address (N7-12, #1675)", () => {
  it("a chip writes ?show=, All takes it away, and neither adds a history entry", async () => {
    await start("/activity?symbol=X");
    expect(chip("All")?.getAttribute("aria-pressed")).toBe("true");
    await activate(chip("Orders")!);
    expect(where().textContent).toBe("/activity?symbol=X&show=orders");
    expect(where().dataset.nav).toBe("REPLACE");
    expect(chip("Orders")?.getAttribute("aria-pressed")).toBe("true");
    await activate(chip("All")!);
    expect(where().textContent).toBe("/activity?symbol=X");
  });
  it("opened with ?show=orders (a reload, back, or a shared link), the Orders chip is the one pressed", async () => {
    await start("/activity?show=orders");
    expect(chip("Orders")?.getAttribute("aria-pressed")).toBe("true");
    expect(chip("All")?.getAttribute("aria-pressed")).toBe("false");
  });
});

describe("a link to Activity counts although the page is kept (audit 8, round 13)", () => {
  const field = () => q<HTMLInputElement>(".act-search input")!.value;
  it("'Orders for PG' filters a page that was open before, and again after the field was cleared", async () => {
    await kept();
    expect(field()).toBe("");
    for (let i = 0; i < 2; i++) {
      await doing(() => go("/positions"));
      await doing(() => go("/activity?symbol=PG"));
      expect(field()).toBe("PG");
      expect(all(".act-days li, .act-days [role=listitem]").length).toBeLessThan(2);
      await activate(q<HTMLButtonElement>(".act-search-x")!);
      expect(field()).toBe("");
    }
  });
  it("'Since you last looked' opens its row, every time", async () => {
    await kept();
    for (let i = 0; i < 2; i++) {
      await doing(() => go("/positions"));
      await doing(() => go(`/activity?show=orders&at=${encodeURIComponent(fill.ts)}`));
      expect(q("[role=dialog]")).not.toBeNull();
      await press("Escape");
    }
  });
  it("'Since you last looked' opens its row although another stock's filter was on", async () => {
    await kept();
    await doing(() => go("/positions"));
    await doing(() => go("/activity?symbol=ZZ"));
    expect(field()).toBe("ZZ");
    await doing(() => go("/positions"));
    await doing(() => go(`/activity?show=orders&at=${encodeURIComponent(fill.ts)}`));
    expect(field()).toBe("");
    expect(q("[role=dialog]")).not.toBeNull();
  });
  it("a failed read keeps the rows on the screen", async () => {
    await start("/activity");
    await doing(() => { const x = client.getQueryCache().find({ queryKey: ["tape", run.id] })!; x.setState({ ...x.state, status: "error", error: new Error("offline") }); });
    await settle();
    expect(document.body.textContent).toContain("These are the rows read before");
    expect(q(".act-days")).not.toBeNull();
  });
});
