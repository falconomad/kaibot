// @vitest-environment jsdom
// The sign-up with agreements (owner, 23 Dec 2026; docs/legal/, migration 0122). What matters: until terms are published
// everything is as it was; nothing is sent before both boxes are ticked; what is sent names the texts that were on
// screen; a text that changed meanwhile is shown again; new terms are asked for and a no is respected.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { all, doing, mount, q, reducedMotionOn, settle, unmount } from "./a11y/dom";
import { Register } from "./pages/Register";
import { Member } from "./pages/Member";
import { SignIn } from "./pages/SignIn";
import { AGREE_WORDS as W, type AgreementDoc, type AgreementDocs, type MyAgreement, agreementFile, sections } from "./lib/agreement";

const rec = vi.hoisted(() => ({ rpc: vi.fn<(fn: string, a?: Record<string, unknown>) => Promise<unknown>>(), otp: vi.fn(), signOut: vi.fn(async () => ({})), save: vi.fn() }));
vi.mock("./lib/api", async () => {
  const kit = await import("./pages/testkit-api");
  return { ...kit, optionalRpc: rec.rpc, api: new Proxy({}, { get: (_t, k) => (k === "inviteCheck" ? async () => ({ ok: true }) : () => new Promise(() => {})) }),
    supa: { ...kit.supa, auth: { ...kit.supa.auth, signInWithOtp: rec.otp, signOut: rec.signOut } } };
});
vi.mock("./lib/statement", async (o) => ({ ...(await o<typeof import("./lib/statement")>()), download: rec.save }));
vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });

const files = import.meta.glob<string>("../../../docs/legal/{terms,privacy,statements}.md", { query: "?raw", import: "default", eager: true });
const legal = (d: string) => Object.entries(files).find(([p]) => p.endsWith(`/${d}.md`))![1];
const doc = (d: string, sha: string, version = "1.0"): AgreementDoc => ({ version, published_at: "2026-12-28T10:00:00Z", body: legal(d), sha256: sha, changes: [] });
const DOCS: AgreementDocs = { terms: doc("terms", "t1"), privacy: doc("privacy", "p1"), statements: doc("statements", "s1") };
const NEW: AgreementDocs = { ...DOCS, terms: { ...doc("terms", "t2", "1.1"), changes: [{ title: "13. Ending it", before: "14 days", after: "30 days" }] } };
const mine = (o: Partial<MyAgreement> = {}): MyAgreement => ({ required: true, ask: false, agreed: { ...DOCS.terms, at: "2026-12-28T15:42:00Z" }, privacy: DOCS.privacy, docs: DOCS, ...o });

const text = (el: Element | null = document.body) => (el?.textContent ?? "").replace(/\s+/g, " ").trim();
const type = (sel: string, value: string) => doing(() => {
  const el = q<HTMLInputElement>(sel)!;
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(el, value);
  el.dispatchEvent(new Event("input", { bubbles: true }));
});
const button = (words: string) => all("button").find((b) => text(b) === words) as HTMLButtonElement | undefined;
const tap = async (words: string) => { const b = button(words); if (!b) throw new Error(`no button "${words}" in: ${text()}`); await doing(() => { b.click(); }); await settle(); };
const tick = (i: number) => doing(() => { all<HTMLInputElement>('input[type="checkbox"]')[i].click(); });
const open = async (search = "?code=ABCD-1234-ABCD-1234") => {
  await mount(<Register search={search} />);
  await vi.waitFor(async () => { await settle(); if (!q("form")) throw new Error("not yet"); });
};
const toAgreement = async () => {
  await tap("Tell me");
  for (let i = 0; i < 4; i++) await tap("Next");
  await tap("Set up my account");
  await type("#name", "Sam Winter"); await type("#email", "sam@example.com");
  await tap("Read the agreement");
};

beforeEach(() => { reducedMotionOn(); vi.clearAllMocks(); window.scrollTo = () => {}; rec.otp.mockResolvedValue({ error: null });
  rec.rpc.mockResolvedValue({ required: true, ok: true, docs: DOCS }); });
afterEach(async () => { await unmount(); });

