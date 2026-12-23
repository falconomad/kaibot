// Audit 8, phones: a read that never answers, coming back to the app, the phone's own bar, dates and clock on this phone.
import { QueryClientProvider, focusManager, useMutation, useQuery } from "@tanstack/react-query";
import { act, fireEvent, screen, waitFor } from "@testing-library/react-native";
import { AppState, StyleSheet } from "react-native";
import * as edges from "react-native-safe-area-context";
import { InTabs } from "../ui/inTabs";
import { READ_MS, noReply } from "../patient";
import { createNativeClient } from "../supabase";
import { wireFocus } from "../net";
import { useOnce } from "../once";
import { makeQueryClient } from "../queries";
import { differs } from "../selfcheck";
import { keepFormatters } from "../fast";
import { draw } from "../testkit/render";
import { Screen } from "../ui/Screen";
import { codeDone, codeSent, codeWaits } from "../signin/step";
import { T } from "../ui/Text";
import { TypedConfirm } from "../ui/ConfirmSheet";
import { AppHeader } from "../ui/AppHeader";

const memory = () => { const m = new Map<string, string>(); return { getItem: async (k: string) => m.get(k) ?? null, setItem: async (k: string, v: string) => { m.set(k, v); }, removeItem: async (k: string) => { m.delete(k); } }; };
const session = (expires: number) => JSON.stringify({ access_token: "a", refresh_token: "r", token_type: "bearer", expires_in: 3600, expires_at: expires, user: { id: "u" } });
const clientWith = async (expires = Date.now() / 1000 + 3600) => { const s = memory(); await s.setItem("sb-x-auth-token", session(Math.round(expires))); return createNativeClient("https://x.supabase.co", "k", s); };
const never = () => new Promise<never>(() => {});

describe("PH8-1: a read that never answers", () => {
  const was = global.fetch;
  beforeEach(() => { jest.useFakeTimers(); });
  afterEach(() => { global.fetch = was; jest.useRealTimers(); });
  const settle = async (p: PromiseLike<{ error: { message: string } | null }>) => {
    let out: { error: { message: string } | null } | undefined;
    void Promise.resolve(p).then((x) => { out = x; });
    await jest.advanceTimersByTimeAsync(READ_MS - 100);
    const early = out;
    await jest.advanceTimersByTimeAsync(200);
    return { early, out };
  };
  test("no headers: it ends after 15 seconds, says so, and the request is given up", async () => {
    let signal: AbortSignal | null | undefined;
    global.fetch = jest.fn((_u, i?: RequestInit) => { signal = i?.signal; return never(); }) as never;
    const { early, out } = await settle((await clientWith()).rpc("kb_overview"));
    expect(early).toBeUndefined();
    expect(noReply(out!.error)).toBe(true);
    expect(signal?.aborted).toBe(true);
  });
  test("headers but no body: the same", async () => {
    global.fetch = jest.fn(async () => Object.assign(new Response("{}"), { text: never, json: never })) as never;
    expect(noReply((await settle((await clientWith()).rpc("kb_runs"))).out!.error)).toBe(true);
  });
  test("a sign-in whose renewal never answers does not hold the read, and nothing goes out without the owner's token", async () => {
    const asked: string[] = [];
    global.fetch = jest.fn((u) => { asked.push(String(u)); return never(); }) as never;
    const c = await clientWith(Date.now() / 1000 - 60);
    expect(noReply((await settle(c.rpc("kb_overview"))).out!.error)).toBe(true);
    await jest.advanceTimersByTimeAsync(120_000);
    expect(asked.some((u) => u.includes("/token"))).toBe(true);
    expect(asked.some((u) => u.includes("/rpc/"))).toBe(false);
  });
  test("an answer in time is the answer, and a command keeps its own limit", async () => {
    global.fetch = jest.fn(async () => new Response("7", { headers: { "content-type": "application/json" } })) as never;
    expect((await (await clientWith()).rpc("kb_x")).data).toBe(7);
    global.fetch = jest.fn(never) as never;
    let done = false;
    void (await clientWith()).rpc("kb_command").abortSignal(new AbortController().signal).then(() => { done = true; });
    await jest.advanceTimersByTimeAsync(READ_MS * 3);
    expect(done).toBe(false);
  });
  test("a page does not wait a second time for it", () => {
    const retry = makeQueryClient().getDefaultOptions().queries!.retry as (n: number, e: Error) => boolean;
    expect(retry(0, new Error("boom"))).toBe(true);
    expect(retry(1, new Error("boom"))).toBe(false);
    expect(retry(0, new Error("Network request failed: no answer within 15 seconds"))).toBe(false);
  });
});

