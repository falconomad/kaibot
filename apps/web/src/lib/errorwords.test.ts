// Audit 8, round 7: a failed request in plain words, by the kind of failure; the server's own text is never shown.
import { describe, expect, it } from "vitest";
import { profileErrorWords } from "../profiles/errors";
import { isSignupRefused } from "./attempts";
import { WRONG_CODE, codeError, couldNot, plainError, why } from "./errorwords";
import { inviteErrorText } from "./invites";
import { BAD_EMAIL_CODE, emailCodeError } from "./signinwords";
import { rpcErrorText } from "./tickers";
import { NOT_SENT, NO_ANSWER } from "./writes";

const LOST = new TypeError("Failed to fetch"), NO_NET = "No answer came. This device may be offline: check the connection, then try again.";
const SERVER = "The server had a problem. Try again in a moment.", OFTEN = "The server was asked too often. Wait a while, then try again.";
const SLOW = "The database took too long to answer. Try again in a moment.", SIGN_IN = "This sign-in is no longer valid. Sign out and in again.";
const stopped = { code: "57014", message: "canceling statement due to statement timeout" };

describe("plainError", () => {
  it.each([
    ["a 504 at sign-in", { name: "AuthRetryableFetchError", message: "{}", status: 504 }, SERVER],
    ["a 500 at sign-in", { name: "AuthApiError", code: "unexpected_failure", message: "Error sending magic link email", status: 500 }, SERVER],
    ["a page instead of an answer", { name: "AuthUnknownError", message: "Unexpected token '<'" }, SERVER],
    ["a gateway's page", { message: "<html>502 Bad Gateway</html>" }, SERVER],
    ["nothing said", undefined, SERVER],
    ["429", { code: "over_email_send_rate_limit", message: "email rate limit exceeded", status: 429 }, OFTEN],
    ["429 with a time", { message: "For security purposes, you can only request this after 43 seconds.", status: 429 }, "The server was asked too often. Wait 43 seconds, then try again."],
    ["a stopped statement", stopped, SLOW],
    ["an expired sign-in", { code: "PGRST303", message: "JWT expired" }, SIGN_IN],
    ["a refusal by permission", { code: "42501", message: "permission denied for function kb_x" }, "This sign-in isn't allowed to do that. Sign out and in again, then try once more."],
    ["no answer", LOST, NO_NET],
  ])("%s", (_n, e, words) => { expect(plainError(e)).toBe(words); });
  it("plain refusals stay as they are", () => {
    for (const m of ["no open invite of yours with that id", "Unable to validate email address: invalid format", NOT_SENT, NO_ANSWER]) expect(plainError({ message: m, status: 400 })).toBe(m);
  });
  it("no answer never says that nothing was sent", () => {
    expect(plainError(LOST, "phone")).toContain("This phone may be offline");
    expect(inviteErrorText(new TypeError("Failed to fetch"))).not.toMatch(/nothing was/i);
  });
  it("inside a sentence", () => {
    expect(why(stopped)).toBe("the database took too long to answer");
    expect(couldNot("Couldn't save", stopped)).toBe("Couldn't save: the database took too long to answer. Try again in a moment.");
    expect(couldNot("Couldn't send a test", { code: "22023", message: "one test every 15 seconds" })).toBe("Couldn't send a test: one test every 15 seconds.");
    expect(couldNot("Couldn't save", new Error(NO_ANSWER))).toBe(NO_ANSWER);
    expect([rpcErrorText(stopped), inviteErrorText(stopped), profileErrorWords(stopped)].join()).not.toContain("canceling");
  });
});

describe("a code is only called wrong when it was looked at", () => {
  it("the e-mail's code", () => {
    expect(emailCodeError({ code: "otp_expired", message: "Token has expired or is invalid", status: 403 })).toBe(BAD_EMAIL_CODE);
    expect(emailCodeError({ message: "Request rate limit reached", status: 429 })).toBe(OFTEN);
    expect(emailCodeError({ message: "Database error", status: 500 })).toBe(SERVER);
  });
  it("the authenticator's code", () => {
    expect(codeError({ code: "mfa_verification_failed", message: "Invalid TOTP code entered" })).toBe(WRONG_CODE);
    expect(codeError(Object.assign(new Error("{}"), { status: 503 }))).toBe(SERVER);
  });
  it("a mail that failed is not a refused invite", () => {
    expect(isSignupRefused({ code: "unexpected_failure", message: "Error sending confirmation email" })).toBe(false);
    expect(isSignupRefused({ code: "unexpected_failure", message: "Database error saving new user" })).toBe(true);
  });
});
