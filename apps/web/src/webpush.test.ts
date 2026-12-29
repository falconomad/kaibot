// The push sender's encryption and VAPID signing (supabase/functions/notify-send/webpush.ts, migration 0074), run
// here because the web job is where TypeScript is tested. RFC 8291's own example must come out byte for byte, a fresh
// message must decrypt with the browser's half of the keys, and the VAPID token must verify with the public key.
import { describe, expect, it } from "vitest";
import { planWords } from "../../../supabase/functions/notify-send/planwords";
import { b64u, encrypt, generateVapidKeys, privateJwkFrom, pushRequest, unb64u, vapidAuthorization } from "../../../supabase/functions/notify-send/webpush";

const enc = new TextEncoder();
const buf = (u: Uint8Array): ArrayBuffer => u.buffer.slice(u.byteOffset, u.byteOffset + u.byteLength) as ArrayBuffer;

async function hkdf(salt: Uint8Array, ikm: Uint8Array, info: Uint8Array, n: number) {
  const k = await crypto.subtle.importKey("raw", buf(ikm), "HKDF", false, ["deriveBits"]);
  return new Uint8Array(await crypto.subtle.deriveBits({ name: "HKDF", hash: "SHA-256", salt: buf(salt), info: buf(info) }, k, n * 8));
}

/** What the browser does with a push body (RFC 8291 section 3.4, RFC 8188), written apart from the sender's code. */
async function decrypt(body: Uint8Array, uaPriv: CryptoKey, uaPublic: Uint8Array, auth: Uint8Array): Promise<string> {
  const salt = body.slice(0, 16);
  const idlen = body[20];
  const asPublic = body.slice(21, 21 + idlen);
  const asKey = await crypto.subtle.importKey("raw", buf(asPublic), { name: "ECDH", namedCurve: "P-256" }, false, []);
  const ecdh = new Uint8Array(await crypto.subtle.deriveBits({ name: "ECDH", public: asKey }, uaPriv, 256));
  const info = new Uint8Array([...enc.encode("WebPush: info\0"), ...uaPublic, ...asPublic]);
  const ikm = await hkdf(auth, ecdh, info, 32);
  const cek = await hkdf(salt, ikm, enc.encode("Content-Encoding: aes128gcm\0"), 16);
  const nonce = await hkdf(salt, ikm, enc.encode("Content-Encoding: nonce\0"), 12);
  const key = await crypto.subtle.importKey("raw", buf(cek), "AES-GCM", false, ["decrypt"]);
  const plain = new Uint8Array(await crypto.subtle.decrypt({ name: "AES-GCM", iv: buf(nonce) }, key, buf(body.slice(21 + idlen))));
  let end = plain.length - 1;
  while (end >= 0 && plain[end] === 0) end--;
  expect(plain[end]).toBe(2);  // the last record's delimiter
  return new TextDecoder().decode(plain.slice(0, end));
}

describe("web push encryption (RFC 8291)", () => {
  it("makes RFC 8291 appendix A's message byte for byte", async () => {
    const body = await encrypt(enc.encode("When I grow up, I want to be a watermelon"),
      "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4", "BTBZMqHH6r4Tts7J_aSIgg", {
        salt: unb64u("DGv6ra1nlYgDCS1FRnbzlw"),
        asPrivate: unb64u("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"),
        asPublic: unb64u("BP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A8"),
      });
    expect(b64u(body)).toBe("DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN");
  });

  it("a real notification decrypts on the browser's side, under Apple's 4 kB", async () => {
    const ua = (await crypto.subtle.generateKey({ name: "ECDH", namedCurve: "P-256" }, true, ["deriveBits"])) as CryptoKeyPair;
    const uaPublic = new Uint8Array(await crypto.subtle.exportKey("raw", ua.publicKey));
    const auth = crypto.getRandomValues(new Uint8Array(16));
    const vapid = { ...(await generateVapidKeys()), subject: "https://kaibot-zeta.vercel.app" };
    const msg = { title: "Sold 140 PFE at $28.38 · ▼ −$17.35", body: "Wed 9 Dec, 21:50 (15:50 ET) · $3,973.20 in total", url: "/activity", tag: "order-2026-12-09-PFE-sell" };
    const { url, init } = await pushRequest({ endpoint: "https://web.push.apple.com/QWERTY", p256dh: b64u(uaPublic), auth: b64u(auth) },
      msg, { publicKey: vapid.publicKey, privateJwk: vapid.privateJwk, subject: vapid.subject },
      { ttl: 3600, urgency: "high", topic: msg.tag });
    expect(url).toBe("https://web.push.apple.com/QWERTY");
    expect(init.headers).toMatchObject({ "Content-Encoding": "aes128gcm", TTL: "3600", Urgency: "high", Topic: "order-2026-12-09-PFE-sell" });
    expect(init.body.length).toBeLessThan(4096);
    expect(JSON.parse(await decrypt(init.body, ua.privateKey, uaPublic, auth))).toEqual(msg);
  });
});

