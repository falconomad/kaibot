// @vitest-environment jsdom
// Starting a saved profile (the Custom wizard's Review): nothing is saved again; Main queues kb_new_run with the profile's
// id, Side calls kb_side_run_start when side runs are live.
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { all, doing, mount, reducedMotionOn, settle, type, unmount } from "../a11y/dom";
import { StartFooter } from "./StartFooter";
import { useProfileStart, type ProfileStart } from "./useStart";

const rec = vi.hoisted(() => ({ save: vi.fn(), newRun: vi.fn(async () => ({ queued: true })), side: vi.fn(async () => ({ id: 1 })) }));
vi.mock("../lib/api", () => import("../pages/testkit-api"));
vi.mock("./rpc", async (orig) => {
  const real = await orig<typeof import("./rpc")>();
  const never = () => new Promise<never>(() => {});
  return { ...real, profilesRpc: { capabilities: never, list: never, runProfile: never, save: rec.save, newRun: rec.newRun, sideStart: rec.side } };
});

function Review({ id }: { id: number }) {
  const s = useProfileStart(() => {});
  return <StartFooter s={s} intent={{ kind: "custom", settings: {}, profileId: id }} />;
}
const caps = (side: boolean) => ({ version: 1, kinds: [], fields: [], always_on: [], side_runs: side });
const btn = (t: string) => all<HTMLButtonElement>("button").find((b) => b.textContent === t || b.textContent?.startsWith(`${t} · $`))!;

beforeEach(() => { reducedMotionOn(); rec.save.mockClear(); rec.newRun.mockClear(); rec.side.mockClear(); });
afterEach(async () => { await unmount(); });

describe("start a saved profile", () => {
  it("main: kb_new_run with the saved id, no save", async () => {
    await mount(<Review id={42} />, { seeds: [{ key: ["runs"], data: [] }, { key: ["profileCaps"], data: caps(false) }, { key: ["profiles"], data: [] },
      { key: ["health"], data: { heartbeat: [], pending_commands: [] } }] });
    await type("#pf-pot", "5000");
    await doing(() => { btn("Start as the main run").click(); });
    await settle();
    expect(rec.save).not.toHaveBeenCalled();
    expect(rec.newRun.mock.calls[0]).toEqual([5000, null, expect.any(String), 42, "none"]);
  });

  // the answer may come after the page: the red Main run must not stay chosen because of that; nor may a choice be undone
  const parts = (side: boolean, amount = 5000) => ({ amount, setAmount: () => {}, current: { id: 1 }, held: { stocks: 3, invested: 900 }, book: { data: null, isPending: false }, unread: false, waiting: null, sideLive: side, runsKnown: true, runs: { isError: false },
    start: { isPending: false, isError: false, mutate: vi.fn() } }) as unknown as ProfileStart;
  const Late = () => { const [live, setLive] = useState(false); return <><button type="button" onClick={() => setLive(!live)}>server</button><StartFooter s={parts(live)} intent={{ kind: "custom", settings: {}, profileId: 1 }} /></>; };
  const on = (t: string) => btn(t).getAttribute("aria-checked");
  it("side runs known late: the side run becomes the choice; it never goes to the main run by itself", async () => {
    await mount(<Late />, {});
    expect(on("Main run")).toBe("true");
    await doing(() => { btn("server").click(); });
    expect(on("Side run")).toBe("true");
    expect(btn("Start as a side run").disabled).toBe(false);
    await doing(() => { btn("server").click(); });
    expect(on("Side run")).toBe("true");
    expect(btn("Start as a side run").disabled).toBe(true);
  });
  it("side runs known late: the owner's own choice stays", async () => {
    await mount(<Late />, {});
    await doing(() => { btn("Main run").click(); });
    await doing(() => { btn("server").click(); });
    expect(on("Main run")).toBe("true");
  });
});
