import { describe, expect, it, vi } from "vitest";
import { Onboarding } from "./Onboarding";
import { bannedWords } from "../lib/words";
import { glitches, render, text } from "./testkit";

// F1 (#1911): the start page's states, rendered on the server (no clicks). The picker and its sheet are tested with
// clicks in Onboarding.dom.test.tsx.
vi.mock("../lib/api", () => import("./testkit-api"));

const at = { path: "/start", route: "/start" };
const caps = { version: 1, kinds: [], fields: [], always_on: [] };

describe("the start page's states", () => {
  it("loading: four card shapes, no picker yet", () => {
    const html = render(<Onboarding />, at);
    expect(html).toContain('aria-label="Loading the profiles"');
    expect(html.match(/pf-sk-card/g)).toHaveLength(4);
  });

  it("loaded: the picker, in words the content guide allows", () => {
    const html = render(<Onboarding />, { ...at, seeds: [{ key: ["runs"], data: [] }, { key: ["profileCaps"], data: caps }, { key: ["health"], data: { heartbeat: [], pending_commands: [] } }] });
    expect(text(html)).toContain("Start your first paper run");
    expect(text(html)).toContain("All four trade paper money only. You can add another profile later and run it side by side.");
    expect(glitches(html)).toEqual([]);
    expect(bannedWords(html)).toEqual([]);
  });

  it("error: the runs could not be read, with Try again", () => {
    const html = render(<Onboarding />, { ...at, seeds: [{ key: ["runs"], error: new Error("permission denied") }, { key: ["profileCaps"], data: caps }] });
    expect(text(html)).toContain("Try again");
    expect(text(html)).not.toContain("How much do you want to choose?");
  });
});
