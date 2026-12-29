// @vitest-environment jsdom
// R13-APP-1, second look: every place that must know that this page lost its connection is held here by what the page says, so a
// dropped prop fails (the phones': apps/mobile/src/__tests__/lostlink.test.tsx).
import { act, memo, useState, type ComponentProps } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { client, doing, mount, reducedMotionOn, settle, unmount } from "./a11y/dom";
import { Starting } from "./components/HomeLow";
import { HomeStatus } from "./components/StatusRows";
import type { Overview } from "./lib/api";
import { NOT_APPLIED_AFTER_MS } from "./lib/rule";
import { shellFacts } from "./lib/shellstate";
import { useLevelChange } from "./lib/useLevelChange";
import { Live as Home, loadLow } from "./pages/Home";
import { Onboarding } from "./pages/Onboarding";
import { Rule } from "./pages/Rule";
import { Health as Safety } from "./pages/Safety";
import { ctxFor, emptyOverview, paperRun } from "./pages/testkit";
import { LINKS, LOST_AT, STARTS, lostHealth } from "./testkit.lostlink";

const asked = vi.hoisted(() => ({ level: [] as { offline: boolean; lost?: boolean }[] }));
vi.mock("./lib/api", async () => {
  const kit = await import("./pages/testkit-api"), never = () => new Promise<never>(() => {});
  return { ...kit, optionalRpc: async () => null, api: new Proxy({}, { get: (_t, k) => (k === "command" ? async () => ({ queued: true }) : never) }) };
});
vi.mock("./lib/useLevelChange", async (orig) => {
  const real = await orig<typeof import("./lib/useLevelChange")>();
  return { ...real, useLevelChange: (p: Parameters<typeof real.useLevelChange>[0]) => { asked.level.push(p); return real.useLevelChange(p); } };
});
beforeEach(() => { reducedMotionOn(); localStorage.clear(); asked.level = []; vi.useFakeTimers({ toFake: ["Date"], now: new Date(LOST_AT) }); });
afterEach(async () => { await unmount(); vi.useRealTimers(); });
const RUN = paperRun({ id: 7, amount_usd: 10_000, started_on: "2026-12-07" }), PROFILE = { key: ["runProfile", 7], data: { run_id: 7, profile: null } };
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const press = async (name: RegExp) => { await doing(() => { const b = [...document.querySelectorAll("button")].find((x) => name.test(x.textContent ?? "")); if (!b) throw new Error(`no button ${name}`); b.click(); }); await settle(); };
/** The page three minutes after its last answer. */
function ctx(link: (typeof LINKS)[number]["link"], run = RUN, over: Partial<Overview> = {}) {
  const o = { ...emptyOverview(run), heartbeat: lostHealth().heartbeat, ...over } as unknown as Overview, f = shellFacts({ run, o, book: undefined, link, stored: false, failed: false });
  return ctxFor(run, { overview: o, link, risk: f.risk, red: f.red, stops: f.stops });
}

it.each(LINKS)("Safety, both sheets: $name", async ({ link, lost }) => {
  await mount(<Safety />, { ctx: ctx(link), seeds: [{ key: ["health"], data: lostHealth() }, PROFILE] }); await settle();
  await press(/^\s*Trade-halt list/);
  expect(page().includes("so whether the list is being read is not known here")).toBe(lost); expect(page().includes("is not running, so the list is not being read")).toBe(!lost);
  await press(/^\s*Records and broker/); await settle();
  expect(page().includes("gets no news of kaibo now, so nothing can be accepted")).toBe(lost); expect(page().includes("Start it, then come back")).toBe(!lost);
});
it.each(LINKS)("Rule: $name", async ({ link, lost, rule }) => {
  await mount(<Rule />, { ctx: ctx(link), seeds: [PROFILE] });
  expect(page()).toContain(rule); if (lost) expect(page()).not.toMatch(/is not running now|When kaibo is back/);
  expect(asked.level.at(-1)).toMatchObject({ offline: true, lost });
});

const Level = ({ lost }: { lost: boolean }) => {
  const o = { ...emptyOverview(RUN), segments: [] } as unknown as Overview, [offline, setOffline] = useState(false), [, again] = useState(0);
  const c = useLevelChange({ run: RUN, overview: o, offline, lost: offline && lost, onSent: () => {} });
  return <><button onClick={() => c.cmd.mutate("aggressive")}>send</button><button onClick={() => setOffline(true)}>cut</button><button onClick={() => again((n) => n + 1)}>look</button><p>{`step ${c.step}`}</p></>;
};
it.each([[true, "step sent", "step sent"], [false, "step offline", "step not_applied"]])("a level change on its way when the connection is lost (%s) is neither waiting for an engine that is off nor refused", async (lost, first, later) => {
  await mount(<Level lost={lost} />, { ctx: ctx(LINKS[0].link), seeds: [PROFILE] });
  await press(/^send$/); expect(page()).toContain("step sent");
  await press(/^cut$/); expect(page()).toContain(first);
  vi.setSystemTime(Date.now() + NOT_APPLIED_AFTER_MS + 1_000); await press(/^look$/); expect(page()).toContain(later);
});

it("the first run: an answer older than a check-in may be says nothing about the engine", async () => {
  const waits = (age: number) => ({ heartbeat: [{ process: "engine", ts: new Date(Date.now() - age).toISOString(), detail: { state: "idle" } }], pending_commands: [{ kind: "new_run", ts: new Date(Date.now() - age).toISOString() }] });
  await mount(<Onboarding />, { path: "/start", route: "/start", seeds: [{ key: ["runs"], data: [] }, { key: ["profileCaps"], data: null }, { key: ["profiles"], data: [] }, { key: ["health"], data: waits(100_000) }] });
  expect(page()).toContain("The engine is not running now.");
  await act(async () => { client.setQueryData(["health"], waits(100_001), { updatedAt: Date.now() - 100_000 }); }); await settle();
  expect(page()).toContain("This page can't see right now whether the engine is running."); expect(page()).not.toContain("The engine is not running now");
});

it.each(STARTS)("Home's banner: $name", async ({ link, status, pending, says, never }) => {
  await loadLow();
  const run = paperRun({ id: 7, amount_usd: 5_000, status: status as "running", started_on: status === "scheduled" ? null : "2026-12-07" });
  await mount(<Home />, { ctx: ctx(link, run, { pending_commands: pending } as never), seeds: [] }); await settle();
  expect(page()).toContain(says); expect(page()).not.toMatch(never);
});
it("the banner itself still tells an engine that is off", async () => {
  await mount(<Starting run={RUN} overview={ctx(LINKS[0].link, RUN, { pending_commands: STARTS[0].pending } as never).overview!} unseen={false} />);
  expect(page()).toContain("its last heartbeat is more than 90 seconds old");
});

type Props = ComponentProps<typeof HomeStatus>;
it.each([["checking", "kaibo is not running", false], ["lost", "Connection lost", true]] as const)("Home's rows are drawn again when only the chip's `%s` changes", async (key, head, after) => {
  let set: (p: Props) => void = () => {};
  const Harness = memo(function Harness({ first }: { first: Props }) { const [p, s] = useState(first); set = s; return <HomeStatus {...p} />; });
  const chip = (on: boolean) => ({ asleep: false, note: "No check-in since 18:28", text: "Connection lost", [key]: on }), base: Props = { run: RUN, overview: emptyOverview(RUN), risk: undefined, engineLive: false, book: undefined, engine: chip(!after) };
  await mount(<Harness first={base} />); expect(page()).not.toContain(head);
  await act(async () => { set({ ...base, engine: chip(after) }); }); expect(page()).toContain(head);
});
