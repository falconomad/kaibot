import { describe, expect, it } from "vitest";
import { layoutNow } from "./useLayout";

const at = (w: number | null) => (q: string) => {
  const m = /(min|max)-width: (\d+)px/.exec(q);
  return { matches: w !== null && !!m && (m[1] === "min" ? w >= Number(m[2]) : w <= Number(m[2])) };
};

describe("P7-15 (#1678): one layout drawn", () => {
  it("phone up to 760 px, wide from 761 px, both when the browser cannot tell", () => {
    expect(layoutNow(at(390))).toBe("phone");
    expect(layoutNow(at(760))).toBe("phone");
    expect(layoutNow(at(761))).toBe("wide");
    expect(layoutNow(at(1440))).toBe("wide");
    expect(layoutNow(at(null))).toBe("both"); // neither matches (a test double)
    expect(layoutNow(undefined)).toBe("both");
  });
});
