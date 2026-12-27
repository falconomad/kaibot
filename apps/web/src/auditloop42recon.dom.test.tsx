// @vitest-environment jsdom
// Audit round 42: the same difference again, after the books agreed in between, is a new one.
import { expect, it, vi, afterEach } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { reconcileFrom } from "./lib/reconcile";
import { useReconcile } from "./lib/useReconcile";
const cmd = vi.hoisted(() => ({ calls: [] as unknown[], go: [] as (() => void)[] }));
vi.mock("./lib/api", () => ({ api: { command: (...a: unknown[]) => { cmd.calls.push(a); return new Promise((r) => cmd.go.push(() => r({ queued: true }))); } } }));
(globalThis as any).IS_REACT_ACT_ENVIRONMENT = true;
const gap = (o: number) => ({ kind: "quantity", symbol: "NVDA", ledger: 20, broker: 20 + o, offset: o });
const at = (d: object[], refused?: object) => reconcileFrom({ reconcile: { ok: !d.length, ts: "2026-12-16T15:00:00Z", diffs: d, refused } })!;
let r: ReturnType<typeof useReconcile>, root: Root; const c = new QueryClient();
const Box = ({ s, w }: { s: ReturnType<typeof at>; w: boolean }) => { r = useReconcile(s, true, w); return null; };
const put = (s: ReturnType<typeof at>, w = false) => act(async () => root.render(<QueryClientProvider client={c}><Box s={s} w={w} /></QueryClientProvider>));
const fillIn = async () => { await act(async () => r.setReason("checked it")); await act(async () => r.tick(true)); };
const start = () => { cmd.calls = []; cmd.go = []; root = createRoot(document.createElement("div")); };
afterEach(() => act(async () => root.unmount()));
const press = async () => { await act(async () => { r.send(); await new Promise((x) => setTimeout(x, 20)); }); };
it("the same difference again after it was cleared can be accepted again", async () => {
  start(); await put(at([gap(-2)])); await fillIn(); await press(); await act(async () => { cmd.go[0](); await new Promise((x) => setTimeout(x, 20)); });
  expect(r.sent).toBe(true); await put(at([gap(-2)]), true); expect(r.sent).toBe(true);
  await put(at([])); expect(r.sent).toBe(false);
  await put(at([gap(-2)])); await fillIn(); expect([r.sent, r.ready]).toEqual([false, true]);
});
