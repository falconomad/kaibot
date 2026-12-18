// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import { mount, unmount } from "../a11y/dom";
import { RuleTrack } from "./RuleTrack";

afterEach(async () => { await unmount(); });

describe("C7-4 (#1613): RuleTrack", () => {
  it("fills the current stage, says the next step and names the stage for screen readers", async () => {
    await mount(<RuleTrack state="passed" />);
    const items = [...document.querySelectorAll(".rule-track li")];
    expect(items.map((li) => li.className)).toEqual(["rt-done", "rt-done", "rt-now", "rt-next"]);
    expect(items[2].getAttribute("aria-current")).toBe("step");
    expect(document.querySelector(".rule-track")!.getAttribute("aria-label")).toBe("Where this rule stands");
    expect(document.body.textContent).toContain("Next: run it as a paper experiment. Nothing runs paper experiments yet");
    expect(items[2].textContent).toContain("(here now)");
  });
  it("compact: titles only, no next line", async () => {
    await mount(<RuleTrack state="draft" compact />);
    expect(document.querySelector(".rt-step")).toBeNull();
    expect(document.body.textContent).not.toContain("free");
  });
});
