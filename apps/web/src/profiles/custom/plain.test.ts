// Owner, 22 Dec 2026, 18:59: "this background is a bit too much": no settings group carries a coloured fill, not even the
// safety nets while one is off. The warning is in the chip, the amber count, the badge and the words.
import { expect, it } from "vitest";
import custom from "./custom.css?raw";
import profiles from "../profiles.css?raw";

it("a group's card, the net's risk line and the review's panels stay on the plain surface", () => {
  const rules = [...`${custom}\n${profiles}`.replace(/\/\*[\s\S]*?\*\//g, "").matchAll(/([^{}]+)\{([^{}]*)\}/g)]
    .filter((m) => /\.(cp-acc|cp-mid|cp-sum|cp-g-\w+|cp-risk|cp-panel|cp-warncard|pf-gcard)(?![\w-])/.test(m[1]) && !/\.pf-chip|::|\bi\b/.test(m[1]));
  expect(rules.length).toBeGreaterThan(8);
  for (const [, name, body] of rules) for (const b of body.matchAll(/background(?:-color|-image)?:\s*([^;]+)/g)) {
    expect(`${name.trim()}: ${b[1]}`).not.toMatch(/gradient|--fill-|-tint|--pf-/);
  }
});