test("PH8-2: back in the app, what is on screen is asked for again", async () => {
  let say: (s: string) => void = () => {};
  jest.spyOn(AppState, "addEventListener").mockImplementation(((_e: string, f: (s: string) => void) => { say = f; return { remove: jest.fn() }; }) as never);
  const off = wireFocus(), ask = jest.fn(async () => 1), qc = makeQueryClient();
  const Page = () => { useQuery({ queryKey: ["side"], queryFn: ask, staleTime: 0 }); return null; };
  await draw(<QueryClientProvider client={qc}><Page /></QueryClientProvider>);
  await waitFor(() => expect(ask).toHaveBeenCalledTimes(1));
  await act(async () => { say("inactive"); say("active"); }); // a look at the notifications is not leaving
  expect(ask).toHaveBeenCalledTimes(1);
  await act(async () => { say("background"); say("active"); });
  await waitFor(() => expect(ask).toHaveBeenCalledTimes(2));
  off(); qc.clear(); focusManager.setFocused(undefined);
});

describe("PH8-3: the phone's own bar", () => {
  const bottom = (id: string) => StyleSheet.flatten(screen.getByTestId(id).props.style).paddingBottom as number;
  beforeEach(() => { jest.spyOn(edges, "useSafeAreaInsets").mockReturnValue({ top: 0, bottom: 48, left: 0, right: 0 }); });
  test("a page without the tab bar keeps its button and its last line above it", async () => {
    const r = await draw(<Screen header="none" footer={<T>Next</T>}><T>x</T></Screen>);
    expect(bottom("screen-footer")).toBeGreaterThanOrEqual(48);
    await r.again(<Screen header="none"><T>x</T></Screen>);
    expect(StyleSheet.flatten(screen.getByTestId("screen-scroll").props.contentContainerStyle).paddingBottom).toBeGreaterThanOrEqual(48);
  });
  test("a page over or inside the tabs does not: the tab bar has that room", async () => {
    await draw(<InTabs.Provider value><Screen header="none" footer={<T>Next</T>}><T>x</T></Screen></InTabs.Provider>);
    expect(bottom("screen-footer")).toBeLessThan(20);
  });
});

describe("PH8-4: dates, clock and amounts on this phone", () => {
  test("they agree here", () => { expect(differs()).toEqual([]); });
  test("a phone that writes the Canadian day as 12/23/2026 still gives the day", () => {
    const odd = function (this: unknown, l?: string, o?: Intl.DateTimeFormatOptions) { return new Intl.DateTimeFormat(l === "en-CA" ? "en-US" : l, o); } as never;
    const Kept = keepFormatters(odd, () => true) as unknown as typeof Intl.DateTimeFormat, at = new Date("2026-12-23T12:00:00Z");
    expect(new Kept("en-CA", { timeZone: "America/New_York" }).format(at)).toBe("2026-12-23");
    expect(new Kept("en-CA", { timeZone: "America/New_York" }).format(at.getTime())).toBe("2026-12-23");
    expect(new Kept("en-CA", { timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit" }).format(at)).toBe("2026-12-23");
  });
  test("one that differs is named, and the line stands on every page while the buttons still work", async () => {
    const off = differs({ today: () => "23/12/2026" });
    expect(off).toHaveLength(3);
    expect(off[0]).toBe("day 23/12/2026 for 2026-12-23");
    await draw(<AppHeader run={false} odd={off} />);
    expect(screen.getByText(/market hours or amounts can be wrong here.*Pause buying and Sell everything still work.*day 23\/12\/2026 for 2026-12-23/)).toBeTruthy();
  });
});

describe("small ones", () => {
  test("PH8-6: a guard is released when the answer comes, also when the page no longer listens", async () => {
    let answer: () => void = () => {};
    const send = jest.fn(() => new Promise<void>((ok) => { answer = ok; }));
    let run: ReturnType<typeof useOnce>, m: { mutateAsync: () => Promise<void> };
    const Page = ({ on }: { on: boolean }) => { run = useOnce(); return on ? <Listens /> : null; };
    const Listens = () => { m = useMutation({ mutationFn: send }); return null; };
    const r = await draw(<Page on />);
    await act(async () => { run(() => m.mutateAsync()); run(() => m.mutateAsync()); });
    expect(send).toHaveBeenCalledTimes(1);
    await r.again(<Page on={false} />);
    await act(async () => { answer(); });
    await r.again(<Page on />);
    await act(async () => { run(() => m.mutateAsync()); });
    expect(send).toHaveBeenCalledTimes(2);
    await act(async () => { answer(); });
  });
  test("PH8-7: the typed words are gone when the question comes again", async () => {
    const ask = (open: boolean) => <TypedConfirm open={open} onClose={jest.fn()} title="Sure?" words="turn off" confirm="Save" keep="Keep" onConfirm={jest.fn()}><T>x</T></TypedConfirm>;
    const r = await draw(ask(true));
    await fireEvent.changeText(screen.getByLabelText("Type turn off to confirm"), "turn off");
    expect(screen.getByRole("button", { name: "Save" })).toBeEnabled();
    await r.again(ask(false));
    await r.again(ask(true));
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  });
  test("PH8-15: the step after the e-mail is still there when the phone ended the app, for an hour, and goes with the sign-in", async () => {
    const at = Date.now();
    await codeSent(" owner@example.com ");
    expect(await codeWaits(at + 59 * 60_000)).toBe("owner@example.com");
    expect(await codeWaits(at + 61 * 60_000)).toBeNull();
    await codeDone();
    expect(await codeWaits()).toBeNull();
  });
});
