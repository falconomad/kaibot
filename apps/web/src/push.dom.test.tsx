// @vitest-environment jsdom
// Web push on this device (decision 28, #1233): which devices can, the key and the subscription as the database wants
// them, and the Settings card's states: not set up, home screen first (iPhone), blocked, off, on.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { activate, mount, q, reducedMotionOn, settle, unmount } from "./a11y/dom";
import { auditNode, lines } from "./a11y/axe";
import { DEFAULT_KINDS, deviceName, keyBytes, pushSupport, subscriptionParts } from "./lib/push";
import { PUSH_DENIED, PUSH_HOME_SCREEN, PUSH_NOT_SET_UP, PushCard } from "./components/PushCard";

const rec = vi.hoisted(() => ({ list: vi.fn(), sub: vi.fn(), unsub: vi.fn() }));
vi.mock("./lib/api", async () => {
  const kit = await import("./pages/testkit-api");
  const calls: Record<string, unknown> = { pushList: rec.list, pushSubscribe: rec.sub, pushUnsubscribe: rec.unsub };
  return { ...kit, api: new Proxy({}, { get: (_t, k) => calls[k as string] ?? (() => new Promise(() => {})) }) };
});

const IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Mobile/15E148 Safari/604.1";
const MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Safari/605.1.15";
const KEY = "BEl62iUYgUivxIkv69yViEuiBIa-Ib9-SkvMeAtA3LFgDzkrxZJjSgSnfckjBJuBkr3qBUYIHBQFLXYp5Nksh8U";
const text = () => (document.body.textContent ?? "").replace(/\s+/g, " ").trim();
const button = (t: string) => [...document.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent?.trim() === t)!;

describe("the pieces", () => {
  it("an iPhone gets notifications only from the home-screen app", () => {
    const env = (ua: string, standalone: boolean, apis = true) => ({ navigator: { userAgent: ua, maxTouchPoints: 5, standalone, serviceWorker: apis ? {} : undefined },
      PushManager: apis ? {} : undefined, Notification: apis ? {} : undefined, matchMedia: () => ({ matches: false }) });
    expect(pushSupport(env(IPHONE, false))).toBe("add-to-home-screen");
    expect(pushSupport(env(IPHONE, true))).toBe("ok");
    expect(pushSupport({ ...env(MAC, false), navigator: { userAgent: MAC, maxTouchPoints: 0, serviceWorker: {} } })).toBe("ok");
    expect(pushSupport({ navigator: { userAgent: MAC, maxTouchPoints: 0 } })).toBe("unsupported");
  });
  it("the key's bytes; the subscription's parts; the device's name", () => {
    expect(keyBytes(KEY)).toHaveLength(65);
    expect(keyBytes(KEY)[0]).toBe(4); // an uncompressed P-256 point
    expect(subscriptionParts({ endpoint: "https://web.push.apple.com/abc", toJSON: () => ({ keys: { p256dh: "p", auth: "a" } }) }))
      .toEqual({ endpoint: "https://web.push.apple.com/abc", p256dh: "p", auth: "a" });
    expect(() => subscriptionParts({ endpoint: "https://x/", toJSON: () => ({}) })).toThrow();
    expect(deviceName(IPHONE, 5)).toBe("iPhone");
    expect(deviceName(MAC, 0)).toBe("This computer");
    expect(DEFAULT_KINDS).toEqual(["halt", "books_differ", "engine_offline", "missed_send"]);
  });
});

describe("the Settings card", () => {
  let existing: { endpoint: string; unsubscribe: () => Promise<boolean>; toJSON: () => unknown } | null;
  let permission: NotificationPermission;
  const subscribe = vi.fn(async () => { existing = made; return made; });
  const made = { endpoint: "https://fcm.googleapis.com/wp/xyz", unsubscribe: vi.fn(async () => true), toJSON: () => ({ keys: { p256dh: "P", auth: "A" } }) };
  beforeEach(() => {
    reducedMotionOn();
    existing = null; permission = "default";
    rec.list.mockReset().mockResolvedValue([]); rec.sub.mockReset().mockResolvedValue({ ok: true }); rec.unsub.mockReset().mockResolvedValue({ ok: true });
    Object.defineProperty(navigator, "userAgent", { value: MAC, configurable: true });
    Object.defineProperty(navigator, "serviceWorker", { configurable: true,
      value: { ready: Promise.resolve({ pushManager: { getSubscription: async () => existing, subscribe } }) } });
    vi.stubGlobal("PushManager", function PushManager() {});
    vi.stubGlobal("Notification", { get permission() { return permission; }, requestPermission: vi.fn(async () => { permission = "granted"; return permission; }) });
  });
  afterEach(async () => { await unmount(); vi.unstubAllGlobals(); });

  it("without the owner's key, or before the database update: says what is missing, offers no switch", async () => {
    await mount(<PushCard keyB64="" />);
    expect(text()).toContain(PUSH_NOT_SET_UP);
    expect(q("button")).toBeNull();
    await unmount();
    rec.list.mockResolvedValue(null);
    await mount(<PushCard keyB64={KEY} />);
    await settle();
    expect(text()).toContain(PUSH_NOT_SET_UP);
  });

  it("an iPhone in a browser tab: home screen first", async () => {
    Object.defineProperty(navigator, "userAgent", { value: IPHONE, configurable: true });
    Object.defineProperty(navigator, "maxTouchPoints", { value: 5, configurable: true });
    await mount(<PushCard keyB64={KEY} />);
    expect(text()).toContain(PUSH_HOME_SCREEN);
    Object.defineProperty(navigator, "maxTouchPoints", { value: 0, configurable: true });
  });

  it("off: a tap asks for permission, subscribes with the key and saves the device with the default kinds; then off again", async () => {
    await mount(<PushCard keyB64={KEY} />);
    await settle();
    await activate(button("Turn on for this device"));
    await settle();
    expect((Notification as unknown as { requestPermission: ReturnType<typeof vi.fn> }).requestPermission).toHaveBeenCalledTimes(1);
    expect(subscribe).toHaveBeenCalledWith(expect.objectContaining({ userVisibleOnly: true }));
    expect(rec.sub).toHaveBeenCalledWith({ endpoint: made.endpoint, p256dh: "P", auth: "A", kinds: DEFAULT_KINDS, device: "This computer" });
    expect(text()).toContain("Notifications are on for this device.");
    expect(lines(await auditNode(document.body))).toEqual([]);
    await activate(button("Turn off on this device"));
    await settle();
    expect(rec.unsub).toHaveBeenCalledWith(made.endpoint);
    expect(made.unsubscribe).toHaveBeenCalled();
    expect(text()).toContain("Notifications are off for this device.");
  });

  it("permission refused: says how to allow it, nothing is saved", async () => {
    (Notification as unknown as { requestPermission: () => Promise<string> }).requestPermission = vi.fn(async () => { permission = "denied"; return "denied"; });
    await mount(<PushCard keyB64={KEY} />);
    await settle();
    await activate(button("Turn on for this device"));
    await settle();
    expect(text()).toContain(PUSH_DENIED);
    expect(rec.sub).not.toHaveBeenCalled();
  });
});
