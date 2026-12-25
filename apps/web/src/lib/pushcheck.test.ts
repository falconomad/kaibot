// W6-23 (#1585): a dropped or replaced subscription is noticed and sent again, or said.
import { afterEach, describe, expect, it, vi } from "vitest";
const rpc = vi.hoisted(() => ({ unsub: vi.fn(async (_e: string) => ({ ok: true })), sub: vi.fn(async (_a: unknown) => ({ ok: true })), status: vi.fn(async (_e: unknown): Promise<unknown> => null) }));
vi.mock("./api", () => ({ api: { notifyUnsubscribe: rpc.unsub, notifySubscribe: rpc.sub, notifyStatus: rpc.status } }));
import { OFF_REMOVED } from "./pushkinds";
import { OFF_BLOCKED, OFF_DROPPED, checkPush, decide, offReason, pushSignOut, remember, remembered, type Remembered } from "./pushcheck";

const mem: Remembered = { endpoint: "https://push.example/a", device: "iPhone", categories: ["safety"], quietFrom: null, quietUntil: null };
const row = (endpoint: string, active = true) => ({ endpoint, active }) as never;

describe("W6-23: the start-up check", () => {
  it("never turned on here: nothing to do", () => {
    expect(decide({ remembered: null, permission: "granted", endpoint: null, devices: [] })).toEqual({ kind: "none" });
  });
  it("the same endpoint, active in the database: fine", () => {
    expect(decide({ remembered: mem, permission: "granted", endpoint: mem.endpoint, devices: [row(mem.endpoint)] })).toEqual({ kind: "ok" });
  });
  it("the browser has a new endpoint the database does not know: send it", () => {
    expect(decide({ remembered: mem, permission: "granted", endpoint: "https://push.example/b", devices: [row(mem.endpoint)] }))
      .toEqual({ kind: "resend", endpoint: "https://push.example/b" });
  });
  it("no subscription any more, permission still granted: subscribe again", () => {
    expect(decide({ remembered: mem, permission: "granted", endpoint: null, devices: [row(mem.endpoint)] })).toEqual({ kind: "resubscribe" });
  });
  it("the sender marked this endpoint gone: a fresh subscription", () => {
    expect(decide({ remembered: mem, permission: "granted", endpoint: mem.endpoint, devices: [row(mem.endpoint, false)] }))
      .toEqual({ kind: "resubscribe", drop: true });
  });
  it("permission withdrawn, or no subscription and no permission: off, with why", () => {
    expect(decide({ remembered: mem, permission: "denied", endpoint: mem.endpoint, devices: [] })).toEqual({ kind: "off", why: OFF_BLOCKED });
    expect(decide({ remembered: mem, permission: "default", endpoint: null, devices: [] })).toEqual({ kind: "off", why: OFF_DROPPED });
  });
});

describe("R4-APP-2: a device that was taken off the list stays off", () => {
  afterEach(() => { vi.unstubAllGlobals(); rpc.sub.mockClear(); });
  it("its own address is not on the list, nor is the new one it may have: removed, whatever its permission", () => {
    for (const endpoint of [mem.endpoint, "https://push.example/b", null])
      expect(decide({ remembered: mem, permission: "granted", endpoint, devices: [row("https://push.example/other")] })).toEqual({ kind: "off", why: OFF_REMOVED });
    expect(decide({ remembered: mem, permission: "granted", endpoint: mem.endpoint, devices: null })).toEqual({ kind: "ok" }); // the list is not known
  });
  it("the check sends nothing, ends the browser's subscription and says why; the next ones do not even ask; turned on here, it is on", async () => {
    const store = new Map<string, string>(), ended = vi.fn(async () => true);
    vi.stubGlobal("localStorage", { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => { store.set(k, v); }, removeItem: (k: string) => { store.delete(k); } });
    vi.stubGlobal("Notification", { permission: "granted" });
    let endpoint = mem.endpoint;
    vi.stubGlobal("navigator", { serviceWorker: { ready: Promise.resolve({ pushManager: { getSubscription: async () => ({ endpoint, unsubscribe: ended, toJSON: () => ({ keys: { p256dh: "p", auth: "a" } }) }) } }) } });
    remember(mem);
    rpc.status.mockResolvedValue({ devices: [row("https://push.example/other")], vapid_public: null });
    expect(await checkPush()).toBe("off");
    expect(ended).toHaveBeenCalledTimes(1); expect(offReason()).toBe(OFF_REMOVED);
    endpoint = "https://push.example/b"; // the browser changed the address since
    expect(await checkPush()).toBe("off"); expect(rpc.status).toHaveBeenCalledTimes(1); expect(rpc.sub).not.toHaveBeenCalled(); expect(offReason()).toBe(OFF_REMOVED);
    remember({ ...mem, endpoint }); expect(offReason()).toBeNull(); // what "Turn on" does
    rpc.status.mockResolvedValue({ devices: [row(endpoint)], vapid_public: null });
    expect(await checkPush()).toBe("ok");
  });
});

describe("W6-31 (#1599): sign-out turns this device's notifications off", () => {
  afterEach(() => { vi.unstubAllGlobals(); });
  it("unsubscribes in the database and in the browser, and forgets the device", async () => {
    const ended = vi.fn(async () => true);
    const store = new Map<string, string>([["kb.push.device", JSON.stringify(mem)]]);
    vi.stubGlobal("localStorage", { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => { store.set(k, v); }, removeItem: (k: string) => { store.delete(k); } });
    vi.stubGlobal("navigator", { serviceWorker: { ready: Promise.resolve({ pushManager: { getSubscription: async () => ({ endpoint: "https://push.example/a", unsubscribe: ended }) } }) } });
    await pushSignOut();
    expect(rpc.unsub).toHaveBeenCalledWith("https://push.example/a");
    expect(ended).toHaveBeenCalled();
    expect(store.has("kb.push.device")).toBe(false);
  });
});

describe("#1622: a kind added after this device was set up", () => {
  const storage = (v?: unknown) => {
    const m = new Map<string, string>(v ? [["kb.push.device", JSON.stringify(v)]] : []);
    vi.stubGlobal("localStorage", { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, x: string) => m.set(k, x), removeItem: (k: string) => m.delete(k) });
  };
  afterEach(() => { vi.unstubAllGlobals(); });
  it("settings saved before it: the new kind is on, and what was off stays off", () => {
    storage({ ...mem, categories: ["plan", "safety"] });
    expect(remembered()).toEqual({ ...mem, categories: ["plan", "safety", "rule_test"] });
  });
  it("settings saved with it: turned off stays off, on is not doubled", () => {
    storage();
    remember({ ...mem, categories: ["plan", "safety"] });
    expect(remembered()).toEqual({ ...mem, categories: ["plan", "safety"] });
    remember({ ...mem, categories: ["rule_test"] });
    expect(remembered()!.categories).toEqual(["rule_test"]);
  });
});
