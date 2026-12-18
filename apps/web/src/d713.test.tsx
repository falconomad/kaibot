// D7-13 (#1680, polish_p3_v5.md): small structural accessibility fixes (Activity's page title: navmap.test.tsx).
import { describe, expect, it } from "vitest";
import SignInSrc from "./pages/SignIn.tsx?raw";
import SummarySrc from "./components/StockSummary.tsx?raw";

describe("D7-13", () => {
  it("every sign-in screen is inside a main landmark", () => {
    const outer = [...SignInSrc.matchAll(/<div className="center"[^>]*>/g)].map((m) => m[0]);
    expect(outer.length).toBeGreaterThan(0);
    for (const o of outer) expect(o).toContain('role="main"');
  });
  it("the position page's 'In plain words' is a card title (h2), not an h3 with no h2 before it", () => {
    expect(SummarySrc).toMatch(/<h2 id=\{id\} className="ss-h">In plain words<\/h2>/);
  });
});
