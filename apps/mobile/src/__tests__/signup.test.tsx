// The sign-up with agreements on the phone (owner, 23 Dec 2026; docs/legal/, migration 0122), the web's
// signup.dom.test.tsx again. What matters: until terms are published everything is as it was; nothing is sent before both
// boxes are ticked; what is sent names the texts that were on screen; a text that changed meanwhile is shown again; new
// terms are asked for and a no is respected.
import { readFileSync } from "fs";
import { join } from "path";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import * as Router from "expo-router";
import { AppState } from "react-native";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react-native";
import { AGREE_WORDS as W, type AgreementDoc, type AgreementDocs, type MyAgreement, agreementFile, sections } from "@kaibot/shared/agreement";
import { EMAIL_NEEDED, MEMBER_WHY, NOT_USABLE, REFUSED } from "@kaibot/shared/signinwords";
import { AuthProvider } from "../auth";
import { shareText } from "../share";
import { Register } from "../signin/Register";
import { SignIn } from "../signin/SignIn";
import { codeDone } from "../signin/step";
import { fakeClient, sessionOf } from "../testkit/client";
import { ThemeProvider } from "../theme";
import { app } from "../ui/platform";
import { optionalRpc } from "../webapi";

jest.mock("../webapi", () => ({ stopRealtime: jest.fn(), api: {}, optionalRpc: jest.fn() }));
jest.mock("../share", () => ({ shareText: jest.fn(async () => {}) }));
let mockBack: (() => boolean) | null = null;
let swipe: boolean | undefined;
jest.mock("expo-router/react-navigation", () => ({ useIsFocused: () => true }));

const { __route } = Router as unknown as { __route: { params: Record<string, string> } }, { Stack } = Router;
const ask = optionalRpc as jest.Mock;
const legal = (d: string) => readFileSync(join(__dirname, "../../../../docs/legal", `${d}.md`), "utf8");
const doc = (d: string, sha256: string, version = "1.0"): AgreementDoc => ({ version, published_at: "2026-12-28T10:00:00Z", body: legal(d), sha256, changes: [] });
const DOCS: AgreementDocs = { terms: doc("terms", "t1"), privacy: doc("privacy", "p1"), statements: doc("statements", "s1") };
const NEW: AgreementDocs = { ...DOCS, terms: { ...doc("terms", "t2", "1.1"), changes: [{ title: "13. Ending it", before: "14 days", after: "30 days" }] } };
const mine = (o: Partial<MyAgreement> = {}): MyAgreement => ({ required: true, ask: false, agreed: { ...DOCS.terms, at: "2026-12-28T15:42:00Z" }, privacy: DOCS.privacy, docs: DOCS, ...o });
const CODE = "ABCD-1234-ABCD-1234", STEPS = sections(DOCS.statements.body);

let qc: QueryClient;
const show = async (client: ReturnType<typeof fakeClient>["client"], ui = <Register />) => {
  qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity } } });
  return render(<ThemeProvider scheme="light"><QueryClientProvider client={qc}><AuthProvider client={client}>{ui}</AuthProvider></QueryClientProvider></ThemeProvider>);
};
const button = (name: string) => screen.getByRole("button", { name });
const press = (name: string) => fireEvent.press(button(name));
const link = (name: string) => fireEvent.press(screen.getByRole("link", { name }));
const type = (label: string, v: string) => fireEvent.changeText(screen.getByLabelText(label), v);
const tick = (name: string) => fireEvent.press(screen.getByRole("checkbox", { name }));
const ready = { ok: true };
const invited = () => fakeClient({ rpc: { kb_invite_check: ready, kb_claim_owner: false } });
const toAgreement = async () => {
  await screen.findByText(W.invited);
  await press("Tell me");
  for (let i = 1; i < STEPS.length; i++) await press("Next");
  await press("Set up my account");
  await type("Your name", " Sam Winter "); await type("Email", "sam@example.com");
  await press("Read the agreement");
};
const both = async () => { await tick(W.terms); await tick(W.adult); };