describe("before terms are published", () => {
  it.each([["the migration is not there", async () => null], ["nothing is published", async () => ({ required: false, ok: true, docs: null })],
    ["no answer", async () => { throw new Error("Failed to fetch"); }]])("the form is the one from before: %s", async (_n, answer) => {
    rec.rpc.mockImplementation(answer);
    await open();
    expect(text()).toContain("Register with an invite");
    expect(q('input[type="checkbox"]')).toBeNull();
  });
  it("terms published while that form was open: the agreement comes up, and nothing is sent", async () => {
    rec.rpc.mockResolvedValueOnce({ required: false, ok: true, docs: null });
    await open();
    await type("#name", "Sam"); await type("#email", "sam@example.com");
    await tap("Register");
    await vi.waitFor(async () => { await settle(); expect(text()).toContain(W.invited); });
    expect(rec.otp).not.toHaveBeenCalled();
  });
});

it("the texts to publish are complete: no value is missing in them", () => {
  for (const d of Object.values(DOCS)) expect(d.body).not.toContain("{{");
});

describe("the sign-in page", () => {
  const signIn = async () => { await mount(<SignIn />); await vi.waitFor(async () => { await settle(); expect(rec.rpc).toHaveBeenCalledWith("kb_legal"); }); await settle(); };
  it("shows anyone who runs kaibo and the privacy notice, in the published words", async () => {
    rec.rpc.mockResolvedValue({ terms: { ...DOCS.terms, body: `## 1. Who we are\n\nkaibo is run by Test Person, Street 1, Berlin. You reach us at test@example.com.\n\n${DOCS.terms.body.slice(DOCS.terms.body.indexOf("## 2."))}` }, privacy: DOCS.privacy });
    await signIn();
    await tap("Legal notice");
    expect(text(q('[role="dialog"]'))).toContain("kaibo is run by Test Person, Street 1, Berlin");
    expect(text(q('[role="dialog"]'))).not.toContain("What you get");
    await doing(() => { q('[role="dialog"]')!.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); });
    await vi.waitFor(async () => { await settle(); expect(q('[role="dialog"]')).toBeNull(); });
    await tap("Privacy notice");
    expect(text(q('[role="dialog"]'))).toContain("Who is responsible");
  });
  it("without a name and address in the terms there is no legal notice, only the privacy notice", async () => {
    rec.rpc.mockResolvedValue({ terms: DOCS.terms, privacy: DOCS.privacy });
    await signIn();
    expect(button("Privacy notice")).toBeTruthy();
    expect(button("Legal notice")).toBeUndefined();
  });
  it.each([["nothing is published", async () => null], ["no answer", async () => { throw new Error("Failed to fetch"); }]])("is as it was before: %s", async (_n, answer) => {
    rec.rpc.mockImplementation(answer);
    await signIn();
    expect(button("Legal notice")).toBeUndefined();
    expect(button("Privacy notice")).toBeUndefined();
    expect(q("#email")).toBeTruthy();
  });
});

