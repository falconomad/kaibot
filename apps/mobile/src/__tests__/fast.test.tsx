// What keeps the app quick: formatters and stored values are made once, and a page is not drawn again for nothing.
import { act, render } from "@testing-library/react-native";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { memo, useState } from "react";
import { Text } from "react-native";
import { keepFormatters, keepStorage } from "../fast";
import { type Frame, RunProvider, useFrame } from "../run";
import { RUN, overview } from "../testkit/fixtures";

jest.mock("../webapi", () => ({ api: new Proxy({}, { get: () => jest.fn(() => new Promise(() => {})) }) }));

test("the same locale and options give the same formatter and the same words; one without a time zone is always new", () => {
  const made = jest.fn(), Real = Intl.DateTimeFormat;
  const Counted = function (l?: string, o?: Intl.DateTimeFormatOptions) { made(); return new Real(l, o); } as unknown as typeof Real; (Counted as { prototype: unknown }).prototype = Real.prototype;
  const Kept = keepFormatters(Counted as never, (l, o: Intl.DateTimeFormatOptions | undefined) => typeof l === "string" && !!o?.timeZone) as unknown as typeof Real;
  const ny = { timeZone: "America/New_York", hour: "2-digit", minute: "2-digit", hourCycle: "h23" } as const, at = new Date("2026-12-22T17:12:00Z");
  for (let i = 0; i < 50; i++) expect(new Kept("en-GB", { ...ny }).format(at)).toBe("12:12");
  expect(new Kept("en-GB", { ...ny, timeZone: "Europe/Berlin" }).format(at)).toBe("18:12");
  expect(made).toHaveBeenCalledTimes(2);
  new Kept(); new Kept(); new Kept("en-GB", { hour: "2-digit" }); expect(made).toHaveBeenCalledTimes(5);
  expect(new Kept("en-GB", ny)).toBeInstanceOf(Real);
});
test("storage is read once, written at once, and a refused write is not kept", () => {
  const db = new Map<string, string>(), get = jest.fn((k: string) => db.get(k) ?? null); let full = false;
  const s = keepStorage({ getItem: get, setItem: (k, v) => { if (full) throw new Error("full"); db.set(k, v); }, removeItem: (k) => { db.delete(k); }, clear: () => db.clear(), key: () => null, length: 0 });
  db.set("a", "1");
  for (let i = 0; i < 20; i++) { expect(s.getItem("a")).toBe("1"); expect(s.getItem("none")).toBeNull(); }
  expect(get).toHaveBeenCalledTimes(2);
  s.setItem("a", "2"); expect(db.get("a")).toBe("2"); expect(s.getItem("a")).toBe("2");
  full = true; expect(() => s.setItem("a", "3")).toThrow("full"); expect(s.getItem("a")).toBe("2"); full = false;
  s.removeItem("a"); expect(s.getItem("a")).toBeNull(); expect(db.has("a")).toBe(false);
  s.setItem("b", "1"); s.clear(); expect(s.getItem("b")).toBeNull();
});
test("a redraw above the pages, with the same answers, redraws no page and hands down the same frame", async () => {
  const drawn = jest.fn(), qc = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity, gcTime: Infinity } } });
  qc.setQueryData(["runs"], [RUN]); qc.setQueryData(["overview", RUN.id], overview());
  const Page = memo(function Page() { drawn(useFrame()); return <Text>page</Text>; });
  let again = () => {};
  const Above = () => { const [, set] = useState(0); again = () => set((n) => n + 1); return <RunProvider><Page /></RunProvider>; };
  const r = await render(<QueryClientProvider client={qc}><Above /></QueryClientProvider>);
  const n = drawn.mock.calls.length, first = drawn.mock.calls.at(-1)![0] as Frame; expect(first.ctx.run.id).toBe(RUN.id);
  for (let i = 0; i < 5; i++) await act(async () => again());
  expect(drawn).toHaveBeenCalledTimes(n);
  // a new answer does redraw it
  await act(async () => { qc.setQueryData(["overview", RUN.id], { ...overview(), pending_commands: [{ id: 1 }] }); await new Promise((r) => setTimeout(r, 20)); });
  expect(drawn.mock.calls.length).toBeGreaterThan(n); expect(drawn.mock.calls.at(-1)![0]).not.toBe(first);
  await r.unmount();
});
