// The /api/csp-report function (api/csp-report.ts, #892, third audit O-16): where browsers post CSP violations.
// 1. POST only, the two report formats only, at most 8 KB, a per-instance limit; every answer is empty and not cached.
// 2. One log line per violation, with only the directive and the blocked origin: never a path, a query, the page's
//    URL, a script sample or the caller's address.
import { describe, expect, it } from "vitest";
import { MAX_BODY, blockedOrigin, handle, newLimits, violations } from "../api/csp-report";

const LEGACY = {
  "csp-report": {
    "document-uri": "https://kaibo.example/engine?token=secret", "violated-directive": "img-src 'self'",
    "effective-directive": "img-src", "blocked-uri": "https://evil.example:8443/path/x.png?u=1", "script-sample": "alert(1)",
  },
};
const API = [
  { type: "csp-violation", url: "https://kaibo.example/x", body: { effectiveDirective: "script-src-elem", blockedURL: "inline",
    documentURL: "https://kaibo.example/x?y=1", sample: "console.log(1)" } },
  { type: "deprecation", body: { id: "x" } },
];
const post = (body: string, type = "application/csp-report", ip = "198.51.100.7") =>
  new Request("https://kaibo.example/api/csp-report", { method: "POST", body, headers: { "content-type": type, "x-forwarded-for": ip } });

async function run(req: Request, limits = newLimits()) {
  const lines: string[] = [];
  const res = await handle(req, limits, 1_000_000, (l) => lines.push(l));
  return { res, lines };
}

describe("csp-report", () => {
  it("logs the legacy report-uri body as one line: the directive and the blocked origin only", async () => {
    const { res, lines } = await run(post(JSON.stringify(LEGACY)));
    expect(res.status).toBe(204);
    expect(await res.text()).toBe("");
    expect(res.headers.get("cache-control")).toBe("no-store");
    expect(lines).toEqual(["csp-report: img-src blocked https://evil.example:8443"]);
    const all = lines.join("\n");
    for (const leak of ["path", "u=1", "token", "secret", "alert", "198.51.100.7", "kaibo.example"]) expect(all).not.toContain(leak);
  });

  it("logs the Reporting API's csp-violation entries and ignores other report types", async () => {
    const { res, lines } = await run(post(JSON.stringify(API), "application/reports+json"));
    expect(res.status).toBe(204);
    expect(lines).toEqual(["csp-report: script-src-elem blocked inline"]);
  });

  it("refuses other methods, other content types and bodies over 8 KB", async () => {
    expect((await run(new Request("https://kaibo.example/api/csp-report"))).res.status).toBe(405);
    expect((await run(post("{}", "text/plain"))).res.status).toBe(415);
    const big = JSON.stringify({ "csp-report": { "blocked-uri": "x".repeat(MAX_BODY) } });
    const r = await run(post(big));
    expect(r.res.status).toBe(413);
    expect(r.lines).toEqual([]);
  });

  it("drops a body that is not a report without a word", async () => {
    for (const b of ["not json", "[]", "{}", "null", JSON.stringify({ "csp-report": "x" })]) {
      const { res, lines } = await run(post(b));
      expect(res.status, b).toBe(204);
      expect(lines, b).toEqual([]);
    }
  });

  it("limits each caller and all callers per instance", async () => {
    const limits = newLimits({ perIp: 2, total: 3 });
    const body = JSON.stringify(LEGACY);
    const codes = [];
    for (const ip of ["a", "a", "a", "b", "c"]) codes.push((await handle(post(body, undefined, ip), limits, 1, () => {})).status);
    expect(codes).toEqual([204, 204, 429, 204, 429]);
  });

  it("reduces any blocked URI to an origin or a keyword", () => {
    expect(blockedOrigin("https://a.example/x?y")).toBe("https://a.example");
    expect(blockedOrigin("wss://s.example:9/p")).toBe("wss://s.example:9");
    expect(blockedOrigin("inline")).toBe("inline");
    expect(blockedOrigin("data:image/png;base64,AAAA")).toBe("data");
    expect(blockedOrigin("chrome-extension://abc/script.js")).toBe("chrome-extension");
    for (const bad of ["", "::", 42, null, undefined]) expect(blockedOrigin(bad as never)).toBe("unknown");
    expect(violations({ "csp-report": { "violated-directive": "style-src 'self'", "blocked-uri": "eval" } })).toEqual([["style-src", "eval"]]);
  });
});
