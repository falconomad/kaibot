// Standard Web Push (RFC 8030) with message encryption (RFC 8291, aes128gcm of RFC 8188) and VAPID (RFC 8292), on
// the platform's own WebCrypto only: no npm package, no account. Runs in the Supabase Edge runtime (Deno) and in
// Node 22 (the tests: apps/web/src/webpush.test.ts checks it against RFC 8291's own example and decrypts what it
// makes). Apple's push service for the installed web app on an iPhone (web.push.apple.com), Google's (fcm.googleapis.com)
// and Mozilla's all take exactly this.

const enc = new TextEncoder();

export function b64u(bytes: Uint8Array): string {
  let s = "";
  for (const b of bytes) s += String.fromCharCode(b);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export function unb64u(s: string): Uint8Array {
  const t = s.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (s.length % 4)) % 4);
  return Uint8Array.from(atob(t), (c) => c.charCodeAt(0));
}

function concat(...parts: Uint8Array[]): Uint8Array {
  const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
  let i = 0;
  for (const p of parts) {
    out.set(p, i);
    i += p.length;
  }
  return out;
}

const buf = (u: Uint8Array): ArrayBuffer => u.buffer.slice(u.byteOffset, u.byteOffset + u.byteLength) as ArrayBuffer;

async function hkdf(salt: Uint8Array, ikm: Uint8Array, info: Uint8Array, bytes: number): Promise<Uint8Array> {
  const key = await crypto.subtle.importKey("raw", buf(ikm), "HKDF", false, ["deriveBits"]);
  const bits = await crypto.subtle.deriveBits({ name: "HKDF", hash: "SHA-256", salt: buf(salt), info: buf(info) }, key, bytes * 8);
  return new Uint8Array(bits);
}

/** A P-256 public key's x and y from its uncompressed form (0x04 || x || y). */
function xy(raw: Uint8Array): { x: string; y: string } {
  if (raw.length !== 65 || raw[0] !== 4) throw new Error("not an uncompressed P-256 public key");
  return { x: b64u(raw.slice(1, 33)), y: b64u(raw.slice(33, 65)) };
}

export interface EncryptOptions {
  /** RFC 8291's example fixes these; leave them out to get a fresh salt and key pair (always, in use). */
  salt?: Uint8Array;
  asPrivate?: Uint8Array;
  asPublic?: Uint8Array;
  recordSize?: number;
}

/** The body of one push message: aes128gcm, one record, the application server's ephemeral key as key id. */
export async function encrypt(plaintext: Uint8Array, p256dh: string, auth: string, o: EncryptOptions = {}): Promise<Uint8Array> {
  const uaPublic = unb64u(p256dh);
  const authSecret = unb64u(auth);
  if (authSecret.length !== 16) throw new Error("the subscription's auth secret is not 16 bytes");
  const salt = o.salt ?? crypto.getRandomValues(new Uint8Array(16));
  let asPriv: CryptoKey;
  let asPublic: Uint8Array;
  if (o.asPrivate && o.asPublic) {
    asPublic = o.asPublic;
    asPriv = await crypto.subtle.importKey("jwk", { kty: "EC", crv: "P-256", d: b64u(o.asPrivate), ...xy(asPublic), ext: true },
      { name: "ECDH", namedCurve: "P-256" }, false, ["deriveBits"]);
  } else {
    const pair = (await crypto.subtle.generateKey({ name: "ECDH", namedCurve: "P-256" }, true, ["deriveBits"])) as CryptoKeyPair;
    asPriv = pair.privateKey;
    asPublic = new Uint8Array(await crypto.subtle.exportKey("raw", pair.publicKey));
  }
  const uaKey = await crypto.subtle.importKey("raw", buf(uaPublic), { name: "ECDH", namedCurve: "P-256" }, false, []);
  const ecdh = new Uint8Array(await crypto.subtle.deriveBits({ name: "ECDH", public: uaKey }, asPriv, 256));
  const ikm = await hkdf(authSecret, ecdh, concat(enc.encode("WebPush: info\0"), uaPublic, asPublic), 32);
  const cek = await hkdf(salt, ikm, enc.encode("Content-Encoding: aes128gcm\0"), 16);
  const nonce = await hkdf(salt, ikm, enc.encode("Content-Encoding: nonce\0"), 12);
  const rs = o.recordSize ?? 4096;
  if (plaintext.length + 1 + 16 > rs) throw new Error("the message is too long for one record");
  const key = await crypto.subtle.importKey("raw", buf(cek), "AES-GCM", false, ["encrypt"]);
  const sealed = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv: buf(nonce) }, key, buf(concat(plaintext, new Uint8Array([2])))));
  const header = new Uint8Array(21);
  header.set(salt, 0);
  new DataView(header.buffer).setUint32(16, rs);
  header[20] = asPublic.length;
  return concat(header, asPublic, sealed);
}

/** A VAPID key pair for the sender: the public half as Web Push wants it (65 bytes, URL-safe base64), the private
 *  half as a JWK string (kept in Vault, never logged). */