beforeEach(() => { localStorage.clear(); __route.params = { invite: CODE }; swipe = undefined; jest.spyOn(Stack, "Screen").mockImplementation((({ options }: { options: { gestureEnabled: boolean } }) => { swipe = options.gestureEnabled; return null; }) as never); ask.mockReset(); ask.mockResolvedValue({ required: true, ok: true, docs: DOCS }); (shareText as jest.Mock).mockClear();
  const { BackHandler } = jest.requireActual("react-native");
  mockBack = null;
  jest.spyOn(BackHandler, "addEventListener").mockImplementation(((_e: string, f: () => boolean) => { mockBack = f; return { remove: () => { if (mockBack === f) mockBack = null; } }; }) as never); });
afterEach(async () => { await codeDone(); qc?.clear(); jest.restoreAllMocks(); });

describe("before terms are published", () => {
  test.each([["the migration is not there", async () => null], ["nothing is published", async () => ({ required: false, ok: true, docs: null })],
    ["no answer", async () => { throw new Error("Network request failed"); }]])("the form is the one from before, and it still works: %s", async (_n, answer) => {
    ask.mockImplementation(answer);
    const o = invited();
    await show(o.client);
    await screen.findByText("Register with an invite");
    expect(screen.queryByRole("checkbox")).toBeNull();
    await type("Your name", "Sam"); await type("Email", "sam@example.com");
    await press("Register");
    await screen.findByText("Check your email");
    expect(o.auth.signInWithOtp.mock.calls[0][0]).toEqual({ email: "sam@example.com", options: { shouldCreateUser: true, data: { name: "Sam", invite_code: CODE } } });
  });
  test("terms published while that form was open: the agreement comes up, and nothing is sent", async () => {
    ask.mockResolvedValueOnce({ required: false, ok: true, docs: null });
    const o = invited();
    await show(o.client);
    await screen.findByText("Register with an invite");
    await type("Your name", "Sam"); await type("Email", "sam@example.com");
    await press("Register");
    await screen.findByText(W.invited);
    expect(o.auth.signInWithOtp).not.toHaveBeenCalled();
  });
});

test("the old form was refused because terms are out: it shows them instead of blaming the email", async () => {
  ask.mockRejectedValueOnce(new Error("Network request failed")).mockRejectedValueOnce(new Error("Network request failed"));
  const o = invited();
  o.auth.signInWithOtp.mockResolvedValueOnce({ error: { code: "unexpected_failure", message: "Database error saving new user" } });
  await show(o.client);
  await screen.findByText("Register with an invite");
  await type("Your name", "Sam"); await type("Email", "sam@example.com");
  await press("Register");
  await screen.findByText(W.invited);
});

describe("the sign-in page", () => {
  test("shows anyone who runs kaibo and the privacy notice, in the published words", async () => {
    ask.mockImplementation(async (fn: string) => (fn === "kb_legal" ? { terms: { ...DOCS.terms, body: `## 1. Who we are\n\nkaibo is run by Test Person, Street 1, Berlin. You reach us at test@example.com.\n\n${DOCS.terms.body.slice(DOCS.terms.body.indexOf("## 2."))}` }, privacy: DOCS.privacy } : null));
    await show(fakeClient().client, <SignIn />);
    await fireEvent.press(await screen.findByRole("link", { name: "Legal notice" }));
    expect(await screen.findByText(/kaibo is run by Test Person, Street 1, Berlin/)).toBeTruthy();
    expect(screen.queryByText(/What you get/)).toBeNull();
    await fireEvent.press(screen.getAllByLabelText("Close").at(-1)!);
    await waitFor(() => expect(screen.queryByText(/kaibo is run by/)).toBeNull());
    await link("Privacy notice");
    expect(await screen.findByText("Who is responsible")).toBeTruthy();
  });
  test("without a name and address in the terms there is no legal notice, only the privacy notice", async () => {
    ask.mockImplementation(async (fn: string) => (fn === "kb_legal" ? { terms: DOCS.terms, privacy: DOCS.privacy } : null));
    await show(fakeClient().client, <SignIn />);
    await screen.findByRole("link", { name: "Privacy notice" });
    expect(screen.queryByRole("link", { name: "Legal notice" })).toBeNull();
  });
  test.each([["nothing is published", async () => null], ["no answer", async () => { throw new Error("Network request failed"); }]])("is as it was before: %s", async (_n, answer) => {
    ask.mockImplementation(answer);
    await show(fakeClient().client, <SignIn />);
    await screen.findByRole("button", { name: "Email me a code" });
    await waitFor(() => expect(ask).toHaveBeenCalledWith("kb_legal"));
    expect(screen.queryByRole("link", { name: "Legal notice" })).toBeNull();
  });
});

