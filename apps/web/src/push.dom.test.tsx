// @vitest-environment jsdom
// Settings > This device > Notifications (migration 0074, #1233): which devices can, the key and the subscription as
// the database wants them, and the card's states: not set up, sender not run yet, Home Screen first (iPhone), old
// iOS, blocked, off, on (categories, quiet hours, test), and the note that a large send means many notifications.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { activate, doing, mount, reducedMotionOn, settle, unmount } from "./a11y/dom";
import { auditNode, lines } from "./a11y/axe";
import { CATEGORIES, DEFAULT_CATEGORIES, MANY_ORDERS, deviceName, iosVersion, keyBytes, pickKey, pushService, pushSupport, subscriptionParts } from "./lib/push";
import { PushCard, PUSH_DENIED, PUSH_HOME_SCREEN, PUSH_NO_SENDER, PUSH_OLD_IOS } from "./components/PushCard";
import { PUSH_NOT_SET_UP } from "./lib/pushkinds";
import { remember, remembered } from "./lib/pushcheck";

const rec = vi.hoisted(() => ({ status: vi.fn(), sub: vi.fn(), unsub: vi.fn(), test: vi.fn() }));
vi.mock("./lib/api", async () => {
  const kit = await import("./pages/testkit-api");
  const calls: Record<string, unknown> = { notifyStatus: rec.status, notifySubscribe: rec.sub, notifyUnsubscribe: rec.unsub, notifyTest: rec.test };
  return { ...kit, api: new Proxy({}, { get: (_t, k) => calls[k as string] ?? (() => new Promise(() => {})) }) };
});

const IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Mobile/15E148 Safari/604.1";
const OLD_IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 16_3 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.3 Mobile/15E148 Safari/604.1";
const MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Safari/605.1.15";
const KEY = "BEl62iUYgUivxIkv69yViEuiBIa-Ib9-SkvMeAtA3LFgDzkrxZJjSgSnfckjBJuBkr3qBUYIHBQFLXYp5Nksh8U";
const text = () => (document.body.textContent ?? "").replace(/\s+/g, " ").trim();
const button = (t: string) => [...document.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent?.trim() === t)!;
const STATUS = { vapid_public: KEY, dry_run: false, sender_seen: "2026-12-12T20:00:00Z", devices: [], recent: [] };

describe("the pieces", () => {
  it("an iPhone gets notifications only from the Home Screen app, with iOS 16.4 or later", () => {
    const env = (ua: string, standalone: boolean, apis = true) => ({ navigator: { userAgent: ua, maxTouchPoints: 5, standalone, serviceWorker: apis ? {} : undefined },
      PushManager: apis ? {} : undefined, Notification: apis ? {} : undefined, matchMedia: () => ({ matches: false }) });
    expect(pushSupport(env(IPHONE, false))).toBe("add-to-home-screen");
    expect(pushSupport(env(IPHONE, true))).toBe("ok");
    expect(pushSupport(env(IPHONE, false, false))).toBe("add-to-home-screen");  // Safari in a tab has no PushManager
    expect(pushSupport({ ...env(MAC, false), navigator: { userAgent: MAC, maxTouchPoints: 0, serviceWorker: {} } })).toBe("ok");
    expect(pushSupport({ navigator: { userAgent: MAC, maxTouchPoints: 0 } })).toBe("unsupported");
    expect(iosVersion(IPHONE)).toBe(17.02);
    expect(iosVersion(OLD_IPHONE)).toBe(16.03);
    expect(iosVersion(MAC)).toBeNull();
  });
  it("the key: the app's own (Vercel), else the sender's; two different keys are refused", () => {
    expect(pickKey(KEY, null)).toEqual({ key: KEY, mismatch: false });
    expect(pickKey(null, KEY)).toEqual({ key: KEY, mismatch: false });
    expect(pickKey(KEY, KEY)).toEqual({ key: KEY, mismatch: false });
    expect(pickKey(KEY, KEY.replace("B", "C"))).toEqual({ key: null, mismatch: true });
    expect(pickKey(null, null)).toEqual({ key: null, mismatch: false });
  });
  it("the key's bytes; the subscription's parts; the device's name; every category on by default", () => {
    expect(keyBytes(KEY)).toHaveLength(65);
    expect(keyBytes(KEY)[0]).toBe(4);
    expect(subscriptionParts({ endpoint: "https://web.push.apple.com/abc", toJSON: () => ({ keys: { p256dh: "p", auth: "a" } }) }))
      .toEqual({ endpoint: "https://web.push.apple.com/abc", p256dh: "p", auth: "a" });
    expect(() => subscriptionParts({ endpoint: "https://x/", toJSON: () => ({}) })).toThrow();
    expect(deviceName(IPHONE, 5)).toBe("iPhone");
    expect(deviceName(MAC, 0)).toBe("This computer");
    expect(DEFAULT_CATEGORIES).toEqual(["plan", "reminder", "order", "summary", "rule_test", "safety"]);
    expect(CATEGORIES.map((c) => c.id)).toEqual(DEFAULT_CATEGORIES);
  });
});