export async function generateVapidKeys(): Promise<{ publicKey: string; privateJwk: string }> {
  const pair = (await crypto.subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, true, ["sign", "verify"])) as CryptoKeyPair;
  const raw = new Uint8Array(await crypto.subtle.exportKey("raw", pair.publicKey));
  const jwk = await crypto.subtle.exportKey("jwk", pair.privateKey);
  return { publicKey: b64u(raw), privateJwk: JSON.stringify({ kty: jwk.kty, crv: jwk.crv, x: jwk.x, y: jwk.y, d: jwk.d }) };
}

/** The private JWK from the public key (65-byte point) and the private key: its scalar d (URL-safe base64, as
 *  `web-push generate-vapid-keys` prints it) or a JWK already. Checks that the two halves belong together. */
export function privateJwkFrom(publicKey: string, privateKey: string): string {
  const { x, y } = xy(unb64u(publicKey));
  if (privateKey.startsWith("{")) {
    const j = JSON.parse(privateKey) as { x?: string; y?: string; d?: string };
    if (!j.d || (j.x && j.x !== x) || (j.y && j.y !== y)) throw new Error("the VAPID private key does not match the public key");
    return JSON.stringify({ kty: "EC", crv: "P-256", x, y, d: j.d });
  }
  if (!/^[A-Za-z0-9_-]{43}$/.test(privateKey) || unb64u(privateKey).length !== 32) throw new Error("the VAPID private key is not 32 bytes");
  return JSON.stringify({ kty: "EC", crv: "P-256", x, y, d: privateKey });
}

/** `Authorization: vapid t=<JWT>, k=<public key>` for one push service (its origin is the token's audience). */
export async function vapidAuthorization(endpoint: string, subject: string, publicKey: string, privateJwk: string,
                                         nowS = Math.floor(Date.now() / 1000)): Promise<string> {
  const key = await crypto.subtle.importKey("jwk", { ...JSON.parse(privateJwk), ext: true }, { name: "ECDSA", namedCurve: "P-256" }, false, ["sign"]);
  const head = b64u(enc.encode(JSON.stringify({ typ: "JWT", alg: "ES256" })));
  const claims = b64u(enc.encode(JSON.stringify({ aud: new URL(endpoint).origin, exp: nowS + 12 * 3600, sub: subject })));
  const sig = new Uint8Array(await crypto.subtle.sign({ name: "ECDSA", hash: "SHA-256" }, key, buf(enc.encode(`${head}.${claims}`))));
  return `vapid t=${head}.${claims}.${b64u(sig)}, k=${publicKey}`;
}

/** X7-3 (#1673): the push services browsers use, by the host of the endpoint (vendor docs read 17 Dec 2026: Apple
 *  "allow https://*.push.apple.com"; Google fcm.googleapis.com and the older android.googleapis.com/gcm/send; Mozilla
 *  updates.push.services.mozilla.com; Microsoft WNS *.notify.windows.com). The same list as migration 0098's
 *  kaibot.notify_push_endpoint_ok: https, one of these hosts, no port or user-info, a path, at most 1024 characters.
 *  Nothing is ever POSTed anywhere else. */
export const PUSH_ENDPOINT =
  /^https:\/\/(([a-z0-9-]+\.)*push\.apple\.com|fcm\.googleapis\.com|android\.googleapis\.com|updates\.push\.services\.mozilla\.com|([a-z0-9-]+\.)*notify\.windows\.com)\/[^\s\\]*$/i;

export function isPushEndpoint(endpoint: string): boolean {
  return typeof endpoint === "string" && endpoint.length <= 1024 && PUSH_ENDPOINT.test(endpoint);
}

export interface Subscription { endpoint: string; p256dh: string; auth: string }
export interface Vapid { publicKey: string; privateJwk: string; subject: string }
export interface PushMessage { title: string; body: string; url: string; tag?: string | null }

/** The request for one push: method, headers and the encrypted body. The message is JSON {title, body, url, tag};
 *  the app's service worker shows it (apps/web/src/pwa/sw.ts). Apple's limit is 4 kB: the texts are short. */
export async function pushRequest(sub: Subscription, msg: PushMessage, vapid: Vapid,
                                  o: { ttl?: number; urgency?: "very-low" | "low" | "normal" | "high"; topic?: string } = {}) {
  if (!/^https:\/\/[^\s]+$/.test(sub.endpoint)) throw new Error("not an https push endpoint");
  if (!isPushEndpoint(sub.endpoint)) throw new Error("not an https endpoint of a browser's push service");
  const payload = enc.encode(JSON.stringify({ title: msg.title, body: msg.body, url: msg.url, tag: msg.tag ?? undefined }));
  const body = await encrypt(payload, sub.p256dh, sub.auth);
  const headers: Record<string, string> = {
    "Content-Encoding": "aes128gcm",
    "Content-Type": "application/octet-stream",
    TTL: String(Math.max(0, Math.floor(o.ttl ?? 86400))),
    Urgency: o.urgency ?? "normal",
    Authorization: await vapidAuthorization(sub.endpoint, vapid.subject, vapid.publicKey, vapid.privateJwk),
  };
  if (o.topic) headers.Topic = o.topic.replace(/[^A-Za-z0-9_-]/g, "").slice(0, 32);
  return { url: sub.endpoint, init: { method: "POST", headers, body } };
}
