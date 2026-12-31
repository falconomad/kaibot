// GET /intel/ (vercel.json sends that one address here; its other files go straight to kaibo-intel).
//
// kaibo-intel runs at /intel in a sandbox without this site's storage, because the sign-in is kept there. In that sandbox
// merely naming sessionStorage or localStorage throws, and on 31 Dec 2026 that left the owner with a menu over an empty
// page. So its page gets a small stand-in first: a storage that lives as long as the page does. The app then works
// whether or not it guards its storage, and the sandbox stays as it is.
//
// - One fixed address is read; nothing of the request (address, cookies, headers) is passed on.
// - When kaibo-intel does not answer as expected, the visitor is sent to its own address.
// Self-contained on purpose (no import), as most functions in api/. The sandbox itself is a header in vercel.json.

type Fetch = (input: string, init?: RequestInit) => Promise<Response>;

export const INTEL = "https://kaibo-intel.vercel.app/";
const CACHE = "public, max-age=0, s-maxage=60";

/** Runs before the app's own scripts; does nothing where the real storage may be used. */
export const STAND_IN = `<script>for (const name of ["localStorage", "sessionStorage"]) try { window[name] } catch {
  Object.defineProperty(window, name, { value: Object.create({
    getItem(k) { return Object.hasOwn(this, k) ? this[k] : null }, setItem(k, v) { this[k] = String(v) },
    removeItem(k) { delete this[k] }, clear() { for (const k of Object.keys(this)) delete this[k] },
    key(i) { return Object.keys(this)[i] ?? null }, get length() { return Object.keys(this).length } }) }) }</script>`;

export async function handle(req: Request, fetchFn: Fetch = fetch): Promise<Response> {
  if (req.method !== "GET" && req.method !== "HEAD") return new Response(null, { status: 405, headers: { allow: "GET, HEAD", "cache-control": "no-store" } });
  try {
    const r = await fetchFn(INTEL, { headers: { accept: "text/html" }, signal: AbortSignal.timeout(6000) });
    if (!r.ok) throw new Error(`answered ${r.status}`);
    const page = await r.text(), head = /<head(\s[^>]*)?>/i.exec(page);
    if (!head) throw new Error("no page");
    const at = head.index + head[0].length;
    return new Response(page.slice(0, at) + STAND_IN + page.slice(at), { headers: { "content-type": "text/html; charset=utf-8", "cache-control": CACHE } });
  } catch (e) {
    console.warn("intel: sent to its own address,", (e as Error).message.slice(0, 120));
    return new Response(null, { status: 302, headers: { location: INTEL, "cache-control": "no-store" } });
  }
}

export async function GET(request: Request): Promise<Response> {
  return handle(request);
}
export const HEAD = GET;