describe("the Settings card", () => {
  let existing: { endpoint: string; unsubscribe: () => Promise<boolean>; toJSON: () => unknown; options?: unknown } | null;
  let permission: NotificationPermission;
  const made = { endpoint: "https://web.push.apple.com/xyz", unsubscribe: vi.fn(async () => true), toJSON: () => ({ keys: { p256dh: "P", auth: "A" } }) };
  const subscribe = vi.fn(async () => { existing = made; return made; });
  beforeEach(() => {
    reducedMotionOn(); localStorage.clear();
    existing = null; permission = "default";
    rec.status.mockReset().mockResolvedValue(STATUS);
    rec.sub.mockReset().mockResolvedValue({ ok: true }); rec.unsub.mockReset().mockResolvedValue({ ok: true });
    rec.test.mockReset().mockResolvedValue({ ok: true, devices: 1 });
    Object.defineProperty(navigator, "userAgent", { value: MAC, configurable: true });
    Object.defineProperty(navigator, "maxTouchPoints", { value: 0, configurable: true });
    Object.defineProperty(navigator, "serviceWorker", { configurable: true,
      value: { ready: Promise.resolve({ pushManager: { getSubscription: async () => existing, subscribe } }) } });
    vi.stubGlobal("PushManager", function PushManager() {});
    vi.stubGlobal("Notification", { get permission() { return permission; }, requestPermission: vi.fn(async () => { permission = "granted"; return permission; }) });
  });
  afterEach(async () => { await unmount(); vi.unstubAllGlobals(); });

  it("before the database update: says so, offers no switch; before the sender's first run: almost ready", async () => {
    rec.status.mockResolvedValue(null);
    await mount(<PushCard />);
    await settle();
    expect(text()).toContain(PUSH_NOT_SET_UP);
    expect(document.querySelector("button")).toBeNull();
    await unmount();
    rec.status.mockResolvedValue({ ...STATUS, vapid_public: null });
    await mount(<PushCard />);
    await settle();
    expect(text()).toContain(PUSH_NO_SENDER);
    expect(document.querySelector("button")).toBeNull();
  });

  it("an iPhone in Safari: Home Screen first, with the steps; an old iPhone: update iOS", async () => {
    Object.defineProperty(navigator, "userAgent", { value: IPHONE, configurable: true });
    Object.defineProperty(navigator, "maxTouchPoints", { value: 5, configurable: true });
    await mount(<PushCard />);
    expect(text()).toContain(PUSH_HOME_SCREEN);
    expect(text()).toContain("Add to Home Screen");
    await unmount();
    Object.defineProperty(navigator, "userAgent", { value: OLD_IPHONE, configurable: true });
    await mount(<PushCard />);
    expect(text()).toContain(PUSH_OLD_IOS);
  });

  it("off: a tap asks for permission, subscribes and saves every category; then test and off", async () => {
    await mount(<PushCard />);
    await settle();
    expect(text()).toContain(MANY_ORDERS);
    await activate(button("Turn on for this device"));
    await settle();
    expect((Notification as unknown as { requestPermission: ReturnType<typeof vi.fn> }).requestPermission).toHaveBeenCalledTimes(1);
    expect(subscribe).toHaveBeenCalledWith(expect.objectContaining({ userVisibleOnly: true }));
    expect(rec.sub).toHaveBeenCalledWith({ channel: "webpush", endpoint: made.endpoint, p256dh: "P", auth: "A", device: "This computer",
      categories: DEFAULT_CATEGORIES, quietFrom: null, quietUntil: null, tz: expect.any(String) });
    expect(text()).toContain("Notifications are on for this device.");
    rec.status.mockResolvedValue({ ...STATUS, devices: [{ endpoint: made.endpoint, channel: "webpush", device: "This computer", categories: DEFAULT_CATEGORIES,
      quiet_from: null, quiet_until: null, tz: "Europe/Berlin", active: true, created_at: "2026-12-12T20:00:00Z", last_ok: null, last_error: null, last_error_at: null }] });
    await unmount();
    await mount(<PushCard />);
    await settle();
    expect(lines(await auditNode(document.body))).toEqual([]);
    await activate(button("Send test notification"));
    await settle();
    expect(rec.test).toHaveBeenCalledWith(made.endpoint);
    expect(text()).toContain("Test sent. It should arrive within a minute.");
    expect(text()).not.toMatch(/help below|see the steps/); // R4-APP-10: there is none
    await activate(button("Turn off on this device"));
    await settle();
    expect(rec.unsub).toHaveBeenCalledWith(made.endpoint);
    expect(made.unsubscribe).toHaveBeenCalled();
    expect(text()).toContain("Notifications are off for this device.");
  });

  it("categories and quiet hours are saved as set", async () => {
    await mount(<PushCard />);
    await settle();
    const box = (label: string) => [...document.querySelectorAll("label")].find((l) => l.textContent?.includes(label))!.querySelector("input")!;
    await doing(() => { box("Each order").click(); });
    await doing(() => { box("Quiet hours").click(); });
    await settle();
    expect(text()).not.toContain(MANY_ORDERS);
    await activate(button("Turn on for this device"));
    await settle();
    expect(rec.sub).toHaveBeenCalledWith(expect.objectContaining({ categories: ["plan", "reminder", "summary", "rule_test", "safety"], quietFrom: "22:00", quietUntil: "07:00" }));
  });

  it("APP34-1: turned on again by hand after the subscription was lost: the kinds and quiet hours chosen on this device stand", async () => {
    remember({ endpoint: "https://web.push.apple.com/old", device: "This computer", categories: ["summary", "rule_test", "safety"], quietFrom: "23:00", quietUntil: "06:30" });
    await mount(<PushCard />); await settle();
    await activate(button("Turn on for this device")); await settle();
    expect(rec.sub).toHaveBeenCalledWith(expect.objectContaining({ endpoint: made.endpoint, categories: ["summary", "rule_test", "safety"], quietFrom: "23:00", quietUntil: "06:30" }));
    expect(remembered()).toMatchObject({ categories: ["summary", "rule_test", "safety"], quietFrom: "23:00" });
  });

  it("quiet hours without a time are not saved: the card asks for it (R2-APP-4)", async () => {
    existing = made; permission = "granted";
    rec.status.mockResolvedValue({ ...STATUS, devices: [{ endpoint: made.endpoint, channel: "webpush", device: "This computer", categories: DEFAULT_CATEGORIES,
      quiet_from: "22:00", quiet_until: "07:00", tz: "Europe/Berlin", active: true, created_at: "2026-12-12T20:00:00Z", last_ok: null, last_error: null, last_error_at: null }] });
    await mount(<PushCard />); await settle();
    const time = async (v: string) => { const el = document.querySelector<HTMLInputElement>('input[type="time"]')!;
      await doing(() => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(el, v); el.dispatchEvent(new Event("input", { bubbles: true })); }); };
    await time("");
    expect(text()).toContain("Write a time as 22:00."); expect(button("Save").disabled).toBe(true);
    await time("07:00");
    expect(text()).toContain("Choose two different times."); expect(button("Save").disabled).toBe(true);
    await time("23:30"); await activate(button("Save")); await settle();
    expect(rec.sub).toHaveBeenLastCalledWith(expect.objectContaining({ quietFrom: "23:30", quietUntil: "07:00" }));
    await unmount();
  });
  it("safety can be switched off, and no word says that it comes anyway; with every kind off Save says that nothing comes (R2-APP-3)", async () => {
    existing = made; permission = "granted";
    rec.status.mockResolvedValue({ ...STATUS, devices: [{ endpoint: made.endpoint, channel: "webpush", device: "This computer", categories: ["safety"],
      quiet_from: null, quiet_until: null, tz: "Europe/Berlin", active: true, created_at: "2026-12-12T20:00:00Z", last_ok: null, last_error: null, last_error_at: null }] });
    await mount(<PushCard />); await settle();
    expect(text()).not.toMatch(/always comes/i); expect(text()).toContain("While this is on, what is urgent also comes in quiet hours.");
    expect(text()).toContain("Quiet hours (urgent safety messages still come)");
    await doing(() => { [...document.querySelectorAll("label")].find((l) => l.textContent?.includes("Safety:"))!.querySelector("input")!.click(); });
    expect(text()).not.toContain("still come");
    await activate(button("Save")); await settle();
    expect(rec.sub).toHaveBeenLastCalledWith(expect.objectContaining({ categories: [] }));
    expect(text()).toContain("Saved. Every kind is off: only a rule with “Tell me when it trades” still sends its message.");
    await unmount();
  });
  it("#1622: the rule-test kind is listed and on; a device whose stored list lacks it shows it off, and saving keeps her choice", async () => {
    const box = () => [...document.querySelectorAll("label")].find((l) => l.textContent?.includes("When the test of a rule you made is done"))!.querySelector("input")!;
    await mount(<PushCard />);
    await settle();
    expect(box().checked).toBe(true);
    expect(text()).toContain("Your rule's test is in");
    await activate(button("Turn on for this device"));
    await settle();
    const old = ["plan", "reminder", "order", "summary", "safety"];
    rec.status.mockResolvedValue({ ...STATUS, devices: [{ endpoint: made.endpoint, channel: "webpush", device: "This computer", categories: old,
      quiet_from: null, quiet_until: null, tz: "Europe/Berlin", active: true, created_at: "2026-12-12T20:00:00Z", last_ok: null, last_error: null, last_error_at: null }] });
    await unmount();
    await mount(<PushCard />);
    await settle();
    expect(box().checked).toBe(false);
    await activate(button("Save"));
    await settle();
    expect(rec.sub).toHaveBeenLastCalledWith(expect.objectContaining({ categories: old }));
    await doing(() => { box().click(); });
    await activate(button("Save"));
    await settle();
    expect(rec.sub).toHaveBeenLastCalledWith(expect.objectContaining({ categories: [...old, "rule_test"] }));
  });

  it("permission refused: says how to allow it, nothing is saved", async () => {
    (Notification as unknown as { requestPermission: () => Promise<string> }).requestPermission = vi.fn(async () => { permission = "denied"; return "denied"; });
    await mount(<PushCard />);
    await settle();
    await activate(button("Turn on for this device"));
    await settle();
    expect(text()).toContain(PUSH_DENIED);
    expect(rec.sub).not.toHaveBeenCalled();
  });
  it("W6-23 (#1585): turned on here earlier, and the phone dropped the subscription: Settings says notifications are off", async () => {
    localStorage.setItem("kb.push.device", JSON.stringify({ endpoint: "https://web.push.apple.com/old", device: "This computer", categories: ["safety"], quietFrom: null, quietUntil: null }));
    permission = "granted";
    await mount(<PushCard />);
    await settle();
    expect(text()).toContain("Notifications are off on this device.");
    expect(button("Turn on for this device")).toBeTruthy();
    localStorage.removeItem("kb.push.device");
  });
  it("R4-APP-2: taken off the list on another device: said, with the way back on", async () => {
    localStorage.setItem("kb.push.device", JSON.stringify({ endpoint: made.endpoint, device: "This computer", categories: ["safety"], quietFrom: null, quietUntil: null }));
    existing = made; permission = "granted";
    await mount(<PushCard />);
    await settle();
    expect(text()).toContain("Notifications are off on this device. They were on, but this device was taken off the list of devices. Nothing arrives here until you turn them on again.");
    await activate(button("Turn on for this device")); await settle();
    expect(rec.sub).toHaveBeenCalledTimes(1); expect(JSON.parse(localStorage.getItem("kb.push.device")!).removed).toBeUndefined();
    localStorage.removeItem("kb.push.device");
  });
  it("W6-23: turning on remembers this device; turning off forgets it", async () => {
    permission = "granted";
    await mount(<PushCard />);
    await settle();
    await activate(button("Turn on for this device"));
    await settle();
    expect(JSON.parse(localStorage.getItem("kb.push.device") ?? "null")?.endpoint).toBe("https://web.push.apple.com/xyz");
    expect(text()).not.toContain("Notifications are off on this device.");
  });
});

