// R9 (#1457): rulesRpc.draftRule calls the Edge Function rule-draft (PR #1505), not an RPC. A 404 from the gateway is
// "not switched on" (null); the function's errors {code, message, hint} come through for lib/ruleDraft.draftError.
import { beforeEach, describe, expect, it, vi } from "vitest";

const io = vi.hoisted(() => ({ invoke: vi.fn(), rpc: vi.fn() }));
vi.mock("./api", () => ({ supa: { functions: { invoke: io.invoke } }, optionalRpc: io.rpc }));
import { drafterError } from "./rulesRpcCore";
import { rulesRpc } from "./rulesRpc";

/** What supabase-js gives for a non-2xx answer: a FunctionsHttpError whose context is the Response. */
const httpError = (status: number, body: unknown) => {
  const e = new Error("Edge Function returned a non-2xx status code") as Error & { context: Response };
  e.name = "FunctionsHttpError";
  e.context = new Response(typeof body === "string" ? body : JSON.stringify(body), { status });
  return e;
};

beforeEach(() => { io.invoke.mockReset(); io.rpc.mockReset(); });

describe("rulesRpc.draftRule", () => {
  it("invokes rule-draft with the text and answers its body", async () => {
    const body = { draft: { name: "x" }, suggested: ["name"], refused: null, logged_id: 7 };
    io.invoke.mockResolvedValue({ data: body, error: null });
    await expect(rulesRpc.draftRule("steady risers")).resolves.toEqual(body);
    expect(io.invoke).toHaveBeenCalledWith("rule-draft", { body: { text: "steady risers" } });
    expect(io.rpc).not.toHaveBeenCalled();
  });

  it("is null while the function is not deployed (the gateway's 404)", async () => {
    io.invoke.mockResolvedValue({ data: null, error: httpError(404, { code: "NOT_FOUND", message: "Requested function was not found" }) });
    await expect(rulesRpc.draftRule("x")).resolves.toBeNull();
    io.invoke.mockResolvedValue({ data: null, error: httpError(404, "Not Found") });
    await expect(rulesRpc.draftRule("x")).resolves.toBeNull();
  });

  it("throws the function's {code, message, hint}", async () => {
    io.invoke.mockResolvedValue({ data: null, error: httpError(429, { code: "KB429", message: "the drafter's 20 drafts for today are used", hint: "again tomorrow (New York time)" }) });
    await expect(rulesRpc.draftRule("x")).rejects.toEqual({ code: "KB429", message: "the drafter's 20 drafts for today are used", hint: "again tomorrow (New York time)" });
    io.invoke.mockResolvedValue({ data: null, error: httpError(502, { code: "KB503", message: "the drafter could not answer just now", logged_id: 4 }) });
    await expect(rulesRpc.draftRule("x")).rejects.toEqual({ code: "KB503", message: "the drafter could not answer just now" });
    io.invoke.mockResolvedValue({ data: null, error: httpError(403, { code: "42501", message: "only the owner" }) });
    await expect(rulesRpc.draftRule("x")).rejects.toMatchObject({ code: "42501" });
    io.invoke.mockResolvedValue({ data: null, error: httpError(400, { code: "22023", message: "the text is empty" }) });
    await expect(rulesRpc.draftRule("x")).rejects.toMatchObject({ code: "22023", message: "the text is empty" });
  });

  it("a database 404 from inside the function is an error, not 'not switched on'", async () => {
    await expect(drafterError(httpError(404, { code: "P0002", message: "no menu" }))).resolves.toEqual({ code: "P0002", message: "no menu" });
  });

  it("a network failure (no Response) is an error with words", async () => {
    const e = new Error("Failed to send a request to the Edge Function"); e.name = "FunctionsFetchError";
    io.invoke.mockResolvedValue({ data: null, error: e });
    await expect(rulesRpc.draftRule("x")).rejects.toEqual({ code: "fetch", message: "the drafter could not be reached" });
  });

  it("a non-JSON error body keeps the status as its code", async () => {
    await expect(drafterError(httpError(500, "<html>"))).resolves.toEqual({ code: "500", message: "HTTP 500" });
  });

  it("linkDraft stays an RPC", async () => {
    io.rpc.mockResolvedValue({ rule: {} });
    await rulesRpc.linkDraft("5", "7");
    expect(io.rpc).toHaveBeenCalledWith("kb_rule_draft_link", { p_id: 5, p_draft_id: 7 });
    expect(io.invoke).not.toHaveBeenCalled();
  });
});
