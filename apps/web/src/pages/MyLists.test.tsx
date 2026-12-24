// S69 (#97): the 'My lists' card, now only in Rules › Lists (#1601, #1602): states, the database-update notes and the rules.
import { describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import type { Item } from "../lib/tickers";
import { ListEditorPage } from "./MyLists";
import type { ListEditor } from "../lib/hooks/useLists";
import { StockLists } from "./StockLists";
import { glitches, hasAlert, render, text, type Seed } from "./testkit";

vi.mock("../lib/api", () => import("./testkit-api"));

const ok = (symbol: string, etf = "XLK", inCatalogue = false): Item => ({ symbol, state: "accepted", etf, inCatalogue });
const missing = Object.assign(new Error("Could not find the function public.kb_ticker_lists without parameters in the schema cache"), { code: "PGRST202" });

const page = (seeds: Seed[], at = "/rule/lists") => render(<StockLists />, { path: at, route: "/rule/lists", seeds });

/** A list editor with fixed state, for rendering the card on its own. */
function fakeEd(items: Item[], over: Partial<ListEditor> = {}): ListEditor {
  const n = (s: Item["state"][]) => items.filter((i) => s.includes(i.state));
  const accepted = n(["accepted"]);
  return {
    lists: { isPending: false, isError: false, data: { lists: [] } }, saved: [], sel: "\u0000new", cur: null, name: "AI infrastructure", items, draft: "",
    msg: null, save: { kind: "idle" }, del: { kind: "idle" }, same: false, isNew: true, deleteMissing: () => false,
    t: { total: items.length, accepted, refused: n(["refused", "error"]), checking: n(["checking", "slow"]), fresh: accepted.filter((i) => !i.inCatalogue), full: items.length >= 40 },
    pick() {}, setName() {}, setDraft() {}, commit() {}, drop() {}, retry() {}, saveList: async () => {}, askDelete() {}, cancelDelete() {}, deleteList: async () => {},
    ...over,
  } as unknown as ListEditor;
}
const card = (ed: ListEditor) => renderToStaticMarkup(<MemoryRouter><ListEditorPage ed={ed} name={null} onGone={() => {}} /></MemoryRouter>);

describe("My lists in Rules › Lists", () => {
  it("one copy, for rules: no day-rule note, no 'Prefer / Only' modes; the saved lists load as skeleton rows", () => {
    const html = page([]);
    const t = text(html);
    expect(t).toContain("My lists");
    expect(t).toContain("Nothing trades from a list");
    expect(text(page([{ key: ["tickerLists"], data: { max_tickers: 40, max_lists: 20, min_only: 5, lists: [] } }]))).toContain("Your own tickers. A rule may buy only from the list it picks.");
    expect(t).not.toMatch(/day rules|do not change current trading|Only these|Prefer these/);
    expect(html).toContain('aria-label="Loading your lists"');
    expect(glitches(html)).toEqual([]);
  });

  it("before the database update: saved lists say so in plain words, the editor still works", () => {
    const html = page([{ key: ["tickerLists"], error: missing }]);
    const t = text(html);
    expect(t).toContain("Saved lists need a database update that isn't applied yet.");
    expect(t).not.toContain("schema cache");
    expect(page([{ key: ["tickerLists"], error: missing }], "/rule/lists?new=1")).toContain('id="ml-add"');
  });

  it("another error loading the lists is an alert with the message", () => {
    const html = page([{ key: ["tickerLists"], error: Object.assign(new Error("permission denied"), { code: "42501" }) }]);
    expect(hasAlert(html)).toBe(true);
    expect(text(html)).toContain("Couldn't load your saved lists");
  });
});

describe("the My lists card", () => {
  it("shows checking, accepted and refused tickers with the reason", () => {
    const html = card(fakeEd([ok("NBIS"), { symbol: "FSLY", state: "checking" }, { symbol: "ZZZT", state: "refused", reason: "We could not find ZZZT at the broker. Check the spelling." }]));
    const t = text(html);
    expect(html).toContain('aria-label="FSLY, checking"');
    expect(html).toContain('aria-label="ZZZT, refused: We could not find ZZZT at the broker. Check the spelling."');
    expect(t).toContain("1 accepted · 1 refused · 1 checking");
    expect(t).toContain("Checking 1 ticker…");
    expect(html).toMatch(/<button[^>]*disabled=""[^>]*>Save list<\/button>/);
  });

  it("no retired 'Only these' or 'Prefer these' warnings: a rule needs its own minimum", () => {
    const t = text(card(fakeEd([ok("NBIS"), ok("CRWV")])));
    expect(t).not.toMatch(/Only these|Prefer these/);
    expect(text(card(fakeEd([])))).toContain("No tickers yet. A rule's list needs at least as many stocks as the rule holds");
  });

  it("a full list disables the input and says why", () => {
    const items = Array.from({ length: 40 }, (_, i) => ok(`Q${String.fromCharCode(65 + (i % 26))}${String.fromCharCode(65 + Math.floor(i / 26))}`));
    const html = card(fakeEd(items));
    expect(html).toMatch(/<input[^>]*id="ml-add"[^>]*disabled=""/);
    expect(text(html)).toContain("This list is full: 40 tickers is the most kaibo can scan in time.");
  });

  it("before the database update, delete is hidden with a plain note", () => {
    const cur = { name: "Cloud", updated_at: null, symbols: [] };
    const withDel = card(fakeEd([ok("NBIS")], { cur, sel: "Cloud", isNew: false } as Partial<ListEditor>));
    expect(text(withDel)).toContain("Delete list");
    const noDel = card(fakeEd([ok("NBIS")], { cur, sel: "Cloud", isNew: false, deleteMissing: () => true } as Partial<ListEditor>));
    expect(text(noDel)).not.toContain("Delete list");
    expect(text(noDel)).toContain("Deleting a list needs a database update that isn't applied yet. The list stays saved.");
  });

  it("a ticker still pending after about 10 s says so honestly and offers a retry; an errored check too", () => {
    const html = card(fakeEd([{ symbol: "PLTR", state: "slow" }, { symbol: "SNOW", state: "error", reason: "We could not check SNOW right now. Try again later." }]));
    expect(text(html)).toContain("PLTR Waiting for the checker");
    expect(html).toContain('aria-label="PLTR, waiting for the checker"');
    expect(text(html)).not.toContain("Still checking");
    expect(html).toContain('aria-label="Retry the check of PLTR"');   // the name holds the word on the button (#327)
    expect(html).toContain('aria-label="Retry the check of SNOW"');
    expect(text(html)).toContain("Not checked · We could not check SNOW right now.");
  });
});

describe("stock summaries behind a chip", () => {
  it("an accepted chip opens its summary; refused and checking chips do not offer one", () => {
    const h = card(fakeEd([ok("NBIS"), { symbol: "ZZZZ", state: "refused", reason: "not listed" }, { symbol: "CRWV", state: "checking" }]));
    // Named by the words on it, then what it does (#327); open or closed is said by aria-expanded.
    expect(h).toMatch(/class="kb-chip-info" aria-haspopup="dialog" aria-expanded="false"/);
    expect(h.match(/, about this stock/g)).toHaveLength(1);
    expect(h.match(/class="kb-chip-info"/g)).toHaveLength(1);
  });
});
