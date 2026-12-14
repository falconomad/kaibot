// @vitest-environment jsdom
// Audit 4, M-3 (#1230): a sign-in link opened in another browser or in a mail app's webview (PKCE: no verifier there),
// or an expired one, used to land on the plain sign-in form with no word. Both URLs of the audit note are tested here.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { mount, q, reducedMotionOn, unmount } from "./a11y/dom";
import { auditNode, lines } from "./a11y/axe";
import { LINK_PROBLEM_TEXT, linkProblem, withoutLinkParams } from "./lib/signinlink";
import { SignIn } from "./pages/SignIn";

vi.mock("./lib/api", () => import("./pages/testkit-api"));

const at = (path: string) => history.replaceState(null, "", path);
const loc = (href: string) => { const u = new URL(href, "https://kaibo.example"); return { pathname: u.pathname, search: u.search, hash: u.hash }; };
const UUID = "8f14e45f-ceea-467f-a8b2-3c1a2b3c4d5e";
const EXPIRED = "/?error=access_denied&error_code=otp_expired&error_description=Email+link+is+invalid+or+has+expired";

beforeEach(() => { reducedMotionOn(); localStorage.clear(); });
afterEach(async () => { await unmount(); at("/"); });

describe("what the URL says about a sign-in link", () => {
  it("a code that is still in the address bar on the sign-in page did not sign in: another browser", () => {
    expect(linkProblem(loc(`/?from=signin&code=${UUID}`))).toBe("other-browser");
    expect(linkProblem(loc(`/?code=${UUID}`))).toBe("other-browser");
  });
  it("an error in the query or the fragment: expired or used", () => {
    expect(linkProblem(loc(EXPIRED))).toBe("expired");
    expect(linkProblem(loc("/#error=access_denied&error_code=otp_expired"))).toBe("expired");
    expect(linkProblem(loc(`/?code=${UUID}&error_code=bad_code_verifier`))).toBe("expired");
  });
  it("nothing on a plain load, and /register keeps its invite code", () => {
    expect(linkProblem(loc("/"))).toBeNull();
    expect(linkProblem(loc("/?tab=1"))).toBeNull();
    expect(linkProblem(loc("/register?code=ABCD-1234"))).toBeNull();
  });
  it("the leftovers leave the address bar; everything else stays", () => {
    expect(withoutLinkParams(loc(`/?code=${UUID}&tab=1`))).toBe("/?tab=1");
    expect(withoutLinkParams(loc(EXPIRED))).toBe("/");
    expect(withoutLinkParams(loc("/#error=access_denied&error_code=otp_expired"))).toBe("/");
    expect(withoutLinkParams(loc("/?x=1#top"))).toBe("/?x=1#top");
  });
});

describe("the sign-in page after a link that did not sign in", () => {
  it.each([["opened in another browser", `/?code=${UUID}`, "other-browser"], ["expired", EXPIRED, "expired"]] as const)(
    "%s: one plain line, the form stays usable, and the URL is cleaned", async (_, url, kind) => {
      at(url);
      await mount(<SignIn />);
      const line = q('[data-state="link-problem"]');
      expect(line?.getAttribute("role")).toBe("alert");
      expect(line?.textContent).toBe(LINK_PROBLEM_TEXT[kind]);
      expect(line?.textContent).toMatch(/type its code here or open its link in this same browser/);
      expect(q("#email")).not.toBeNull();
      expect(location.search).toBe("");
      expect(lines(await auditNode(document.body))).toEqual([]);
    });

  it("a plain visit says nothing about a link", async () => {
    at("/");
    await mount(<SignIn />);
    expect(q('[data-state="link-problem"]')).toBeNull();
  });
});
