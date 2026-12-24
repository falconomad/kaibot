// Audit 8, round 7: a failed request in plain words, by the kind of failure; the server's own text is never shown.
import { describe, expect, it } from "vitest";
import { profileErrorWords } from "../profiles/errors";
import { isSignupRefused } from "./attempts";
import { MAY_HAVE_ARRIVED, WRONG_CODE, codeError, couldNot, plainError, refusal, why, writeFailed } from "./errorwords";
import { inviteErrorText } from "./invites";
import { BAD_EMAIL_CODE, emailCodeError } from "./signinwords";
import { rpcErrorText } from "./tickers";
import { NOT_SENT, NO_ANSWER } from "./writes";

const LOST = new TypeError("Failed to fetch"), NO_NET = "No answer came. This device may be offline: check the connection, then try again.";
const SERVER = "The server had a problem. Try again in a moment.", OFTEN = "The server was asked too often. Wait a while, then try again.";
const SLOW = "The database took too long to answer. Try again in a moment.", SIGN_IN = "This sign-in is no longer valid. Sign out and in again.";
const ODD = "Something went wrong. Try again in a moment.";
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
  it.each([
    ["a gateway's code", { message: "error code: 522" }, SERVER],
    ["a gateway's sentence", { message: "upstream connect error or disconnect/reset before headers" }, SERVER],
    ["a unique index", { code: "23505", message: 'duplicate key value violates unique constraint "profile_name_key"' }, ODD],
    ["a cast", { code: "22P02", message: 'invalid input syntax for type bigint: "x"' }, ODD],
    ["any code of Postgres' own", { code: "42703", message: "no such thing r.foo" }, ODD],
    ["a program error", new TypeError("x is not iterable"), ODD],
    ["an expired second-factor code", { code: "mfa_challenge_expired", message: "MFA challenge has expired, verify against another challenge or create a new challenge." }, "That code has expired. Type the one your app shows now."],
  ])("technical text is never shown: %s", (_n, e, words) => { expect(plainError(e)).toBe(words); expect(codeError(e as { message: string })).toBe(words); });
  it.each([["P0002", "no such rule"], ["22023", "describe the idea in 1 to 500 characters"], ["23505", "another profile has this name"], ["55000", "a rule waiting for or in its test cannot be retired; wait for the result"],
    ["54000", "at most 20 profiles"], ["KB409", "the profile changed since you read it; read it again"], ["KB429", "the 60 previews of today are used"]])("a refusal of kaibo's own stays (%s)", (code, message) => { expect(plainError({ code, message })).toBe(message); });
  it("a failed write is \"not done\" only when the server refused it", () => {
    const said = (e: unknown) => writeFailed(e, couldNot("Not saved", e));
    for (const e of [LOST, new Error("error code: 522"), new Error("boom"), new Error(NO_ANSWER), { code: "08006", message: "connection failure" }]) expect(said(e)).toBe(MAY_HAVE_ARRIVED);
    expect(said({ code: "P0002", message: "no such rule" })).toBe("Not saved: no such rule.");
    expect(said(stopped)).toBe("Not saved: the database took too long to answer. Try again in a moment.");
    expect(said(new Error(NOT_SENT))).toBe(NOT_SENT);
    expect(said(refusal("side runs are not in the database yet"))).toBe("Not saved: side runs are not in the database yet.");
  });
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
