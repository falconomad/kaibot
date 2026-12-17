import { describe, expect, it } from "vitest";
import { oneLine, plainLineProblem, plainLineWords } from "./plainLine";

describe("plain one-line texts (X7-1, #1671)", () => {
  it.each(["Momentum >> value in calm markets", "Tech <<core>>", "Leaders keep leading.\n\n## How it is judged",
    "line\tbreak", "use `code`", "# Heading", "- a list item", "  * starred"])("refuses %j as the server does (0096)", (t) => {
    expect(plainLineProblem(t)).not.toBeNull();
  });
  it.each(["Steady leaders keep leading.", "Momentum > value; -5% dips recover", "Tech #1 picks", "12-month leaders, monthly", ""])(
    "keeps %j", (t) => expect(plainLineProblem(t)).toBeNull());
  it("turns line breaks and tabs into spaces as typed or pasted", () => {
    expect(oneLine("a\nb\r\n\tc")).toBe("a b c");
  });
  it("says it in words", () => {
    expect(plainLineWords("“Why should this work?”", "A >> B")).toBe("“Why should this work?” must be without << or >>.");
    expect(plainLineWords("The name", "ok")).toBeNull();
  });
});
