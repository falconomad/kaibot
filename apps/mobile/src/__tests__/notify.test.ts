// Notifications: only the installed Android app registers, only after a tap, only with the web's function; a tap opens a
// page of the app and nothing else.
import { AppState, Platform } from "react-native";

const mockConst = { expoConfig: { extra: { eas: { projectId: "p1" } } } as unknown, executionEnvironment: "standalone", easConfig: null };
jest.mock("expo-constants", () => ({ __esModule: true, default: mockConst, ExecutionEnvironment: { StoreClient: "storeClient" } }));
const mockListeners: ((r: unknown) => void)[] = [];
const mockN = {
  AndroidImportance: { MAX: 5 }, requestPermissionsAsync: jest.fn(async () => ({ status: "granted" })), getPermissionsAsync: jest.fn(async () => ({ status: "granted" })),
  setNotificationChannelAsync: jest.fn(async () => null), getExpoPushTokenAsync: jest.fn(async () => ({ data: "ExponentPushToken[a]" })), setNotificationHandler: jest.fn(),
  getLastNotificationResponse: jest.fn((): unknown => null), clearLastNotificationResponse: jest.fn(), addNotificationResponseReceivedListener: jest.fn((f: (r: unknown) => void) => { mockListeners.push(f); return { remove: jest.fn() }; }),
};
const mockLoaded = jest.fn();
jest.mock("expo-notifications", () => { mockLoaded(); return mockN; });
const mockApi = { notifySubscribe: jest.fn(async (_: unknown): Promise<unknown> => ({ ok: true })), notifyUnsubscribe: jest.fn(async (_: string) => ({ ok: true })), notifyStatus: jest.fn(async (_: unknown): Promise<unknown> => ({ devices: [] })) };
jest.mock("../webapi", () => ({ api: mockApi }));
// after the stand-ins above have their values
// eslint-disable-next-line @typescript-eslint/no-require-imports
const { leave, onTap, pageOf, recheck, saved, startCheck, turnOff, turnOn, where } = require("../notify") as typeof import("../notify");

const phone = Platform.OS === "android" ? describe : describe.skip, iphone = Platform.OS === "ios" ? describe : describe.skip;
beforeEach(() => { jest.clearAllMocks(); localStorage.clear(); mockConst.executionEnvironment = "standalone"; });