describe("the sign-up", () => {
  it("a code that can't be used: the privacy notice is still there to read", async () => {
    rec.rpc.mockImplementation(async (fn) => (fn === "kb_legal" ? { terms: DOCS.terms, privacy: DOCS.privacy } : { required: true, ok: false, docs: null }));
    await open();
    await vi.waitFor(async () => { await settle(); expect(button("Privacy notice")).toBeTruthy(); });
  });
  it("offers the privacy notice on the first page, before anything is typed, with the right to object under its own heading", async () => {
    await open();
    await tap("Privacy notice");
    const sheet = q('[role="dialog"]');
    expect(text(sheet)).toContain("What we keep, and why");
    expect([...sheet!.querySelectorAll("h3, h4")].map(text)).toContain("You can object");
  });
  it("shows the five statements, then the whole agreement, and sends the texts that were on screen", async () => {
    await open();
    expect(text()).toContain(W.invited);
    await tap("Tell me");
    for (const [i, s] of sections(DOCS.statements.body).entries()) {
      expect(text(q("h1"))).toBe(s.title);
      expect(document.activeElement).toBe(q("h1"));
      expect(q(".su-bars")!.getAttribute("aria-label")).toBe(`Statement ${i + 1} of 5`);
      expect(q("svg.sa")!.getAttribute("aria-label")).toBeTruthy();
      await tap(i < 4 ? "Next" : "Set up my account");
    }
    await type("#name", " Sam Winter "); await type("#email", "sam@example.com");
    await tap("Read the agreement");
    for (const s of sections(DOCS.terms.body)) expect(text()).toContain(s.title);
    expect(all<HTMLInputElement>('input[type="checkbox"]').map((c) => c.checked)).toEqual([false, false]);
    await tick(0); await tick(1);
    await tap("Agree and create account");
    expect(rec.otp).toHaveBeenCalledTimes(1);
    expect(rec.otp.mock.calls[0][0]).toMatchObject({ email: "sam@example.com", options: { shouldCreateUser: true, data: { name: "Sam Winter",
      invite_code: "ABCD-1234-ABCD-1234", agreement: { terms: "t1", privacy: "p1", statements: "s1", adult: true, app: "web" } } } });
    expect(text()).toContain("Check your email");
  });

  it("a double click on Next shows the next statement, not the one after it (R2-APP-11)", async () => {
    await open(); await tap("Tell me");
    const titles = sections(DOCS.statements.body).map((s) => s.title), click = (detail: number) => doing(() => { q(".su-two .primary")!.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, detail })); });
    for (let i = 0; i < 4; i++) { await click(1); await click(2); expect(text(q("h1"))).toBe(titles[i + 1]); }
  });

  it.each([[[]], [[0]], [[1]]])("sends nothing with boxes %j ticked, and says so", async (boxes) => {
    await open(); await toAgreement();
    for (const b of boxes) await tick(b);
    await tap("Agree and create account");
    expect(text(q('[role="alert"]'))).toBe(W.both);
    expect(rec.otp).not.toHaveBeenCalled();
  });

  it("no connection at the send: plain words, not the browser's", async () => {
    rec.otp.mockResolvedValue({ error: { message: "Failed to fetch" } });
    await open(); await toAgreement(); await tick(0); await tick(1);
    await tap("Agree and create account");
    expect(text(q('[role="alert"]'))).toBe("No answer came. This device may be offline: check the connection, then try again.");
  });

  it("a text that changed meanwhile is shown again with empty boxes, before or after the send", async () => {
    for (const late of [false, true]) {
      rec.otp.mockClear(); rec.rpc.mockReset(); rec.rpc.mockResolvedValue({ required: true, ok: true, docs: DOCS });
      await open(); await toAgreement(); await tick(0); await tick(1);
      if (late) { rec.rpc.mockResolvedValueOnce({ required: true, ok: true, docs: DOCS }); rec.otp.mockResolvedValueOnce({ error: { code: "unexpected_failure", message: "Database error saving new user" } }); }
      rec.rpc.mockResolvedValue({ required: true, ok: true, docs: NEW });
      await tap("Agree and create account");
      expect(rec.otp).toHaveBeenCalledTimes(late ? 1 : 0);
      expect(text(q('[role="alert"]'))).toBe(W.updated);
      expect(text()).toContain("Version 1.1");
      expect(all<HTMLInputElement>('input[type="checkbox"]').some((c) => c.checked)).toBe(false);
    }
  });

  it("new statements are shown from the start: the record never names one that was not on screen", async () => {
    await open(); await toAgreement(); await tick(0); await tick(1);
    rec.rpc.mockResolvedValue({ required: true, ok: true, docs: { ...DOCS, statements: { ...DOCS.statements, sha256: "s2" } } });
    await tap("Agree and create account");
    expect(rec.otp).not.toHaveBeenCalled();
    expect(text(q("h1"))).toBe("There is no real money here.");
    expect(text(q('[role="alert"]'))).toBe(W.updated);
    for (let i = 0; i < 4; i++) await tap("Next");
    await tap("Set up my account"); await tap("Read the agreement"); await tick(0); await tick(1); await tap("Agree and create account");
    expect(rec.otp.mock.calls[0][0].options.data.agreement.statements).toBe("s2");
  });

  it("an invite withdrawn on the way leads back to a field for another code", async () => {
    await open(); await toAgreement(); await tick(0); await tick(1);
    rec.rpc.mockResolvedValue({ required: true, ok: false, docs: null });
    await tap("Agree and create account");
    expect(q("#code")).not.toBeNull();
    expect(text(q('[role="alert"]'))).toContain("That code can't be used");
  });

  it("a wrong email is refused in words, and the way back keeps what was typed", async () => {
    rec.otp.mockResolvedValue({ error: { code: "unexpected_failure", message: "Database error saving new user" } });
    await open(); await toAgreement(); await tick(0); await tick(1);
    await tap("Agree and create account");
    expect(text(q('[role="alert"]'))).toContain("Use the address the invite was sent to");
    await tap("Back");
    expect(q<HTMLInputElement>("#email")!.value).toBe("sam@example.com");
  });

  it("without a usable code it asks for one, and shows no agreement to a stranger", async () => {
    rec.rpc.mockResolvedValue({ required: true, ok: false, docs: null });
    await open("");
    expect(q('[role="alert"]')).toBeNull();
    await type("#code", "0000-0000-0000-0000");
    await tap("Tell me");
    expect(text(q('[role="alert"]'))).toContain("That code can't be used");
    rec.rpc.mockResolvedValue({ required: true, ok: true, docs: DOCS });
    await tap("Tell me");
    expect(text(q("h1"))).toBe("There is no real money here.");
  });

  it("the privacy notice is a link beside the button, not a box", async () => {
    await open(); await toAgreement();
    await tap("privacy notice");
    expect(text(q('[role="dialog"]'))).toContain("Who is responsible");
  });
});

