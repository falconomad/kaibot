// The app's Supabase client: sign-in (auth-js) and the kb_* RPCs (postgrest-js), as the web's lib/supa.ts builds
// them, with three differences for a phone: the session lives in SecureStore (secureStorage.ts), no session is read
// from a URL (the app signs in with the emailed code, decision 29), and the token refresh runs only while the app is in
// the foreground (Supabase's advice for React Native). Same storage key name as the web, per device.
import { AuthClient } from "@supabase/auth-js";
import { PostgrestClient } from "@supabase/postgrest-js";
import { AppState } from "react-native";
import { makeKbApi } from "@kaibot/shared/kbapi";
import { SUPABASE_KEY, SUPABASE_URL } from "./env";
import { type KeyValue, secureStorage } from "./secureStorage";

export function createNativeClient(url: string, key: string, storage: KeyValue = secureStorage) {
  const base = new URL(url.endsWith("/") ? url : `${url}/`);
  const auth = new AuthClient({
    url: new URL("auth/v1", base).href,
    headers: { Authorization: `Bearer ${key}`, apikey: key },
    storageKey: `sb-${base.hostname.split(".")[0]}-auth-token`,
    storage, autoRefreshToken: true, persistSession: true, detectSessionInUrl: false, flowType: "pkce",
  });
  const authed: typeof fetch = async (input, init) => {
    const token = (await auth.getSession()).data.session?.access_token ?? null;
    const headers = new Headers(init?.headers);
    if (!headers.has("apikey")) headers.set("apikey", key);
    if (!headers.has("Authorization")) headers.set("Authorization", `Bearer ${token ?? key}`);
    return fetch(input, { ...init, headers });
  };
  const rest = new PostgrestClient(new URL("rest/v1", base).href, { schema: "public", fetch: authed });
  const rpc = (fn: string, args: Record<string, unknown> = {}) => rest.rpc(fn, args);
  return { auth, rpc, kb: makeKbApi(rpc) };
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
