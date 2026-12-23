import { describe, expect, it } from "vitest";
import { KEEP_MS, behindText, newestRelease, parseRunning, releaseBehind } from "./release";

const mem = () => { const m = new Map<string, string>(); return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => { m.set(k, v); } }; };
const ok = (body: unknown) => Promise.resolve(new Response(JSON.stringify(body), { status: 200 }));

describe("#1255 release behind main", () => {
  it("reads the heartbeat's code label", () => {
    expect(parseRunning("rel-20261211-1@66ace2fe")).toEqual({ label: "rel-20261211-1", sha: "66ace2fe" });
    expect(parseRunning("66ace2fe")).toEqual({ label: null, sha: "66ace2fe" });
    expect(parseRunning("rel-20261211-1")).toEqual({ label: "rel-20261211-1", sha: null });
    expect(parseRunning("")).toBeNull();
  });
  it("picks the newest release tag by date and number", () => {
    expect(newestRelease(["rel-20261209-1", "rel-20261211-2", "v1", "rel-20261211-1"])).toBe("rel-20261211-2");
    expect(newestRelease(["v1"])).toBeNull();
  });
  it("asks GitHub once and keeps the answer for 30 minutes", async () => {
    const urls: string[] = [];
    const f = ((u: string) => { urls.push(u); return u.includes("/compare/") ? ok({ behind_by: 38 }) : ok([{ name: "rel-20261211-1" }, { name: "rel-20261212-1" }]); }) as unknown as typeof fetch;
    const s = mem();
    const a = await releaseBehind("66ace2fe", 1_000, f, s);
    expect(a).toMatchObject({ behind: 38, newest: "rel-20261212-1" });
    expect(urls[0]).toBe("https://api.github.com/repos/falconomad/kaibot/compare/main...66ace2fe?per_page=1");
    await releaseBehind("66ace2fe", 1_000 + KEEP_MS - 1, f, s);
    expect(urls).toHaveLength(2);
    await releaseBehind("66ace2fe", 1_000 + KEEP_MS + 1, f, s);
    expect(urls).toHaveLength(4);
  });
  it.each([404, 0])("after the rename asks the new name when the old one gives nothing (%s)", async (status) => {
    const f = ((u: string) => u.includes("/falconomad/kaibot/") ? (status ? Promise.resolve(new Response("", { status })) : Promise.reject(new TypeError("blocked")))
      : u.includes("/compare/") ? ok({ behind_by: 2 }) : ok([{ name: "rel-20261228-1" }])) as unknown as typeof fetch;
    expect(await releaseBehind("66ace2fe", 1, f, mem())).toMatchObject({ behind: 2, newest: "rel-20261228-1" });
  });
  it("fails when GitHub answers nothing", async () => {
    const f = (() => Promise.resolve(new Response("", { status: 403 }))) as unknown as typeof fetch;
    await expect(releaseBehind("66ace2fe", 1, f, mem())).rejects.toThrow();
  });
  it("says the line in words", () => {
    const r = { label: "rel-20261211-1", sha: "66ace2fe" };
    expect(behindText(r, { behind: 38, newest: null, at: 0 })).toBe("Main is 38 commits ahead of rel-20261211-1, the release the engine runs.");
    expect(behindText(r, { behind: 0, newest: null, at: 0 })).toBe("The engine runs rel-20261211-1, which is everything on main.");
    expect(behindText(r, undefined)).toMatch(/not known/);
  });
});
