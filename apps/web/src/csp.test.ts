// Audit 2 ticket 7.3 (#713): the Content-Security-Policy in vercel.json, sent Report-Only first, ENFORCED since the
// fourth audit's O-11 (#1271; checked in a real browser by scripts/csp_check.py, `npm run check:csp`). It must name
// every origin the browser really uses, or the dashboard breaks:
// - scripts: our own files and the one inline script (the theme before the first paint, #720) by its hash; no inline
//   handler at all (X7-4, #1674: the Google Fonts sheet and its onload are gone, so no 'unsafe-hashes');
// - styles and fonts: our own files only (no Google Fonts);
// - images: the logo sources of components/StockBadge.tsx (tickerlogos, our list's Finnhub URLs, FMP) and data: (no blob:: the one Blob URL, the CSV download, is a link, X7-5 #1681);
// - connect: our /api/* functions ('self') and the Supabase project, over https and wss (the price stream); and the
//   logo CDN, because the service worker (src/pwa/sw.ts) fetches its logos itself, under sw.js's own copy of this
//   policy, where a fetch is connect-src (enforcing it without that host broke every logo; no report showed it);
// - Alpaca is not there on purpose: only the server functions in api/ call it, never the browser.
import { describe, expect, it } from "vitest";
import VERCEL from "../vercel.json";
import META from "./data/symbols.json";
import html from "../index.html?raw";
import py from "../../../src/kaibot/engine/config.py?raw";
import { TICKERLOGOS } from "./lib/logos";
import { fmpLogo } from "./components/StockBadge";
import { PREPAINT } from "./lib/theme";
import { LOGO_HOST } from "./pwa/sw";

type Header = { key: string; value: string };
const all = (VERCEL as { headers: { source: string; headers: Header[] }[] }).headers.find((h) => h.source === "/(.*)")!;
const csp = all.headers.find((h) => h.key === "Content-Security-Policy")?.value ?? "";
const directive = (name: string) =>
  (csp.split(";").map((d) => d.trim().split(/\s+/)).find(([n]) => n === name) ?? []).slice(1);
const origin = (u: string) => new URL(u).origin;

const header = (k: string) => all.headers.find((h) => h.key === k)?.value;
const ruleFor = (source: string) => (VERCEL as { headers: { source: string; headers: Header[] }[] }).headers.find((h) => h.source === source)?.headers;

describe("the other security headers (X7-5, #1681) and the cache of hashed files (P7-11, #1678)", () => {
  it("denies every device feature the app does not use, isolates the window, and pins HTTPS", () => {
    expect(header("Permissions-Policy")).toBe("camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()");
    expect(header("Cross-Origin-Opener-Policy")).toBe("same-origin");
    expect(header("Strict-Transport-Security")).toBe("max-age=63072000; includeSubDomains; preload");
    expect(directive("upgrade-insecure-requests")).toEqual([]);
    expect(csp).toMatch(/(^|; )upgrade-insecure-requests(;|$)/);
  });
  it("hashed scripts and styles, and the fonts, are kept a year; the page and sw.js are not", () => {
    for (const s of ["/assets/(.*)", "/fonts/(.*)"]) expect(ruleFor(s)).toEqual([{ key: "Cache-Control", value: "public, max-age=31536000, immutable" }]);
    expect(ruleFor("/sw.js")).toEqual([{ key: "Cache-Control", value: "no-cache" }]);
    expect(all.headers.some((h) => h.key === "Cache-Control")).toBe(false);
  });
});

describe("Content-Security-Policy (enforced)", () => {
  it("is sent on every path, enforcing, with a safe default", () => {
    expect(csp).not.toBe("");
    expect(all.headers.some((h) => h.key === "Content-Security-Policy-Report-Only")).toBe(false); // O-11: no report-only copy
    expect(directive("default-src")).toEqual(["'self'"]);
    expect(directive("object-src")).toEqual(["'none'"]);
    expect(directive("base-uri")).toEqual(["'self'"]);
    expect(csp).not.toMatch(/'unsafe-inline'|'unsafe-eval'|\*/);
  });

  it("allows index.html's theme script by hash, and nothing inline else: no inline handler, no 'unsafe-hashes'", async () => {
    const handlers = [...html.matchAll(/\son[a-z]+="([^"]*)"/g)].map((m) => m[1]);
    expect(handlers).toEqual([]);
    const sha256 = async (s: string) =>
      btoa(String.fromCharCode(...new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(s)))));
    // the one inline <script> block: the theme before the first paint (#720, lib/theme.ts PREPAINT), by its hash
    const blocks = [...html.matchAll(/<script(?![^>]*\ssrc=)[^>]*>([\s\S]*?)<\/script>/g)].map((m) => m[1]);
    expect(blocks).toEqual([PREPAINT]);
    const inline = await Promise.all(blocks.map(async (b) => `'sha256-${await sha256(b)}'`));
    expect(directive("script-src")).toEqual(["'self'", ...inline]);
  });

  it("allows every logo source the badges use", () => {
    const img = directive("img-src");
    const used = new Set([origin(TICKERLOGOS), origin(fmpLogo("AAPL"))]);
    for (const m of Object.values(META as Record<string, { logo?: string | null }>)) if (m.logo) used.add(origin(m.logo));
    for (const o of used) expect(img).toContain(o);
    expect(img).toEqual(expect.arrayContaining(["'self'", "data:"]));
    expect(img).not.toContain("blob:");
    expect(`https://${LOGO_HOST}`).toBe(origin(TICKERLOGOS)); // the worker's logo host is the badges' tickerlogos
  });

  it("styles and fonts come from this site only: no stylesheet or font from another host (X7-4, #1674)", () => {
    const sheets = [...html.matchAll(/<link[^>]+rel="stylesheet"[^>]*>/g)].map((m) => /href="([^"]+)"/.exec(m[0])![1]);
    expect(sheets.filter((s) => /^https?:/.test(s))).toEqual([]);
    expect(html).not.toMatch(/fonts\.googleapis|fonts\.gstatic/);
    expect(directive("style-src")).toEqual(["'self'"]);
    expect(directive("font-src")).toEqual(["'self'"]);
  });

  it("sends its reports to our own /api/csp-report, by report-uri and the Reporting API (#892)", () => {
    expect(directive("report-uri")).toEqual(["/api/csp-report"]);
    expect(directive("report-to")).toEqual(["csp"]);
    expect(all.headers.find((h) => h.key === "Reporting-Endpoints")?.value).toBe('csp="/api/csp-report"');
    expect((VERCEL as { functions: Record<string, unknown> }).functions["api/csp-report.ts"]).toBeTruthy();
  });

  it("allows the Supabase project the engine and the scripts name, over https and wss, and no broker", () => {
    const url = /DEFAULT_SUPABASE_URL = "([^"]+)"/.exec(py)![1];
    const host = new URL(url).host;
    // #1255: plus GitHub's public REST API (Safety's "main is N commits ahead of the running release"; no token)
    // O-11 (#1271): the logo CDN, for the service worker's own fetch of each logo (src/pwa/sw.ts LOGO_HOST)
    expect(directive("connect-src")).toEqual(["'self'", `https://${host}`, `wss://${host}`, "https://api.github.com",
      `https://${LOGO_HOST}`]);
    expect(csp).not.toMatch(/alpaca/);
  });
});