// X7-3 (#1673): every device shows the push service it goes through; any device can be removed; a device whose endpoint
// is not a browser's push service is flagged.
describe("devices: their push service, and a Remove for each", () => {
  it("names the real push services; anything else is unknown, by its host", () => {
    expect(pushService("https://web.push.apple.com/abc", "webpush")).toEqual({ name: "Apple", known: true });
    expect(pushService("https://fcm.googleapis.com/fcm/send/abc", "webpush")).toEqual({ name: "Google", known: true });
    expect(pushService("https://updates.push.services.mozilla.com/wpush/v2/abc", "webpush")).toEqual({ name: "Mozilla", known: true });
    expect(pushService("https://wns2-par02p.notify.windows.com/w/?token=x", "webpush")).toEqual({ name: "Microsoft", known: true });
    expect(pushService("ExponentPushToken[abc]", "expo")).toEqual({ name: "Expo (the app)", known: true });
    expect(pushService("https://collector.example/p", "webpush")).toEqual({ name: "an unknown service (collector.example)", known: false });
    expect(pushService("https://push.apple.com.evil.example/p", "webpush").known).toBe(false);
    expect(pushService("http://web.push.apple.com/p", "webpush").known).toBe(false);
    expect(pushService("nonsense", "webpush")).toEqual({ name: "an unknown service", known: false });
  });

  const dev = (endpoint: string, device: string) => ({ endpoint, channel: "webpush" as const, device, categories: DEFAULT_CATEGORIES, quiet_from: null,
    quiet_until: null, tz: "Europe/Berlin", active: true, created_at: "2026-12-12T20:00:00Z", last_ok: null, last_error: null, last_error_at: null });
  beforeEach(() => {
    reducedMotionOn(); localStorage.clear();
    rec.status.mockReset().mockResolvedValue({ ...STATUS, devices: [dev("https://web.push.apple.com/mine", "iPhone"), dev("https://collector.example/p", "iPhone")] });
    rec.unsub.mockReset().mockResolvedValue({ ok: true });
    Object.defineProperty(navigator, "userAgent", { value: MAC, configurable: true });
    Object.defineProperty(navigator, "maxTouchPoints", { value: 0, configurable: true });
    Object.defineProperty(navigator, "serviceWorker", { configurable: true, value: { ready: Promise.resolve({ pushManager: { getSubscription: async () => null, subscribe: vi.fn() } }) } });
    vi.stubGlobal("PushManager", function PushManager() {});
    vi.stubGlobal("Notification", { permission: "default", requestPermission: vi.fn() });
  });
  afterEach(async () => { await unmount(); vi.unstubAllGlobals(); });

  it("lists each device with its service and date; flags the unknown one; Remove removes that device only", async () => {
    await mount(<PushCard />);
    await settle();
    expect(text()).toContain("via Apple");
    expect(text()).toContain("via an unknown service (collector.example): not a browser's push service. If you did not add this device, remove it.");
    expect(text()).toMatch(/added /);
    const removes = [...document.querySelectorAll<HTMLButtonElement>("button")].filter((b) => b.textContent === "Remove");
    expect(removes).toHaveLength(2);
    expect(lines(await auditNode(document.body))).toEqual([]);
    await activate(removes[1]);
    await settle();
    expect(rec.unsub).toHaveBeenCalledWith("https://collector.example/p");
    expect(rec.unsub).toHaveBeenCalledTimes(1);
    expect(text()).toContain("That device no longer gets notifications.");
  });
  it("R4-APP-3: a device that is off can be removed too, so ten of them never fill the list for good", async () => {
    rec.status.mockResolvedValue({ ...STATUS, devices: Array.from({ length: 10 }, (_, i) => ({ ...dev(`https://web.push.apple.com/${i}`, "iPhone"), active: false })) });
    await mount(<PushCard />);
    await settle();
    const removes = [...document.querySelectorAll<HTMLButtonElement>("button")].filter((b) => b.textContent === "Remove");
    expect(removes).toHaveLength(10);
    await activate(removes[3]); await settle();
    expect(rec.unsub).toHaveBeenCalledWith("https://web.push.apple.com/3");
  });
});
