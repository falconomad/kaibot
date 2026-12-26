// @vitest-environment jsdom
// Audit loop, round 15 (the phones': apps/mobile/src/__tests__/auditloop15.test.tsx).
import { act } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "./a11y/dom";
import type { Overview } from "./lib/api";
import { serverNow } from "./lib/serverclock";
import { shellFacts } from "./lib/shellstate";
import { tradingState } from "./lib/tradingstate";
import { Health as Safety } from "./pages/Safety";
import { ctxFor, emptyOverview, paperRun } from "./pages/testkit";
import { NOW, type Said, UNREAD, healthOf } from "./testkit.auditloop15";

vi.mock("./lib/api", async () => ({ ...(await import("./pages/testkit-api")), optionalRpc: async () => null }));
beforeEach(() => { reducedMotionOn(); localStorage.clear(); });
afterEach(async () => { await unmount(); vi.useRealTimers(); });
const at = (iso: string) => vi.useFakeTimers({ toFake: ["Date"], now: new Date(iso) });
const settle = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const link = { offline: false, dbDown: false, since: null };
const press = async (name: RegExp) => { await act(async () => { ([...document.querySelectorAll("button")].find((b) => name.test(b.textContent ?? "")) as HTMLElement).click(); }); await settle(); };
const ROW: Record<string, RegExp> = { account: /^\s*Paper account/, books: /^\s*Records and broker/ };

/** What the header, Home's strip and Safety say of one check-in. */
async function says(s: Said) {
  at(NOW);
  const run = paperRun({ id: 7, amount_usd: 10_000, status: s.status ?? "running", started_on: "2026-12-07" }), h = healthOf(s) as never as { events: never[]; heartbeat: never[] };
  const o = { ...emptyOverview(run), heartbeat: h.heartbeat, halts_today: s.halts ?? [] } as unknown as Overview, ts = tradingState(run, o, h.events, serverNow());
  const f = shellFacts({ run, o, book: undefined, events: h.events, link, stored: false, failed: false });
  expect(ts).toMatchObject({ tone: s.tone, needsYou: s.needsYou }); expect(ts.reason).toBe(s.line);
  expect(f.dot === "breach").toBe(!!s.red); expect(f.red.length > 0).toBe(!!s.red);
  await mount(<Safety />, { ctx: ctxFor(run, { overview: o, red: f.red, risk: f.risk, stops: f.stops, link }), seeds: [{ key: ["health"], data: h }, { key: ["runProfile", 7], data: { run_id: 7, profile: null } }] }); await settle();
  for (const t of s.page) expect(page()).toContain(t);
  if (s.never) expect(page() + JSON.stringify(f.risk)).not.toMatch(s.never);
  if (s.sheet) { await press(ROW[s.sheet[0]]); expect(page()).toContain(s.sheet[1]); if (s.sheet[2]) expect(page()).not.toMatch(s.sheet[2]); }
}
it.each(UNREAD)("R15-APP-1: $name", says);
