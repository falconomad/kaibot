// @vitest-environment jsdom
// The button of a sign-in e-mail (owner, 23 Dec 2026): on a phone it opens the kaibo app, on a computer the website.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import appJson from "../../mobile/app.json";
import { doing, mount, q, settle, unmount } from "./a11y/dom";
import { ANDROID_APP, APP_LINK, APP_SCHEME, appAddress, opensByItself, phoneOf, readLink, webAddress } from "./lib/openlink";
import { detectsSignInReturn } from "./lib/supa";
import { OpenLink, browser } from "./pages/OpenLink";

const auth = vi.hoisted(() => ({ getSession: vi.fn(), verifyOtp: vi.fn() }));
vi.mock("./lib/api", async () => { const kit = await import("./pages/testkit-api"); return { ...kit, supa: { ...kit.supa, auth: { ...kit.supa.auth, ...auth } } }; });

const IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/143.0 Mobile/15E148 Safari/604.1";
const ANDROID = "Mozilla/5.0 (Linux; Android 16; Pixel 9) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0 Mobile Safari/537.36";
const MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Safari/605.1.15";
const CODE = "0b9a6a0e-1111-4222-8333-444455556666", HASH = "pkce_0123456789abcdef";

let went: string[];
beforeEach(() => {
  went = [];
  vi.spyOn(browser, "go").mockImplementation((to) => { went.push(to); });
  auth.getSession.mockReset().mockResolvedValue({ data: { session: null } });
  auth.verifyOtp.mockReset().mockResolvedValue({ error: null });
});
afterEach(async () => { await unmount(); vi.restoreAllMocks(); });
const open = async (ua: string, search: string) => {
  vi.spyOn(navigator, "userAgent", "get").mockReturnValue(ua);
  window.history.replaceState(null, "", `/open${search}`);
  await mount(<OpenLink />); await settle();
};

describe("which device", () => {
  it("iPhone, iPad (which calls itself a Mac), Android, and computers", () => {
    expect([IPHONE, ANDROID, MAC, "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"].map((userAgent) => phoneOf({ userAgent, maxTouchPoints: 0 }))).toEqual(["iphone", "android", null, null]);
    expect(phoneOf({ userAgent: MAC, maxTouchPoints: 5 })).toBe("iphone");
  });
});

describe("the addresses", () => {
  it("are the app's own: the scheme and the Android name of apps/mobile/app.json", () => {
    expect([APP_SCHEME, ANDROID_APP]).toEqual([appJson.expo.scheme, appJson.expo.android.package]);
  });
  it("carry one of code, token_hash or the failure, and nothing else that stood in the address", () => {
    expect(appAddress(readLink(`?app=1&code=${CODE}&x=1`), "iphone", "https://k.example")).toBe(`kaibo://open?code=${CODE}`);
    expect(appAddress(readLink("?app=1&error=access_denied", "#error=access_denied"), "iphone", "https://k.example")).toBe("kaibo://open?error=link");
    const odd = readLink("?code=a%26b%23Intent;scheme=evil&token_hash=%22%3E%3Cscript");
    expect(odd).toEqual({ code: null, tokenHash: null, failed: false, app: false });
    expect(appAddress(odd, "android", "https://k.example")).toBe("intent://open#Intent;scheme=kaibo;package=dev.kaibo.personal;S.browser_fallback_url=https%3A%2F%2Fk.example%2F;end");
  });
  it("the e-mail template's `via` says that the app asked; it is never followed", () => {
    const l = readLink(`?token_hash=${HASH}&type=email&via=${encodeURIComponent(`https://evil.example${APP_LINK}`)}`);
    expect(l).toEqual({ code: null, tokenHash: HASH, failed: false, app: true });
    expect(webAddress(l) + appAddress(l, "iphone", "https://k.example")).not.toContain("evil");
  });
  it("an iPhone is asked without a tap only when the app asked for the e-mail", () => {
    expect([opensByItself(readLink("?app=1"), "iphone"), opensByItself(readLink(""), "iphone"), opensByItself(readLink(""), "android"), opensByItself(readLink("?app=1"), null)]).toEqual([true, false, true, false]);
  });
  it("the sign-in library leaves /open alone, so this browser does not spend its secret on the app's link", () => {
    expect([detectsSignInReturn({ pathname: "/open" }), detectsSignInReturn({ pathname: "/" })]).toEqual([false, true]);
  });
});

describe("the page", () => {
  it("iPhone, asked for in the app: the app is opened, with a button for it and the website below", async () => {
    await open(IPHONE, `?app=1&code=${CODE}`);
    expect(went).toEqual([`kaibo://open?code=${CODE}`]);
    expect(q<HTMLAnchorElement>("a.btn.primary")!.getAttribute("href")).toBe(`kaibo://open?code=${CODE}`);
    await doing(() => { q<HTMLButtonElement>("button")!.click(); }); await settle();
    expect(went[1]).toBe(`/?from=signin&code=${CODE}`);
  });
  it("Android: the app is opened, and the website when it is not installed", async () => {
    await open(ANDROID, `?token_hash=${HASH}`);
    expect(went).toHaveLength(1);
    expect(went[0]).toMatch(/^intent:\/\/open\?token_hash=pkce_0123456789abcdef#Intent;scheme=kaibo;package=dev\.kaibo\.personal;/);
    expect(decodeURIComponent(went[0])).toContain(`/open?web=1&token_hash=${HASH};end`);
    expect(auth.verifyOtp).not.toHaveBeenCalled(); // the link is still unused when the app gets it
  });
  it("Android without the app comes back here and signs in on the website, with no second try of the app", async () => {
    await open(ANDROID, `?web=1&token_hash=${HASH}`);
    expect(auth.verifyOtp).toHaveBeenCalledExactlyOnceWith({ token_hash: HASH, type: "email" });
    expect(went).toEqual(["/?from=signin"]);
  });
  it("a computer goes to the website at once: by code, by token_hash, or with what went wrong", async () => {
    await open(MAC, `?app=1&code=${CODE}`); await unmount();
    await open(MAC, `?token_hash=${HASH}`); await unmount();
    auth.verifyOtp.mockResolvedValue({ error: { message: "expired" } });
    await open(MAC, `?token_hash=${HASH}`); await unmount();
    auth.verifyOtp.mockRejectedValue(new Error("x"));
    await open(MAC, `?token_hash=${HASH}`); await unmount();
    await open(MAC, "?error=access_denied");
    expect(went).toEqual([`/?from=signin&code=${CODE}`, "/?from=signin", "/?error=link", "/?error=link", "/?error=link"]);
  });
  it("a computer that is signed in already opens the dashboard and leaves the link unused", async () => {
    auth.getSession.mockResolvedValue({ data: { session: {} } });
    await open(MAC, `?token_hash=${HASH}`);
    expect(went).toEqual(["/"]);
    expect(auth.verifyOtp).not.toHaveBeenCalled();
  });
});