describe("VAPID (RFC 8292)", () => {
  it("signs a token for the push service's origin that verifies with the public key", async () => {
    const v = await generateVapidKeys();
    expect(unb64u(v.publicKey)).toHaveLength(65);
    expect(v.publicKey).toMatch(/^[A-Za-z0-9_-]{87}$/);
    const h = await vapidAuthorization("https://web.push.apple.com/abc?x=1", "https://kaibot-zeta.vercel.app", v.publicKey, v.privateJwk, 1_765_000_000);
    const m = /^vapid t=([^.]+)\.([^.]+)\.([^,]+), k=(.+)$/.exec(h)!;
    expect(m[4]).toBe(v.publicKey);
    const claims = JSON.parse(new TextDecoder().decode(unb64u(m[2])));
    expect(claims).toEqual({ aud: "https://web.push.apple.com", exp: 1_765_000_000 + 43200, sub: "https://kaibot-zeta.vercel.app" });
    const pub = await crypto.subtle.importKey("raw", buf(unb64u(v.publicKey)), { name: "ECDSA", namedCurve: "P-256" }, false, ["verify"]);
    const ok = await crypto.subtle.verify({ name: "ECDSA", hash: "SHA-256" }, pub, buf(unb64u(m[3])), buf(enc.encode(`${m[1]}.${m[2]}`)));
    expect(ok).toBe(true);
    expect(unb64u(m[3])).toHaveLength(64);  // JOSE's raw r || s, as push services require
  });

  it("takes the Edge Function secrets as `web-push generate-vapid-keys` prints them (public point, private d)", async () => {
    const v = await generateVapidKeys();
    const d = JSON.parse(v.privateJwk).d as string;
    const jwk = privateJwkFrom(v.publicKey, d);
    expect(JSON.parse(jwk)).toEqual(JSON.parse(v.privateJwk));
    expect(privateJwkFrom(v.publicKey, v.privateJwk)).toBe(jwk);  // a JWK works too
    const h = await vapidAuthorization("https://web.push.apple.com/abc", "https://x", v.publicKey, jwk, 1_765_000_000);
    const m = /^vapid t=([^.]+)\.([^.]+)\.([^,]+), k=(.+)$/.exec(h)!;
    const pub = await crypto.subtle.importKey("raw", buf(unb64u(v.publicKey)), { name: "ECDSA", namedCurve: "P-256" }, false, ["verify"]);
    expect(await crypto.subtle.verify({ name: "ECDSA", hash: "SHA-256" }, pub, buf(unb64u(m[3])), buf(enc.encode(`${m[1]}.${m[2]}`)))).toBe(true);
    const other = await generateVapidKeys();
    expect(() => privateJwkFrom(v.publicKey, other.privateJwk)).toThrow(/does not match/);
    expect(() => privateJwkFrom(v.publicKey, "short")).toThrow(/32 bytes/);
  });

  it("refuses a push endpoint that is not https", async () => {
    const v = await generateVapidKeys();
    await expect(pushRequest({ endpoint: "http://x.example/1", p256dh: "", auth: "" }, { title: "t", body: "b", url: "/" },
      { publicKey: v.publicKey, privateJwk: v.privateJwk, subject: "https://x" })).rejects.toThrow(/https/);
  });
});

describe("R6-APP-1: the plan's words, put right where they leave", () => {
  const d = (title: string, body: string) => ({ id: 1, title, body });
  it("a decision without names does not rule out orders: a week that adjusts the sizes sends some", () => {
    expect(planWords(d("No orders on Wed 30 Dec", "kaibo keeps all 5 stocks this time."))).toEqual(d("Nothing to sell or buy on Wed 30 Dec", "kaibo keeps all 5 stocks. It may still adjust their sizes at the close."));
    expect(planWords(d("No orders on Wed 30 Dec", "kaibo keeps all 1 stocks this time.")).body).toBe("kaibo keeps its 1 stock. It may still adjust its size at the close.");
    expect(planWords(d("No orders on Wed 30 Dec", "kaibo keeps all 0 stocks this time.")).body).toBe("kaibo holds no stocks and buys none this time.");
  });
  it("every other text goes out as it is", () => {
    const x = d("Plan for Wed 30 Dec, 21:50 (15:50 ET)", "Buy up to 1 (NEE)."); expect(planWords(x)).toBe(x);
  });
});
