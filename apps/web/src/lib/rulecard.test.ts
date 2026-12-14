import { describe, expect, it, vi } from "vitest";
vi.mock("./api", () => ({ optionalRpc: () => Promise.resolve(null) }));
import { ideasTestedFrom, ideasTestedLine } from "./rulecard";

describe("kb_rule_card ideas_tested (#1338 follow-up)", () => {
  it("a count after the registry copy", () => {
    const t = ideasTestedFrom({ ideas_tested: { count: 14, configurations: 1234, as_of: "2026-12-12T18:00:00Z", reason: null } });
    expect(ideasTestedLine(t)).toBe("This rule is 1 of 14 ideas tested in the programme (1,234 configurations)");
  });
  it("no count: not available yet, with the server's reason; never a number", () => {
    expect(ideasTestedLine(ideasTestedFrom({ ideas_tested: { count: null, configurations: null, reason: "The registry has not been copied." } })))
      .toBe("not available yet: The registry has not been copied");
    expect(ideasTestedLine(ideasTestedFrom(null))).toBe("not available yet");
    expect(ideasTestedLine(ideasTestedFrom({ ideas_tested: { count: "x" } }))).toBe("not available yet");
    expect(ideasTestedLine(ideasTestedFrom({ ideas_tested: { count: -1 } }))).toBe("not available yet");
  });
});
