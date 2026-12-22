// Mobile audit (owner, 4 Dec 2026): rows on phones. Activity's sale showed its arrow on a line of its own above the figure
// (the tone was on the flex column, so its ::before arrow was a flex item); Report's and Engine's link rows were underlined
// word by word, and Report's trades, inside a card, broke words at 320 px ("momentu / m").
import { describe, expect, it, vi } from "vitest";
import css from "./app.css?raw";
import { Tape } from "./pages/Activity";
import { ExpTag } from "./pages/Positions";
import { renderToStaticMarkup } from "react-dom/server";
import { render } from "./pages/testkit";

vi.mock("./lib/api", () => import("./pages/testkit-api"));

const sale = { kind: "fill", ts: new Date().toISOString(), side: "sell", qty: 5, venue_px: 142.18, shadow_px: 142.23, fees: 0.01, tag: null,
  symbol: "NVDA", strategy: "trend_momentum", trade_id: 140, exit_reason: "target", pnl_usd: 38.2 };

describe("Activity: a result's arrow sits on the figure's line", () => {
  it("the tone is on the figure, never on the row's end column", () => {
    const html = render(<Tape />, { seeds: [{ key: ["tape", 1], data: [sale], infinite: true }] });
    // S7-22 (#1657): the value on the first line, the sale's result under it, toned
    expect(html).toMatch(/<span class="row-end num"><b>\$710\.90<\/b><span class="row-sub gain"><span class="sr-only"> result <\/span>\+\$38\.20<\/span><\/span>/);
    expect(html).not.toMatch(/class="row-end num (gain|loss)/);
  });
  it("the arrow is drawn by the figure's own ::before, inline", () => {
    expect(css).toMatch(/\.num \.gain::before, \.num\.gain::before \{ content: "▲\\00a0";/);
    expect(css).toMatch(/\.row-end \{ flex: none; display: flex; flex-direction: column;/);
  });
});

describe("link rows and rows in a card", () => {
  it("a row that is a link is not underlined like a link in running text", () => {
    expect(css).toMatch(/li > a\.row \{ text-decoration: none; \} @media \(hover: hover\) \{ li > a\.row:hover \{ text-decoration: none; \} \}/); // #1661: hover only with a pointer
    // the running-text rule it overrides comes first, so the later, more specific rule wins
    expect(css.indexOf("p a, li a, .foot a")).toBeLessThan(css.indexOf("li > a.row { text-decoration: none; }"));
  });
  it("on small phones a row inside a card has 12 px padding and an 8 px gap (--sp-2, D7-9: a compact row rounds down)", () => {
    expect(css).toMatch(/@media \(max-width: 420px\) \{ \.card \.rows \.row \{ padding: var\(--sp-3\); gap: var\(--sp-2\); \} \}/);
  });
});

describe("Positions: the experiment tag is one word, as on Activity", () => {
  it("shows \"Experiment\" and keeps the sentence for the tooltip and screen readers", () => {
    const html = renderToStaticMarkup(<ExpTag text="Experiment: ten-year test being re-run" />);
    expect(html).toBe('<span class="row-tag" title="Experiment: ten-year test being re-run"><span aria-hidden="true">Experiment</span>'
      + '<span class="sr-only">Experiment: ten-year test being re-run</span></span>');
  });
  it("on the narrowest phones every row has 12 px padding and an 8 px gap (--sp-2, D7-9: a compact row rounds down)", () => {
    expect(css).toMatch(/@media \(max-width: 360px\) \{ \.row \{ padding: var\(--sp-3\); gap: var\(--sp-2\); \} \}/);
  });
});
