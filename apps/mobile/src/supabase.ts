// The app's Supabase client: sign-in (auth-js) and the kb_* RPCs (postgrest-js), as the web's lib/supa.ts builds
// them, with three differences for a phone: the session lives in SecureStore (secureStorage.ts), no session is read
// from a URL by the library (src/signin/OpenLink.tsx hands it the link), and the token refresh runs only while the app is in
// the foreground (Supabase's advice for React Native). Same storage key name as the web, per device.
import { AuthClient, isAuthRetryableFetchError, type Session } from "@supabase/auth-js";
import { PostgrestClient } from "@supabase/postgrest-js";
import { RealtimeClient } from "@supabase/realtime-js";
import { AppState } from "react-native";
import { makeKbApi } from "@kaibot/shared/kbapi";
import { givenUp } from "@kaibot/shared/writes";
import { SUPABASE_KEY, SUPABASE_URL } from "./env";
import { patient, steady } from "./patient";
import { type KeyValue, secureStorage } from "./secureStorage";

export function createNativeClient(url: string, key: string, storage: KeyValue = secureStorage) {
  const base = new URL(url.endsWith("/") ? url : `${url}/`);
  const storageKey = `sb-${base.hostname.split(".")[0]}-auth-token`;
  const auth = new AuthClient({
    url: new URL("auth/v1", base).href,
    headers: { Authorization: `Bearer ${key}`, apikey: key },
    storageKey,
    storage, autoRefreshToken: true, persistSession: true, detectSessionInUrl: false, flowType: "pkce", fetch: patient(steady((i, o) => fetch(i, o))),
  });
  const authed = patient(async (input, init) => {
    const { data, error } = await auth.getSession(), token = data.session?.access_token ?? null;
    // the sign-in could not be renewed for want of a connection: asked without it, the database would say "not yours"
    if (!token && error && isAuthRetryableFetchError(error)) throw new Error("Network request failed: the sign-in could not be renewed");
    // given up while the sign-in was renewed (lib/writes.ts): nothing goes out afterwards
    if (givenUp(init?.signal)) throw Object.assign(new Error("given up while the sign-in was renewed"), { name: "AbortError" });
    const headers = new Headers(init?.headers);
    if (!headers.has("apikey")) headers.set("apikey", key);
    if (!headers.has("Authorization")) headers.set("Authorization", `Bearer ${token ?? key}`);
    return fetch(input, { ...init, headers });
  });
  const rest = new PostgrestClient(new URL("rest/v1", base).href, { schema: "public", fetch: authed });
  const rpc = (fn: string, args: Record<string, unknown> = {}) => rest.rpc(fn, args);
  /** The session as it lies on this phone, asked of nobody: at a start without a connection the library first tries to
   *  renew it (up to 30 s) and then answers "none", though the owner never signed out. */
  const stored = async (): Promise<Session | null> => {
    try {
      const s = JSON.parse((await storage.getItem(storageKey)) ?? "null") as Session | null;
      return s && typeof s.access_token === "string" && typeof s.refresh_token === "string" && typeof s.user?.id === "string" ? s : null;
    } catch { return null; }
  };
  // the price stream (realtime-js): made on the first ask, with the session's own token, as the web's lib/supa.ts does
  let live: RealtimeClient | null = null;
  const realtime = async () => live ??= new RealtimeClient(new URL("realtime/v1", base).href.replace(/^http/, "ws"), {
    headers: {}, params: { apikey: key }, fetch: authed, accessToken: async () => (await auth.getSession()).data.session?.access_token ?? key });
  auth.onAuthStateChange((_e, s) => { void live?.setAuth(s?.access_token); });
  return { auth, rpc, stored, realtime, kb: makeKbApi(rpc) };
}
export type NativeClient = ReturnType<typeof createNativeClient>;

let client: NativeClient | null = null;
/** The one client of the app; null until .env names a project (the sign-in screen says so). */
export function getClient(): NativeClient | null {
  if (client) return client;
  if (!/^https:\/\//.test(SUPABASE_URL) || !SUPABASE_KEY) return null;
  client = createNativeClient(SUPABASE_URL, SUPABASE_KEY);
  const c = client;
  AppState.addEventListener("change", (s) => { if (s === "active") void c.auth.startAutoRefresh(); else void c.auth.stopAutoRefresh(); });
  return client;
}
