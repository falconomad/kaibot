// The session's storage: the device's keychain (iOS) or keystore-backed storage (Android) through expo-secure-store.
// A Supabase session is a few kB and SecureStore warns above 2048 bytes a value, so each value is kept in chunks.
// Never AsyncStorage: the refresh token is a credential.
//
// T6-14 (#1688): a write that dies half-way must leave the old value or nothing, never new chunk 0 joined with old
// chunk 1. So chunks live in one of two generations, `<key>.a.0 ...` and `<key>.b.0 ...`, and the head `<key>.n`
// ("<gen>:<count>:<length>") names the one that is whole. A write fills the generation the head does not name, then
// writes the head (one SecureStore value: it is replaced whole or not at all), then deletes the old generation's
// chunks. Dying before the head: the old value is read. After it: the new one. A read checks the joined length too,
// and any missing or short part reads as no session. A head from before T6-14 (a bare count, chunks `<key>.0 ...`) is
// still read, and the next write moves the value to a generation and deletes the old chunks.
import * as SecureStore from "expo-secure-store";

export const CHUNK = 1800;
/** SecureStore keys may hold letters, digits, ".", "-" and "_" only. */
const safe = (k: string) => k.replace(/[^A-Za-z0-9._-]/g, "_");

export interface KeyValue {
  getItem(key: string): Promise<string | null>; setItem(key: string, value: string): Promise<void>; removeItem(key: string): Promise<void>;
}
const opts: SecureStore.SecureStoreOptions = { keychainAccessible: SecureStore.AFTER_FIRST_UNLOCK_THIS_DEVICE_ONLY };

type Gen = "a" | "b";
/** Where a value's chunks are: `prefix` + i for i < count; `length` is null for a head from before T6-14. */
interface Head { gen: Gen | null; count: number; length: number | null }

/** The head `<key>.n`: "<gen>:<count>:<length>", or a bare count (before T6-14); null when absent or unreadable. */
export function parseHead(raw: string | null): Head | null {
  if (raw === null) return null;
  const m = /^([ab]):(\d+):(\d+)$/.exec(raw);
  if (m) {
    const count = Number(m[2]), length = Number(m[3]);
    return count > 0 ? { gen: m[1] as Gen, count, length } : null;
  }
  const n = Number(raw);
  return /^\d+$/.test(raw) && Number.isInteger(n) && n > 0 ? { gen: null, count: n, length: null } : null;
}
const prefix = (k: string, gen: Gen | null) => (gen ? `${k}.${gen}.` : `${k}.`);

async function dropChunks(k: string, h: Head | null) {
  if (!h) return;
  for (let i = 0; i < h.count; i++) await SecureStore.deleteItemAsync(`${prefix(k, h.gen)}${i}`, opts);
}

export const secureStorage: KeyValue = {
  async getItem(key) {
    const k = safe(key);
    const h = parseHead(await SecureStore.getItemAsync(`${k}.n`, opts));
    if (!h) return null;
    const parts: string[] = [];
    for (let i = 0; i < h.count; i++) {
      const p = await SecureStore.getItemAsync(`${prefix(k, h.gen)}${i}`, opts);
      if (p === null) return null; // a part is missing: no session rather than a broken one
      parts.push(p);
    }
    const v = parts.join("");
    return h.length === null || v.length === h.length ? v : null;
  },
  async setItem(key, value) {
    const k = safe(key);
    const old = parseHead(await SecureStore.getItemAsync(`${k}.n`, opts));
    const gen: Gen = old?.gen === "a" ? "b" : "a"; // never the generation the head names
    const n = Math.max(1, Math.ceil(value.length / CHUNK));
    for (let i = 0; i < n; i++) await SecureStore.setItemAsync(`${k}.${gen}.${i}`, value.slice(i * CHUNK, (i + 1) * CHUNK), opts);
    await SecureStore.setItemAsync(`${k}.n`, `${gen}:${n}:${value.length}`, opts); // the switch: last, one value
    await dropChunks(k, old);
  },
  async removeItem(key) {
    const k = safe(key);
    const old = parseHead(await SecureStore.getItemAsync(`${k}.n`, opts));
    await SecureStore.deleteItemAsync(`${k}.n`, opts); // first: from here on it reads as no session
    await dropChunks(k, old);
  },
};
