// The session's storage: the device's keychain (iOS) or keystore-backed storage (Android) through expo-secure-store.
// A Supabase session is a few kB and SecureStore warns above 2048 bytes a value, so each value is kept in chunks:
// `<key>.n` holds the count, `<key>.0` ... the parts. Never AsyncStorage: the refresh token is a credential.
import * as SecureStore from "expo-secure-store";

export const CHUNK = 1800;
/** SecureStore keys may hold letters, digits, ".", "-" and "_" only. */
const safe = (k: string) => k.replace(/[^A-Za-z0-9._-]/g, "_");

export interface KeyValue {
  getItem(key: string): Promise<string | null>; setItem(key: string, value: string): Promise<void>; removeItem(key: string): Promise<void>;
}
const opts: SecureStore.SecureStoreOptions = { keychainAccessible: SecureStore.AFTER_FIRST_UNLOCK_THIS_DEVICE_ONLY };

export const secureStorage: KeyValue = {
  async getItem(key) {
    const k = safe(key);
    const n = Number(await SecureStore.getItemAsync(`${k}.n`, opts));
    if (!Number.isInteger(n) || n <= 0) return null;
    const parts: string[] = [];
    for (let i = 0; i < n; i++) {
      const p = await SecureStore.getItemAsync(`${k}.${i}`, opts);
      if (p === null) return null; // a torn write: no session rather than a broken one
      parts.push(p);
    }
    return parts.join("");
  },
  async setItem(key, value) {
    const k = safe(key);
    const old = Number(await SecureStore.getItemAsync(`${k}.n`, opts)) || 0;
    const n = Math.max(1, Math.ceil(value.length / CHUNK));
    for (let i = 0; i < n; i++) await SecureStore.setItemAsync(`${k}.${i}`, value.slice(i * CHUNK, (i + 1) * CHUNK), opts);
    await SecureStore.setItemAsync(`${k}.n`, String(n), opts);
    for (let i = n; i < old; i++) await SecureStore.deleteItemAsync(`${k}.${i}`, opts);
  },
  async removeItem(key) {
    const k = safe(key);
    const n = Number(await SecureStore.getItemAsync(`${k}.n`, opts)) || 0;
    await SecureStore.deleteItemAsync(`${k}.n`, opts);
    for (let i = 0; i < n; i++) await SecureStore.deleteItemAsync(`${k}.${i}`, opts);
  },
};
