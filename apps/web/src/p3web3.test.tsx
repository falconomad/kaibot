// Audit 5 P3 items done by lane web3 (#1333 a b c, #1334 c, #1336 e g).
import { describe, expect, it, vi } from "vitest";
import css from "./app.css?raw";
import shellSrc from "./components/Shell.tsx?raw";
import { procState } from "./pages/Safety";
import { LOOK, steps } from "./lib/helpwords";
import { UNKNOWN_STOPS } from "./lib/stopfacts";
import { MOTION_WORDS } from "./lib/settingsview";
import { SoldList } from "./pages/Positions";
import { ErrorState } from "./components/States";
import { render, text } from "./pages/testkit";
import { parseSold } from "./lib/multiday";

vi.mock("./lib/api", () => import("./pages/testkit-api"));
vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });

describe("audit 5 P3", () => {
  it("#1334 c: a process's state in words, the code kept in the tooltip", () => {
    expect(procState("market_closed")).toBe("Market closed");
    expect(procState("waiting")).toBe("Waiting");
    expect(procState("new_state")).toBe("New state");
    expect(procState(undefined)).toBe("—");
  });
  it("#1333 a: a sold holding's row: date, then reason; result in $ and %", () => {
    const sold = parseSold([{ rule: "trend_momentum", symbol: "BIIB", opened_session: "2026-11-18", closed_session: "2026-12-09", qty: 9, avg_cost: 251.48,
      exit_px: 301.11, pnl_usd: 446.69, dividends: 0, days_held: 21, reason: "gap" }]);
    const t = text(render(<SoldList sold={sold} />));
    expect(t).toContain("BIIB Wed 9 Dec · a big daily move · held 21 days · 9 shares +$446.69 +19.7%");
  });
  it("#1334 f g h: How kaibo decides is one path of seven marks, and step 3 names the live rule's limits, not a daily stop", () => {
    expect(steps(UNKNOWN_STOPS)).toHaveLength(LOOK.length);
    const s3 = steps(UNKNOWN_STOPS)[2].p.join(" ");
    expect(s3).not.toMatch(/daily stop/);
    expect(s3).toContain("how far the book may fall from its peak");
  });
  it("#1335 c: 'Reduce motion', not a second 'Pause' beside 'Pause buying'", () => {
    expect(MOTION_WORDS.title).toBe("Reduce motion");
  });
  it("#1336 d: a statement timeout reads as slow, not unreachable; the server's sentence sits behind Details", () => {
    const html = render(<ErrorState what="Home" error={new Error("canceling statement due to statement timeout")} retry={() => {}} />);
    expect(text(html)).toContain("kaibo's database is slow to answer.");
    expect(text(html)).not.toContain("Can't reach");
    expect(html).toMatch(/<details class="state-detail"><summary>Details<\/summary>/);
  });
  it("#1336 e: no button inside a link on the shell's 'No runs yet'", () => {
    expect(shellSrc).not.toMatch(/<Link[^>]*><button/);
  });
  it("#1336 g: one phone breakpoint (760 px), no 720 px", () => {
    expect(css).not.toContain("max-width: 720px");
  });
});

describe("S7-13 (#1679): an empty state says what comes next", () => {
  it("a mark, the sentence, the next step with its time, and one link", async () => {
    const { Empty } = await import("./components/States");
    const html = render(<Empty next="Next: weekly orders Wed 15:50 ET" action={<a href="/rule">What the rule does ›</a>}>Nothing yet.</Empty>);
    expect(html).toContain('class="empty-mark"');
    expect(text(html)).toBe("Nothing yet. Next: weekly orders Wed 15:50 ET What the rule does ›");
    expect(render(<Empty>Nothing yet.</Empty>)).not.toContain("empty-next");
  });
});
