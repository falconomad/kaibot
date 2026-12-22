// What a start may touch, against migrations 0103 and 0108: a run plays its profile's newest version, and saving onto a
// profile in use changes that run (kb_profile_save queues set_level). So a start reuses only an identical, free profile.
import { describe, expect, it, vi } from "vitest";
import { freeName, profileFor } from "./useStart";
import { profileErrorWords } from "./errors";
import type { Profile, SideRun } from "./types";

vi.mock("../lib/api", () => import("../pages/testkit-api"));

const p = (id: number, level: string, active: number | null = null, name = `Guided ${id}`): Profile => ({ id, kind: "guided", name, version: 1, settings: { level }, effective: { level },
  nets_off: [], market_filter_off: false, active_run_id: active, created_at: "", updated_at: "" });
const side = (profile: number, status: SideRun["status"] = "active") => ({ status, profile: { id: profile } }) as SideRun;

describe("the profile a start uses", () => {
  it("other settings never reuse a profile: a new one is saved instead", () => {
    expect(profileFor([p(3, "balanced", 1)], "guided", { level: "aggressive" }, "side")).toBeNull();
    expect(profileFor([p(3, "balanced", 1)], "guided", { level: "aggressive" }, "main")).toBeNull();
    expect(profileFor([p(3, "balanced")], "flexible", { level: "balanced" }, "main")).toBeNull();
  });
  it("a side run never shares the main run's profile, nor another side run's", () => {
    expect(profileFor([p(3, "balanced", 1), p(4, "balanced")], "guided", { level: "balanced" }, "side")!.id).toBe(4);
    expect(profileFor([p(3, "balanced", 1)], "guided", { level: "balanced" }, "side")).toBeNull();
    expect(profileFor([p(4, "balanced")], "guided", { level: "balanced" }, "side", [side(4)])).toBeNull();
    expect(profileFor([p(4, "balanced")], "guided", { level: "balanced" }, "side", [side(4, "stopped")])!.id).toBe(4);
  });
  it("a new main run may restart the same profile, but not one a side run plays", () => {
    expect(profileFor([p(3, "balanced", 1)], "guided", { level: "balanced" }, "main")!.id).toBe(3);
    expect(profileFor([p(4, "balanced")], "guided", { level: "balanced" }, "main", [side(4)])).toBeNull();
  });
  it("names stay unique, case ignored", () => {
    expect(freeName("Guided", [])).toBe("Guided");
    expect(freeName("Guided", [p(1, "balanced", null, "guided"), p(2, "balanced", null, "Guided 2")])).toBe("Guided 3");
  });
});

describe("the server's refusals (0103, 0108)", () => {
  it.each([
    [{ code: "23505", hint: "name", message: "another profile has this name" }, "another profile already has this name"],
    [{ code: "23505", message: "idempotency key already used" }, "idempotency key already used"],
    [{ code: "55000", message: "this side run is over" }, "this side run is over"],
    [{ code: "55000", message: "this side run was already made the main run" }, "this side run was already made the main run"],
    [{ code: "55000", hint: "profile", message: "x" }, "this profile already has a side run"],
    [{ code: "54000", message: "at most 5 side runs at once" }, "at most 5 side runs at once"],
    [{ code: "54000", message: "at most 20 profiles" }, "you have 20 profiles, the most there can be: delete one in Settings, under Runs and profiles"],
    [{ code: "55000", message: "a run uses this profile: stop it first" }, "a run uses this profile: stop it first"],
    [{ code: "22023", hint: "amount", message: "x" }, "the pot must be $1,000 to $100,000"],
    [{ code: "KB428", hint: "replace main run", message: "x" }, "type replace main run to confirm"],
    [{ code: "KB428", hint: "net_auto_halts,pass_cap", message: "x" }, "a safety net is off: confirm with the two words turn off"],
  ])("%o", (e, words) => { expect(profileErrorWords(e)).toBe(words); });
});