describe("the sign-up", () => {
  test("shows the five statements, then the whole agreement, and sends the texts that were on screen", async () => {
    const o = invited();
    await show(o.client);
    await screen.findByText(W.invited);
    await press("Tell me");
    for (const [i, s] of STEPS.entries()) {
      expect(screen.getByRole("header", { name: s.title })).toBeTruthy();
      expect(screen.getByLabelText(`Statement ${i + 1} of 5`)).toBeTruthy();
      await press(i < 4 ? "Next" : "Set up my account");
    }
    await type("Your name", " Sam Winter "); await type("Email", "sam@example.com");
    await press("Read the agreement");
    for (const s of sections(DOCS.terms.body)) expect(screen.getByText(s.title)).toBeTruthy();
    for (const c of screen.getAllByRole("checkbox")) expect(c).not.toBeChecked();
    await both();
    await press("Agree and create account");
    await screen.findByText("Check your email");
    expect(o.auth.signInWithOtp).toHaveBeenCalledTimes(1);
    expect(o.auth.signInWithOtp.mock.calls[0][0]).toEqual({ email: "sam@example.com", options: { shouldCreateUser: true, data: { name: "Sam Winter", invite_code: CODE,
      agreement: { terms: "t1", privacy: "p1", statements: "s1", adult: true, app } } } });
    await type("Code from the email", "123456");
    await press("Finish registering");
    expect(o.auth.verifyOtp).toHaveBeenCalledWith({ email: "sam@example.com", token: "123456", type: "email" });
  });
  test.each([[[]], [[W.terms]], [[W.adult]]])("sends nothing with %j ticked, and says so", async (boxes) => {
    const o = invited();
    await show(o.client); await toAgreement();
    for (const b of boxes) await tick(b);
    await press("Agree and create account");
    expect(screen.getByRole("alert")).toHaveTextContent(W.both);
    expect(o.auth.signInWithOtp).not.toHaveBeenCalled();
  });
  test.each([false, true])("a text that changed meanwhile is shown again with empty boxes (noticed only by the database: %s)", async (late) => {
    const o = invited();
    await show(o.client); await toAgreement(); await both();
    if (late) { ask.mockResolvedValueOnce({ required: true, ok: true, docs: DOCS }); o.auth.signInWithOtp.mockResolvedValueOnce({ error: { code: "unexpected_failure", message: "Database error saving new user" } }); }
    ask.mockResolvedValue({ required: true, ok: true, docs: NEW });
    await press("Agree and create account");
    expect(await screen.findByRole("alert")).toHaveTextContent(W.updated);
    expect(o.auth.signInWithOtp).toHaveBeenCalledTimes(late ? 1 : 0);
    expect(screen.getByText(/^Version 1\.1/)).toBeTruthy();
    for (const c of screen.getAllByRole("checkbox")) expect(c).not.toBeChecked();
  });
  test("new statements are shown from the first one", async () => {
    await show(invited().client); await toAgreement(); await both();
    ask.mockResolvedValue({ required: true, ok: true, docs: { ...DOCS, statements: doc("statements", "s2") } });
    await press("Agree and create account");
    await screen.findByLabelText("Statement 1 of 5");
    expect(screen.getByRole("alert")).toHaveTextContent(W.updated);
  });
  test("the database refuses for another reason: it says so, and the agreement stays", async () => {
    const o = invited();
    o.auth.signInWithOtp.mockResolvedValueOnce({ error: { code: "unexpected_failure", message: "Database error saving new user" } });
    await show(o.client); await toAgreement(); await both();
    await press("Agree and create account");
    expect(await screen.findByRole("alert")).toHaveTextContent(REFUSED);
  });
  test("no connection at the end: nothing is sent and the ticks stay", async () => {
    const o = invited();
    await show(o.client); await toAgreement(); await both();
    ask.mockRejectedValue(new Error("Network request failed"));
    await press("Agree and create account");
    expect(await screen.findByRole("alert")).toHaveTextContent(W.notNow);
    expect(o.auth.signInWithOtp).not.toHaveBeenCalled();
    for (const c of screen.getAllByRole("checkbox")) expect(c).toBeChecked();
  });
  test("an email that can't be one is said on its own page, before the agreement", async () => {
    await show(invited().client);
    await screen.findByText(W.invited);
    await press("Tell me");
    for (let i = 1; i < STEPS.length; i++) await press("Next");
    await press("Set up my account");
    await type("Your name", "Sam"); await type("Email", "sam@example");
    await press("Read the agreement");
    expect(screen.getByRole("alert")).toHaveTextContent(EMAIL_NEEDED);
    expect(screen.queryByText("The agreement")).toBeNull();
  });
  test("an iPhone's swipe leaves from the first screen only", async () => {
    await show(invited().client);
    await screen.findByText(W.invited);
    expect(swipe).toBe(true);
    await press("Tell me");
    expect(swipe).toBe(false);
  });
  test("a code that can't be used: another one can be typed", async () => {
    ask.mockImplementation(async (fn: string) => (fn === "kb_legal" ? null : { required: true, ok: false, docs: null }));
    await show(invited().client);
    expect(await screen.findByRole("alert")).toHaveTextContent(NOT_USABLE);
    ask.mockResolvedValue({ required: true, ok: true, docs: DOCS });
    await type("Invite code", "WXYZ-1234");
    await press("Tell me");
    await screen.findByLabelText("Statement 1 of 5");
  });
  test("back goes one step back and keeps what was typed, by the button and by Android's own", async () => {
    await show(invited().client); await toAgreement();
    await press("Back");
    expect(screen.getByLabelText("Email").props.value).toBe("sam@example.com");
    await act(async () => { expect(mockBack?.()).toBe(true); });
    expect(screen.getByLabelText("Statement 5 of 5")).toBeTruthy();
    for (let i = 0; i < 5; i++) await press("Back");
    expect(screen.getByText(W.invited)).toBeTruthy();
    expect(mockBack).toBeNull(); // from the first screen it leaves the page
  });
});

