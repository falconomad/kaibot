// @vitest-environment jsdom
// #1015: saving a custom list with new tickers asks "Download 10 years of history for backtesting?" (Yes / Not now);
// Yes queues them (kb_request_history) and each ticker shows queued, downloading, ready, or failed with the reason.
// Mounted in jsdom so the status query answers and the buttons can be pressed.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { all, doing, mount, q, reducedMotionOn, settle, unmount } from "../a11y/dom";
import { parseHistory, type HistoryItem } from "../lib/history";
import type { Item } from "../lib/tickers";
import { ListHistory } from "./ListHistory";
import { ListEditorPage } from "./MyLists";
import { historySymbols, type ListEditor } from "../lib/hooks/useLists";

const rec = vi.hoisted(() => ({ status: vi.fn<(s: string[]) => Promise<unknown>>(), request: vi.fn<(s: string[]) => Promise<unknown>>() }));
vi.mock("../lib/api", async () => {
  const kit = await import("./testkit-api");
  const never = () => new Promise<never>(() => {});
  return { ...kit, api: new Proxy({}, { get: (_t, k) => (k === "historyStatus" ? rec.status : k === "requestHistory" ? rec.request : never) }) };
});

const item = (symbol: string, status: HistoryItem["status"], over: Partial<HistoryItem> = {}): HistoryItem =>
  ({ symbol, status, reason: null, inIndex: false, firstBar: null, lastBar: null, sessions: null, ...over });
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ").trim();
const button = (name: string) => all<HTMLButtonElement>("button").find((b) => (b.textContent ?? "").trim() === name);
const row = (sym: string) => all("li").find((l) => (l.getAttribute("aria-label") ?? "").startsWith(`${sym}:`));
const QUESTION = "Download 10 years of history for backtesting?";

async function show(symbols: string[], asked: { at: number; symbols: string[] } | null) {
  await mount(<ListHistory symbols={symbols} asked={asked} />);
  await settle(10);
}

beforeEach(() => { reducedMotionOn(); rec.status.mockReset(); rec.request.mockReset(); });
afterEach(async () => { await unmount(); });

describe("the history question after a save", () => {
  it("asks for the new tickers; Yes queues them and each shows Queued", async () => {
    rec.status.mockResolvedValue([item("NBIS", "none"), item("CRWV", "none")]);
    rec.request.mockResolvedValue([item("NBIS", "queued"), item("CRWV", "queued")]);
    await show(["NBIS", "CRWV"], { at: 1, symbols: ["NBIS", "CRWV"] });
    expect(q('[role="group"]')?.getAttribute("aria-labelledby")).toBe("ml-hist-q");
    expect(page()).toContain(QUESTION);
    expect(page()).toContain("NBIS and CRWV have no price history in kaibo yet.");
    expect(button("Not now")).toBeTruthy();
    await doing(() => button("Yes")!.click());
    await settle(10);
    expect(rec.request).toHaveBeenCalledWith(["NBIS", "CRWV"]);
    expect(page()).not.toContain(QUESTION);
    expect(row("NBIS")?.getAttribute("aria-label")).toBe("NBIS: Queued, downloads tonight");
    expect(row("CRWV")?.dataset.status).toBe("queued");
  });

  it("Not now closes the question, queues nothing, and leaves a way to ask later", async () => {
    rec.status.mockResolvedValue([item("NBIS", "none")]);
    await show(["NBIS"], { at: 1, symbols: ["NBIS"] });
    await doing(() => button("Not now")!.click());
    expect(page()).not.toContain(QUESTION);
    expect(rec.request).not.toHaveBeenCalled();
    expect(row("NBIS")?.getAttribute("aria-label")).toBe("NBIS: No history yet, not downloaded, so it can't be backtested");
    await doing(() => button("Download history for NBIS")!.click());
    expect(page()).toContain(QUESTION);
  });

  it("only asks for the tickers of that save that have no history; opening a list asks nothing", async () => {
    rec.status.mockResolvedValue([item("NBIS", "ready", { firstBar: "2016-01-04", lastBar: "2026-12-04", sessions: 2745 }), item("FSLY", "none")]);
    await show(["NBIS", "FSLY"], { at: 1, symbols: ["NBIS"] });
    expect(page()).not.toContain(QUESTION);
    await show(["NBIS", "FSLY"], null);
    expect(page()).not.toContain(QUESTION);
    expect(button("Download history for FSLY")).toBeTruthy();
  });

  it("a refusal from the server is said in its own words", async () => {
    rec.status.mockResolvedValue([item("NBIS", "none")]);
    rec.request.mockRejectedValue(Object.assign(new Error("Too many downloads are waiting already."), { code: "22023" }));
    await show(["NBIS"], { at: 1, symbols: ["NBIS"] });
    await doing(() => button("Yes")!.click());
    await settle(10);
    expect(q('[role="alert"]')?.textContent).toBe("Too many downloads are waiting already.");
  });
});

