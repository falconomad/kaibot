// @vitest-environment jsdom
// Audit loop, round 21 (the phones': apps/mobile/src/__tests__/auditloop21.test.tsx). R21-APP-3: a second press between the answer and the next page.
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { all, doing, mount, q, reducedMotionOn, settle, type, unmount } from "./a11y/dom";
import { Sheet } from "./components/Sheet";
import { StartFooter } from "./profiles/StartFooter";
import { useProfileStart } from "./profiles/useStart";
import { useBuilder } from "./profiles/builder/useBuilder";
import { forgetDrafts } from "./profiles/builder/drafts";
import { builderCaps } from "./profiles/builder/testkit-builder";
import { profileWith } from "./profiles/custom/testkit-custom";

const rec = vi.hoisted(() => ({ newRun: vi.fn(async (..._a: unknown[]): Promise<unknown> => ({ queued: true })), side: vi.fn(async (..._a: unknown[]): Promise<unknown> => ({ id: 1 })), save: vi.fn() }));
vi.mock("./lib/api", () => import("./pages/testkit-api"));
vi.mock("./profiles/rpc", async (orig) => { const never = () => new Promise<never>(() => {}); return { ...(await orig<object>()), profilesRpc: { capabilities: never, list: async () => [], runProfile: never, newRun: rec.newRun, sideStart: rec.side } }; });
vi.mock("./profiles/custom/profilesRpc", () => ({ profilesRpc: { save: rec.save, trials: async () => [] } }));
beforeEach(() => { reducedMotionOn(); rec.newRun.mockClear(); rec.side.mockClear(); rec.save.mockClear(); });
afterEach(async () => { await unmount(); });

const btn = (t: RegExp) => all<HTMLButtonElement>("button").find((b) => t.test(b.textContent!))!;
const press = async (t: RegExp) => { await doing(() => { btn(t).click(); }); await settle(); };

describe("R21-APP-3: a start is sent once, also while the next page is still on its way", () => {
  const left = vi.fn();
  function Start() { const s = useProfileStart(left); return <StartFooter s={s} intent={{ kind: "custom", settings: {}, profileId: 42 }} />; }
  const seeds = [{ key: ["runs"], data: [] }, { key: ["profileCaps"], data: { version: 1, kinds: [], fields: [], always_on: [], side_runs: true } }, { key: ["profiles"], data: [] }, { key: ["health"], data: { heartbeat: [], pending_commands: [] } }];
  it.each([["Side run", rec.side, 2], ["Main run", rec.newRun, 2]] as const)("%s: no answer leaves the button live with the same key; an answer ends it", async (role, call, key) => {
    left.mockClear(); call.mockRejectedValueOnce(new Error("No answer came within 20 seconds."));
    await mount(<Start />, { seeds }); await type("#pf-pot", "5000"); await press(new RegExp(`^${role}$`));
    await press(/^Start as/); expect(call).toHaveBeenCalledTimes(1); expect(left).not.toHaveBeenCalled();
    expect(btn(/^Start as/).disabled).toBe(false);
    await press(/^Start as/); expect(call).toHaveBeenCalledTimes(2); expect(call.mock.calls[1][key]).toBe(call.mock.calls[0][key]);
    expect(left).toHaveBeenCalledTimes(1);
    const go = q<HTMLButtonElement>(".pf-foot .primary")!; expect(go.disabled).toBe(true); expect(go.textContent).toBe("Queuing…");
    await type("#pf-pot", "6000"); await doing(() => { go.click(); }); await settle();
    expect(call).toHaveBeenCalledTimes(2);
  });
});

describe("R21-APP-3: what else could be sent twice", () => {
  it("a sheet that is closing takes no press: its command was answered", async () => {
    window.matchMedia = ((m: string) => ({ matches: false, media: m, addEventListener() {}, removeEventListener() {} })) as unknown as typeof window.matchMedia;
    const send = vi.fn();
    function Page() { const [open, setOpen] = useState(true); return <Sheet open={open} onClose={() => {}} title="Make it the main run?"><button type="button" onClick={() => { send(); setOpen(false); }}>Replace</button></Sheet>; }
    await mount(<Page />); await doing(() => { btn(/Replace/).click(); });
    expect(q(".sheet-root.leaving")).toBeTruthy(); await doing(() => { btn(/Replace/).click(); });
    expect(send).toHaveBeenCalledTimes(1);
  });
  it("a saved rule is not saved again before its page opens", async () => {
    forgetDrafts(); rec.save.mockImplementation(async (a: { p_settings: object; p_name: string }) => ({ ...profileWith(a.p_settings as never, { id: 7, name: a.p_name, version: 1 }), saved: true, level_change_queued: false }));
    const caps = builderCaps(), done = vi.fn();
    function Page() { const x = useBuilder({ caps, draftKey: "abcdefgh", now: null, s: "review", add: null, wide: false, move: () => {}, done }); return <button type="button" disabled={x.cannotSave} onClick={x.c.save}>Save rule</button>; }
    await mount(<Page />); await settle(10); await press(/Save rule/); await settle(10);
    expect(done).toHaveBeenCalledTimes(1); await press(/Save rule/); expect(rec.save).toHaveBeenCalledTimes(1);
  });
});