describe("a member", () => {
  const member = async (answer: unknown, rest: Record<string, unknown> = {}) => {
    ask.mockImplementation(async (fn: string) => { const a = fn === "kb_my_agreement" ? answer : rest[fn]; if (a instanceof Error) throw a; return a ?? null; });
    const o = fakeClient({ session: sessionOf(), rpc: { kb_claim_owner: false, kb_me: { member: true, name: "Sam", can_invite: false } } });
    await show(o.client, <SignIn />);
    await waitFor(() => expect(ask).toHaveBeenCalledWith("kb_my_agreement"));
    return o;
  };
  test("before terms are published the page is as it was", async () => {
    await member(null);
    await screen.findByText(MEMBER_WHY);
    expect(screen.queryByText("What we agreed")).toBeNull();
    expect(screen.queryByRole("button", { name: "Delete my account" })).toBeNull();
  });
  test("no answer: it says so, with another try", async () => {
    await member(new Error("Network request failed"));
    await screen.findByText("Your agreement couldn't load.");
    ask.mockResolvedValue(mine());
    await link("Try again");
    await screen.findByText("What we agreed");
    expect(screen.queryByText("Your agreement couldn't load.")).toBeNull();
  });
  test("what we agreed is there to read and to save, letter for letter", async () => {
    await member(mine());
    await screen.findByText("What we agreed");
    await press("Save a copy");
    const f = agreementFile(mine())!;
    expect(shareText).toHaveBeenCalledWith(f.name, f.body);
    await press("Read");
    expect(screen.getAllByText("What we keep, and why")).toHaveLength(1);
  });
  test("new terms come before anything else; a yes names the new text", async () => {
    await member(mine({ ask: true, docs: NEW }), { kb_agreement_accept: mine({ agreed: { ...NEW.terms, at: "2027-01-02T10:00:00Z" }, docs: NEW }) });
    await screen.findByText("The terms changed");
    expect(screen.queryByText(MEMBER_WHY)).toBeNull();
    expect(screen.getByText("30 days")).toBeTruthy();
    await press("I agree to version 1.1");
    await screen.findByText(MEMBER_WHY);
    expect(ask).toHaveBeenCalledWith("kb_agreement_accept", { p_sha256: "t2", p_adult: null, p_app: app });
  });
  test("a no keeps the earlier version, and the new one can still be agreed to", async () => {
    await member(mine({ ask: true, docs: NEW }), { kb_agreement_decline: mine({ docs: NEW }) });
    await screen.findByText("The terms changed");
    await press("I don't agree");
    await screen.findByText("You kept version 1.0.");
    expect(ask).toHaveBeenCalledWith("kb_agreement_decline", { p_sha256: "t2", p_app: app });
    await link("See version 1.1");
    expect(await screen.findByRole("button", { name: "I agree to version 1.1" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "I don't agree" })).toBeNull();
  });
  test("an account from before the terms agrees with both boxes only", async () => {
    await member(mine({ ask: true, agreed: null, privacy: null }), { kb_agreement_accept: mine() });
    await screen.findByText("The agreement");
    await press("Agree");
    expect(screen.getByRole("alert")).toHaveTextContent(W.both);
    await both(); await press("Agree");
    await screen.findByText("What we agreed");
    expect(ask).toHaveBeenCalledWith("kb_agreement_accept", { p_sha256: "t1", p_adult: true, p_app: app });
  });
  test("an answer whose reply was lost is looked up, not asked again", async () => {
    await member(mine({ ask: true, docs: NEW }), { kb_agreement_accept: new Error("Network request failed") });
    await screen.findByText("The terms changed");
    await press("I agree to version 1.1");
    expect(await screen.findByRole("alert")).toHaveTextContent(/^Your answer wasn't saved\./);
    ask.mockImplementation(async (fn: string) => { if (fn === "kb_agreement_accept") throw new Error("Network request failed"); return mine({ agreed: { ...NEW.terms, at: "2027-01-02T10:00:00Z" }, docs: NEW }); });
    await press("I agree to version 1.1");
    await screen.findByText(MEMBER_WHY);
  });
  test("terms that are newer still, without a list of changes, are shown in full", async () => {
    const newest = { ...DOCS, terms: doc("terms", "t3", "1.2") };
    await member(mine({ ask: true, docs: NEW }), { kb_agreement_accept: new Error("not the current terms") });
    await screen.findByText("The terms changed");
    ask.mockImplementation(async (fn: string) => { if (fn === "kb_agreement_accept") throw new Error("not the current terms"); return mine({ ask: true, docs: newest }); });
    await press("I agree to version 1.1");
    await screen.findByRole("button", { name: "I agree to version 1.2" });
    expect(screen.getByRole("alert")).toHaveTextContent(W.updated);
    for (const s of sections(DOCS.terms.body)) expect(screen.getByText(s.title)).toBeTruthy();
  });
  test("back in the app after days: new terms are asked for, and no answer leaves the page alone", async () => {
    const wake = jest.spyOn(AppState, "addEventListener");
    await member(mine());
    await screen.findByText("What we agreed");
    const active = () => act(async () => { for (const [, f] of wake.mock.calls) (f as (s: string) => void)("active"); });
    ask.mockRejectedValue(new Error("Network request failed"));
    await active();
    expect(screen.getByText("What we agreed")).toBeTruthy();
    expect(screen.queryByText("Your agreement couldn't load.")).toBeNull();
    ask.mockResolvedValue(mine({ ask: true, docs: NEW }));
    await active();
    await screen.findByText("The terms changed");
  });
  test("delete: only after the second button, then signed out; without a clear answer it does not say it is done", async () => {
    const o = await member(mine(), { kb_account_delete: new Error("Network request failed"), kb_me: { member: true } });
    await screen.findByText("What we agreed");
    await press("Delete my account");
    expect(ask).not.toHaveBeenCalledWith("kb_account_delete");
    const second = () => fireEvent.press(screen.getAllByRole("button", { name: "Delete my account" }).at(-1)!);
    await second();
    expect(await screen.findByRole("alert")).toHaveTextContent(/couldn't confirm that your account was deleted/);
    expect(o.auth.signOut).not.toHaveBeenCalled();
    ask.mockImplementation(async (fn: string) => (fn === "kb_account_delete" ? true : null));
    await second();
    await waitFor(() => expect(o.auth.signOut).toHaveBeenCalled());
  });
});