describe("each ticker's history status", () => {
  it("queued, downloading, ready and failed with the reason; failed can be asked again", async () => {
    rec.status.mockResolvedValue([
      item("NBIS", "queued"), item("CRWV", "downloading"),
      item("FSLY", "ready", { firstBar: "2016-01-04", lastBar: "2026-12-04", sessions: 2745 }),
      item("NEWCO", "ready", { firstBar: "2026-10-01", lastBar: "2026-12-04", sessions: 47, reason: "Only 47 trading days of history: too short for most backtests." }),
      item("ZZZQ", "failed", { reason: "Alpaca does not know ZZZQ: it is not listed there, or it was delisted. Check the spelling." }),
      item("AAPL", "ready", { inIndex: true }),
    ]);
    rec.request.mockResolvedValue([item("ZZZQ", "queued")]);
    await show(["NBIS", "CRWV", "FSLY", "NEWCO", "ZZZQ", "AAPL"], null);
    expect(row("NBIS")?.getAttribute("aria-label")).toBe("NBIS: Queued, downloads tonight");
    expect(row("CRWV")?.getAttribute("aria-label")).toBe("CRWV: Downloading");
    expect(row("FSLY")?.getAttribute("aria-label")).toBe("FSLY: Ready, 2016-01-04 to 2026-12-04 · 2,745 trading days");
    expect(row("NEWCO")?.textContent).toContain("too short for most backtests");
    expect(row("ZZZQ")?.textContent).toContain("Failed · Alpaca does not know ZZZQ: it is not listed there, or it was delisted.");
    expect(row("AAPL")).toBeUndefined(); // a catalogue stock comes with the index every night
    expect(page()).not.toMatch(/\b(?:NaN|undefined|null|\[object Object\])\b/);
    await doing(() => q<HTMLButtonElement>('[aria-label="Ask again for the history of ZZZQ"]')!.click());
    await settle(10);
    expect(rec.request).toHaveBeenCalledWith(["ZZZQ"]);
    expect(row("ZZZQ")?.dataset.status).toBe("queued");
  });

  it("before the database update: one plain sentence, no question", async () => {
    rec.status.mockResolvedValue(null);
    await show(["NBIS"], { at: 1, symbols: ["NBIS"] });
    expect(page()).toBe("History downloads need a database update that isn't applied yet. Your list is saved.");
  });

  it("parses the server's answer defensively", () => {
    expect(parseHistory({ items: [{ symbol: "nbis", status: "weird", sessions: "x" }, { status: "ready" }, null] }))
      .toEqual([item("NBIS", "none")]);
    expect(parseHistory(null)).toEqual([]);
  });
});

describe("in the My lists card", () => {
  it("a saved list shows the history of its tickers outside the catalogue, of those a rule can take (R39-APP-4)", async () => {
    rec.status.mockResolvedValue([item("MSFT", "queued")]);
    const cur = { name: "AI", updated_at: null, symbols: [{ symbol: "NBIS", status: "accepted" as const }, { symbol: "MSFT", status: "accepted" as const }, { symbol: "AAPL", status: "accepted" as const, in_catalogue: true }] };
    expect(historySymbols(cur)).toEqual(["NBIS", "MSFT"]);
    const items: Item[] = [{ symbol: "NBIS", state: "accepted", etf: "XLK" }];
    const ed = { lists: { isPending: false, isError: false, data: { lists: [cur] } }, saved: [cur], sel: "AI", cur, name: "AI", items, draft: "",
      msg: null, save: { kind: "saved" }, del: { kind: "idle" }, same: true, isNew: false, deleteMissing: () => false, asked: null,
      t: { total: 1, accepted: items, refused: [], checking: [], fresh: items, full: false },
      pick() {}, setName() {}, setDraft() {}, commit() {}, drop() {}, retry() {}, saveList: async () => {}, askDelete() {}, cancelDelete() {}, deleteList: async () => {},
    } as unknown as ListEditor;
    await mount(<ListEditorPage ed={ed} name={null} onGone={() => {}} />);
    await settle(10);
    expect(rec.status).toHaveBeenCalledWith(["MSFT"]);
    expect(row("MSFT")?.getAttribute("aria-label")).toBe("MSFT: Queued, downloads tonight");
    expect(row("NBIS")).toBeUndefined();
    expect(renderToStaticMarkup(<ListHistory symbols={[]} asked={null} />)).toBe("");
  });
});