describe("a member's page", () => {
  const page = async (m: unknown) => { rec.rpc.mockResolvedValue(m); await mount(<Member name="Sam" canInvite={false} />); await settle(); };
  it("before the migration, or with nothing published, it is the page from before", async () => {
    for (const m of [null, mine({ required: false, agreed: null, privacy: null, docs: null })]) {
      await page(m);
      expect(text()).toContain("Welcome, Sam");
      expect(text()).not.toMatch(/agreed|Delete/);
    }
  });
  it("keeps the copy: version and time, to read and to download", async () => {
    await page(mine());
    expect(text()).toContain("What we agreed");
    await tap("Download");
    const [name, body, kind] = rec.save.mock.calls[0];
    expect([name, kind]).toEqual(["kaibo-agreement-1.0.txt", "text/plain"]);
    for (const w of [DOCS.terms.body.trimEnd(), DOCS.privacy.body.trimEnd(), "Privacy notice, version 1.0", "Fingerprint (SHA-256): t1", "2026-12-28T15:42:00Z"]) expect(body).toContain(w);
  });
  it("new terms come before anything else, say what changed, and a no keeps the old version", async () => {
    await page(mine({ ask: true, docs: NEW }));
    expect(text()).not.toContain("Welcome");
    for (const w of ["The terms changed", "14 days", "30 days", "version 1.0 stays valid"]) expect(text()).toContain(w);
    rec.rpc.mockResolvedValue(mine({ docs: NEW }));
    await tap("I don't agree");
    expect(rec.rpc).toHaveBeenLastCalledWith("kb_agreement_decline", { p_sha256: "t2", p_app: "web" });
    expect(text()).toContain("You kept version 1.0");
    expect(document.activeElement).toBe(q("#mem-h"));
    rec.rpc.mockResolvedValue(mine({ agreed: { ...NEW.terms, at: "2027-01-02T10:00:00Z" }, docs: NEW }));
    await tap("See version 1.1"); await tap("I agree to version 1.1");
    expect(rec.rpc).toHaveBeenLastCalledWith("kb_agreement_accept", { p_sha256: "t2", p_adult: null, p_app: "web" });
    expect(text()).not.toContain("You kept");
  });
  it("an account from before the terms agrees with both boxes, and has no older version to keep", async () => {
    await page(mine({ ask: true, agreed: null, privacy: null }));
    expect(button("I don't agree")).toBeUndefined();
    await tap("Agree");
    expect(text(q('[role="alert"]'))).toBe(W.both);
    await tick(0); await tick(1); await tap("Agree");
    expect(rec.rpc).toHaveBeenLastCalledWith("kb_agreement_accept", { p_sha256: "t1", p_adult: true, p_app: "web" });
  });
  it("says which version each change came with when one was skipped, and offers a new privacy notice", async () => {
    const two = { ...NEW, terms: { ...NEW.terms, version: "1.2", changes: [{ title: "A", before: "1", after: "2", version: "1.1" }, { title: "B", before: "3", after: "4", version: "1.2" }] } };
    await page(mine({ ask: true, docs: two }));
    expect(text()).toContain("Since version 1.1"); expect(text()).toContain("Since version 1.2");
    await page(mine({ docs: { ...DOCS, privacy: { ...DOCS.privacy, version: "1.1", sha256: "p2" } } }));
    expect(text()).toContain("The privacy notice is now version 1.1.");
  });
  it("an answer whose reply was lost is read back, not called unsaved", async () => {
    await page(mine({ ask: true, docs: NEW }));
    rec.rpc.mockImplementation(async (fn) => { if (fn === "kb_my_agreement") return mine({ docs: NEW }); throw new Error("no answer"); });
    await tap("I don't agree");
    expect(text()).toContain("Welcome, Sam");
  });
  it.each([["nobody can say", "Failed to fetch", null, "We couldn't confirm that your answer was saved. Check"], ["the server still asks", "Failed to fetch", "asks", "Your answer wasn't saved. Check"]])("an answer whose reply was lost, %s", async (_n, message, still, words) => {
    await page(mine({ ask: true, docs: NEW }));
    rec.rpc.mockImplementation(async (fn) => { if (fn === "kb_my_agreement" && still) return mine({ ask: true, docs: NEW }); throw new Error(message); });
    await tap("I don't agree");
    expect(text(q('[role="alert"]'))).toContain(words);
  });
  it("an answer the server refused wasn't saved, also when the second read fails", async () => {
    await page(mine({ ask: true, docs: NEW }));
    rec.rpc.mockImplementation(async (fn) => { throw fn === "kb_my_agreement" ? new Error("Failed to fetch") : Object.assign(new Error("no"), { code: "42501" }); });
    await tap("I don't agree");
    expect(text(q('[role="alert"]'))).toContain("Your answer wasn't saved.");
  });
  it("a delete whose reply was lost signs out only when the server says the account is gone", async () => {
    for (const member of [true, false]) {
      rec.rpc.mockReset(); rec.signOut.mockClear();
      await page(mine()); await tap("Delete my account");
      rec.rpc.mockImplementation(async (fn) => { if (fn === "kb_me") return { member }; throw new Error("not authorised"); });
      await doing(() => { q<HTMLButtonElement>("button.destructive")!.click(); }); await settle();
      expect(rec.signOut).toHaveBeenCalledTimes(member ? 0 : 1);
      if (member) expect(text(q('[role="alert"]'))).toContain("couldn't confirm");
    }
  });
  it("deletes the account only after a second, plain question", async () => {
    await page(mine());
    await tap("Delete my account");
    expect(rec.rpc).toHaveBeenCalledTimes(1);
    expect(text(q('[role="dialog"]'))).toContain("This can't be undone");
    rec.rpc.mockResolvedValue(true);
    await doing(() => { q<HTMLButtonElement>("button.destructive")!.click(); }); await settle();
    expect(rec.rpc).toHaveBeenLastCalledWith("kb_account_delete");
    expect(rec.signOut).toHaveBeenCalledWith({ scope: "local" });
  });
});

describe("the text format", () => {
  it("reads titles, paragraphs and lists, and leaves anything else as plain text", () => {
    expect(sections("intro\n\n## 1. A\n\none\ntwo\n\n- x\n- y\n\n<b>z</b>")).toEqual([
      { title: "", blocks: [{ kind: "p", text: "intro" }] },
      { title: "1. A", blocks: [{ kind: "p", text: "one two" }, { kind: "list", items: ["x", "y"] }, { kind: "p", text: "<b>z</b>" }] }]);
  });
  it("finds 14 numbered sections in the terms and five statements, and nothing the format does not know", () => {
    expect(sections(legal("terms")).map((s) => s.title.split(".")[0])).toEqual(Array.from({ length: 14 }, (_, i) => String(i + 1)));
    expect(sections(legal("statements"))).toHaveLength(5);
    for (const d of ["terms", "privacy", "statements"]) expect(legal(d)).not.toMatch(/\*\*|^#{1}\s|^#{3,}|\|/m);
  });
  it("there is no copy to save without an agreement", () => { expect(agreementFile(mine({ agreed: null }))).toBeNull(); });
});
