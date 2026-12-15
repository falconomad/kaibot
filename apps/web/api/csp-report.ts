// POST /api/csp-report: where browsers send Content-Security-Policy violation reports (third audit O-16 / 14.5, #892).
//
// The CSP in vercel.json was Report-Only (#713) and is enforced since O-11 (#1271): a violation is now a blocked request,
// and its report still lands here. Before this endpoint a violation showed only in that one browser's console,
// so nobody could know whether switching the policy to enforcing would break something. With `report-uri` (and the
// Reporting API's `report-to csp` with the Reporting-Endpoints header), the browser posts each violation here, and
// one log line per violation lands in Vercel's function logs.
//
// - Public and unauthenticated by nature (a browser sends it without a session), so it is narrow:
//   POST only; a body of at most 8 KB; the two report formats only (`application/csp-report`, the legacy report-uri
//   body {"csp-report": {...}}, and `application/reports+json`, the Reporting API's array of {type, body});
//   a per-instance limit per caller and in all.
// - It keeps nothing and logs only two fields per violation: the directive and the blocked origin (scheme, host and
//   port; never a path, a query, the page's URL, a script sample or the caller's address).
// - Every accepted or refused body is answered 204 (or 405, 413, 415, 429), never with content, and never cached.
// Self-contained on purpose (no import), as the other functions in api/.

export const MAX_BODY = 8 * 1024;
const TYPES = ["application/csp-report", "application/reports+json", "application/json"];
const DIRECTIVE = /^[a-z][a-z-]{1,40}$/;

/** Sliding-window counters, per instance (a cold start begins empty; enough to stop a loop or a flood). */
export function newLimits({ perIp = 30, total = 300, windowMs = 60_000 } = {}) {
  const hits = new Map<string, number[]>();
  const take = (key: string, max: number, now: number): boolean => {
    const ts = (hits.get(key) ?? []).filter((t) => now - t < windowMs);
    if (ts.length >= max) { hits.set(key, ts); return false; }
    ts.push(now);
    hits.set(key, ts);
    if (hits.size > 5000) for (const [k, v] of hits) if (!v.some((t) => now - t < windowMs)) hits.delete(k);
    return true;
  };
  return { allow: (ip: string, now: number) => take(`ip:${ip}`, perIp, now) && take("all", total, now) };
}
type Limits = ReturnType<typeof newLimits>;
const LIMITS = newLimits();

/** A blocked URI as browsers send it -> its origin only, or a keyword ("inline", "eval", "data", ...). */
export function blockedOrigin(v: unknown): string {
  if (typeof v !== "string" || !v) return "unknown";
  const s = v.trim().slice(0, 500);
  if (/^[a-z-]{1,20}$/.test(s)) return s;                       // "inline", "eval", "data", "blob", "self", ...
  try {
    const u = new URL(s);
    if (u.protocol === "http:" || u.protocol === "https:" || u.protocol === "wss:" || u.protocol === "ws:") return u.origin;
    return u.protocol.replace(/:$/, "");                          // data:, blob:, chrome-extension: -> the scheme only
  } catch {
    return "unknown";
  }
}

const directiveOf = (v: unknown): string => {
  const d = typeof v === "string" ? v.trim().split(/\s+/)[0].toLowerCase() : "";
  return DIRECTIVE.test(d) ? d : "unknown";
};

/** The violations of one body, as [directive, blocked origin] pairs; [] when the body is not a CSP report. */
export function violations(body: unknown): [string, string][] {
  const out: [string, string][] = [];
  const one = (r: unknown, effective: string, blocked: string) => {
    if (!r || typeof r !== "object") return;
    const o = r as Record<string, unknown>;
    out.push([directiveOf(o[effective] ?? o["violated-directive"] ?? o.violatedDirective), blockedOrigin(o[blocked])]);
  };
  if (Array.isArray(body)) {                                     // the Reporting API
    for (const r of body.slice(0, 20))
      if (r && typeof r === "object" && (r as Record<string, unknown>).type === "csp-violation")
        one((r as Record<string, unknown>).body, "effectiveDirective", "blockedURL");
  } else if (body && typeof body === "object" && "csp-report" in body) {
    one((body as Record<string, unknown>)["csp-report"], "effective-directive", "blocked-uri");
  }
  return out;
}

const empty = (status: number, extra: Record<string, string> = {}) =>
  new Response(null, { status, headers: { "cache-control": "no-store", ...extra } });

export async function handle(req: Request, limits: Limits = LIMITS, now = Date.now(),
                             log: (line: string) => void = (l) => console.warn(l)): Promise<Response> {
  if (req.method !== "POST") return empty(405, { allow: "POST" });
  const type = (req.headers.get("content-type") ?? "").split(";")[0].trim().toLowerCase();
  if (!TYPES.includes(type)) return empty(415);
  const declared = Number(req.headers.get("content-length") ?? "0");
  if (declared > MAX_BODY) return empty(413);
  const ip = (req.headers.get("x-real-ip") || req.headers.get("x-forwarded-for")?.split(",")[0] || "unknown").trim();
  if (!limits.allow(ip, now)) return empty(429, { "retry-after": "60" });
  let text: string;
  try {
    const buf = await req.arrayBuffer();
    if (buf.byteLength > MAX_BODY) return empty(413);
    text = new TextDecoder().decode(buf);
  } catch {
    return empty(204);
  }
  let body: unknown;
  try {
    body = JSON.parse(text);
  } catch {
    return empty(204);                                           // not JSON: dropped, without a word
  }
  for (const [directive, blocked] of violations(body)) log(`csp-report: ${directive} blocked ${blocked}`);
  return empty(204);
}

export async function POST(request: Request): Promise<Response> {
  return handle(request);
}
export const GET = POST;   // answered 405 by handle
