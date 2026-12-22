import { describe, expect, it } from "vitest";
import { levelChangeVia } from "./levelchange";
import type { RunProfile } from "./types";

const rp = (kind: "default" | "guided" | "flexible" | "custom", archived = false): RunProfile => ({ run_id: 1, profile: { id: 4, kind, name: "x", archived,
  started_version: 1, current_version: 2, pending: true, current: { settings: { level: "balanced" }, effective: {}, nets_off: [], market_filter_off: false } } });

describe("levelChangeVia (F2 #1912)", () => {
  it("a run from before profiles, or no answer, keeps the set_level command", () => {
    expect(levelChangeVia(null).kind).toBe("command");
    expect(levelChangeVia({ run_id: 1, profile: null }).kind).toBe("command");
    expect(levelChangeVia(rp("guided", true)).kind).toBe("command");
  });
  it("kaibo default is locked; Guided, Flexible and Custom save the profile", () => {
    expect(levelChangeVia(rp("default")).kind).toBe("locked");
    for (const k of ["guided", "flexible", "custom"] as const) expect(levelChangeVia(rp(k)).kind).toBe("profile");
  });
  it("Custom with a net off goes to its settings page: a save there asks for the typed turn off (KB428)", () => {
    const r = rp("custom"); r.profile!.current.nets_off = ["pass_cap"];
    expect(levelChangeVia(r)).toEqual({ kind: "settings", id: 4 });
  });
});