iphone("on an iPhone", () => {
  test("not possible for free: nothing is asked, loaded or sent", async () => {
    expect(where()).toBe("iphone");
    expect(await turnOn()).toEqual({ ok: false, why: "failed" });
    onTap(jest.fn());
    expect(mockLoaded).not.toHaveBeenCalled();
    expect(mockApi.notifySubscribe).not.toHaveBeenCalled();
  });
});
phone("on Android", () => {
  test("Expo Go: not possible, and the package is not loaded", async () => {
    mockConst.executionEnvironment = "storeClient";
    expect(where()).toBe("expo-go");
    expect((await turnOn()).ok).toBe(false);
    expect(mockLoaded).not.toHaveBeenCalled();
  });
  test("a tap registers this phone with the web's function; turning off takes it out again", async () => {
    expect(await turnOn()).toEqual({ ok: true, endpoint: "ExponentPushToken[a]" });
    expect(mockN.getExpoPushTokenAsync).toHaveBeenCalledWith({ projectId: "p1" });
    expect(mockApi.notifySubscribe).toHaveBeenCalledWith({ channel: "expo", endpoint: "ExponentPushToken[a]", p256dh: null, auth: null, device: "Android phone",
      categories: ["plan", "reminder", "order", "summary", "rule_test", "safety"], quietFrom: null, quietUntil: null, tz: expect.any(String) });
    await turnOff();
    expect(mockApi.notifyUnsubscribe).toHaveBeenCalledWith("ExponentPushToken[a]");
    expect(saved()).toBeNull();
  });
  test("refused by the owner, or not in the database yet: nothing is remembered", async () => {
    mockN.requestPermissionsAsync.mockResolvedValueOnce({ status: "denied" });
    expect(await turnOn()).toEqual({ ok: false, why: "denied" });
    mockApi.notifySubscribe.mockResolvedValueOnce(null);
    expect(await turnOn()).toEqual({ ok: false, why: "not-set-up" });
    expect(saved()).toBeNull();
  });
  test("at start: a phone that never turned them on is not touched; a lost or new address is sent again with its choices", async () => {
    expect(await recheck()).toBe("none");
    expect(mockN.getExpoPushTokenAsync).not.toHaveBeenCalled();
    await turnOn({ categories: ["safety"], quietFrom: "22:00", quietUntil: "07:00" });
    mockApi.notifyStatus.mockResolvedValueOnce({ devices: [{ endpoint: "ExponentPushToken[a]", active: true }] });
    expect(await recheck()).toBe("ok");
    mockN.getExpoPushTokenAsync.mockResolvedValueOnce({ data: "ExponentPushToken[b]" });
    mockApi.notifyStatus.mockResolvedValueOnce({ devices: [{ endpoint: "ExponentPushToken[a]", active: true }] }); // the old address is still on the list
    expect(await recheck()).toBe("sent");
    expect(mockApi.notifySubscribe).toHaveBeenLastCalledWith(expect.objectContaining({ endpoint: "ExponentPushToken[b]", categories: ["safety"], quietFrom: "22:00", quietUntil: "07:00" }));
    expect(mockApi.notifyUnsubscribe).toHaveBeenCalledWith("ExponentPushToken[a]");
    expect(mockN.requestPermissionsAsync).toHaveBeenCalledTimes(1);
  });
  test("R4-APP-2: taken off the list on another device: it stays off, also with a new address, until she turns it on here", async () => {
    await turnOn({ categories: ["safety"], quietFrom: null, quietUntil: null });
    mockApi.notifySubscribe.mockClear();
    mockApi.notifyStatus.mockResolvedValueOnce({ devices: [{ endpoint: "https://web.push.apple.com/abc", active: true }] });
    expect(await recheck()).toBe("off");
    mockN.getExpoPushTokenAsync.mockResolvedValueOnce({ data: "ExponentPushToken[b]" });
    expect(await recheck()).toBe("off");
    expect(mockApi.notifySubscribe).not.toHaveBeenCalled();
    expect(saved()).toMatchObject({ removed: true });
    mockN.getExpoPushTokenAsync.mockResolvedValue({ data: "ExponentPushToken[a]" });
    expect((await turnOn()).ok).toBe(true); expect(saved()!.removed).toBeUndefined();
    mockApi.notifyStatus.mockResolvedValueOnce({ devices: [{ endpoint: "ExponentPushToken[a]", active: false }] }); // the push service gave it up: sent again, as before
    expect(await recheck()).toBe("sent");
  });
  describe("R25-APP-2: the phone travelled, so its quiet hours follow its clock", () => {
    const here = { zone: "America/New_York" }, A = "ExponentPushToken[a]", tick = async () => { for (let i = 0; i < 20; i++) await Promise.resolve(); };
    const known = (over: object = {}) => ({ devices: [{ endpoint: A, active: true, categories: ["plan", "safety"], quiet_from: "22:00", quiet_until: "07:00", tz: "Europe/Berlin", ...over }] });
    beforeEach(async () => { here.zone = "America/New_York"; jest.spyOn(Intl.DateTimeFormat.prototype, "resolvedOptions").mockImplementation(() => ({ timeZone: here.zone }) as Intl.ResolvedDateTimeFormatOptions); await turnOn(); mockApi.notifySubscribe.mockClear(); });
    afterEach(() => { jest.restoreAllMocks(); });
    test("another zone than the database has: sent once, with the kinds and the quiet hours that stand there", async () => {
      mockApi.notifyStatus.mockResolvedValueOnce(known());
      expect(await recheck()).toBe("sent");
      expect(mockApi.notifySubscribe.mock.calls).toEqual([[{ channel: "expo", endpoint: A, p256dh: null, auth: null, device: "Android phone", categories: ["plan", "safety"], quietFrom: "22:00", quietUntil: "07:00", tz: "America/New_York" }]]);
      mockApi.notifyStatus.mockResolvedValueOnce(known({ tz: "America/New_York" }));
      expect(await recheck()).toBe("ok"); expect(mockApi.notifySubscribe).toHaveBeenCalledTimes(1);
    });
    test("removed, turned off or saved while it asked, or without a connection: nothing is sent", async () => {
      mockApi.notifyStatus.mockRejectedValueOnce(new Error("Network request failed")); expect(await recheck()).toBe("error");
      mockApi.notifyStatus.mockImplementationOnce(async () => { localStorage.setItem("kb.push.device", JSON.stringify({ ...saved()!, categories: ["order"] })); return known(); }); expect(await recheck()).toBe("none");
      mockApi.notifyStatus.mockImplementationOnce(async () => { localStorage.clear(); return known(); }); expect(await recheck()).toBe("none");
      await turnOn(); mockApi.notifySubscribe.mockClear();
      mockApi.notifyStatus.mockResolvedValueOnce(known({ endpoint: "https://web.push.apple.com/abc" })); expect(await recheck()).toBe("off");
      expect(mockApi.notifySubscribe).not.toHaveBeenCalled();
    });
    test("an app that stays open asks again when it comes to the front in another zone, or when the last check failed; not otherwise", async () => {
      const on: ((s: string) => void)[] = [], remove = jest.fn(), front = async () => { on.at(-1)!("active"); await tick(); };
      jest.spyOn(AppState, "addEventListener").mockImplementation(((_: string, f: (s: string) => void) => { on.push(f); return { remove }; }) as never);
      here.zone = "Europe/Berlin"; mockApi.notifyStatus.mockResolvedValue(known());
      const stop = startCheck(); await tick(); await front(); expect(mockApi.notifyStatus).toHaveBeenCalledTimes(1);
      here.zone = "Asia/Tokyo"; on.at(-1)!("background"); await tick(); expect(mockApi.notifyStatus).toHaveBeenCalledTimes(1);
      mockApi.notifyStatus.mockRejectedValueOnce(new Error("Network request failed")); await front(); expect(mockApi.notifySubscribe).not.toHaveBeenCalled();
      on.at(-1)!("active"); await front(); await front();
      expect(mockApi.notifyStatus).toHaveBeenCalledTimes(3); expect(mockApi.notifySubscribe.mock.calls).toEqual([[expect.objectContaining({ tz: "Asia/Tokyo", quietFrom: "22:00" })]]);
      stop(); expect(remove).toHaveBeenCalledTimes(1); mockApi.notifyStatus.mockResolvedValue({ devices: [] });
    });
  });
  test("signing out takes the phone off the list, and does not wait for a database that does not answer", async () => {
    await turnOn();
    jest.useFakeTimers();
    mockApi.notifyUnsubscribe.mockReturnValueOnce(new Promise(() => {}));
    const p = leave();
    await jest.advanceTimersByTimeAsync(3000);
    await p;
    jest.useRealTimers();
    expect(saved()).toBeNull();
  });
  test("a tap opens the page it names, also when it started the app", () => {
    const go = jest.fn(), with_ = (url: string) => ({ notification: { request: { content: { data: { url } } } } });
    mockN.getLastNotificationResponse.mockReturnValueOnce(with_("/safety"));
    onTap(go);
    mockListeners.at(-1)!(with_("/activity"));
    expect(go.mock.calls).toEqual([["/safety"], ["/activity"]]);
    expect(mockN.clearLastNotificationResponse).toHaveBeenCalledTimes(2);
  });
});
test("only an address inside the app is opened", () => {
  expect(pageOf({ url: "/rule/rules/12?tab=results" })).toBe("/rule/rules/12?tab=results");
  for (const url of ["https://evil.example", "//evil.example", "/\\evil", "javascript:alert(1)", "exp://x", "", 3, null]) expect(pageOf({ url })).toBe("/");
  expect(pageOf(undefined)).toBe("/");
});
