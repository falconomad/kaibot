// T6-14 (#1688): a write to SecureStore that dies half-way leaves the old value or no session, never a mix of the
// new value's first chunk and the old value's second.
import * as SecureStore from "expo-secure-store";
import { CHUNK, parseHead, secureStorage } from "../secureStorage";

const store = (jest.requireMock("expo-secure-store") as { __store: Map<string, string> }).__store;
const set = SecureStore.setItemAsync as jest.Mock;
const del = SecureStore.deleteItemAsync as jest.Mock;
const KEY = "sb-abc-auth-token";
const OLD = "o".repeat(CHUNK * 2 + 10); // three chunks
const NEW = "n".repeat(CHUNK * 3 + 5); // four chunks

beforeEach(() => { store.clear(); set.mockClear(); del.mockClear(); });

/** The app dies after `writes` successful SecureStore writes (or deletes) of the next setItem. */
async function dieAfter(writes: number, value: string) {
  const realSet = set.getMockImplementation()!, realDel = del.getMockImplementation()!;
  let left = writes;
  const once = (real: (...a: string[]) => Promise<void>) => async (...a: string[]) => {
    if (left-- <= 0) throw new Error("the app died");
    return real(...a);
  };
  set.mockImplementation(once(realSet));
  del.mockImplementation(once(realDel));
  try {
    await expect(secureStorage.setItem(KEY, value)).rejects.toThrow("the app died");
  } finally {
    set.mockImplementation(realSet);
    del.mockImplementation(realDel);
  }
}

test("the head is written after every chunk, as one value naming a generation, count and length", async () => {
  await secureStorage.setItem(KEY, OLD);
  const keys = set.mock.calls.map((c) => c[0] as string);
  expect(keys).toEqual([`${KEY}.a.0`, `${KEY}.a.1`, `${KEY}.a.2`, `${KEY}.n`]);
  expect(store.get(`${KEY}.n`)).toBe(`a:3:${OLD.length}`);
  expect(await secureStorage.getItem(KEY)).toBe(OLD);
});

test("a write that dies at any step reads as the old value or the new one, never a mix", async () => {
  // four new chunks + the head + three deletes of the old generation = 8 steps
  for (let k = 0; k <= 8; k++) {
    store.clear();
    await secureStorage.setItem(KEY, OLD);
    if (k < 8) await dieAfter(k, NEW);
    else await secureStorage.setItem(KEY, NEW);
    const got = await secureStorage.getItem(KEY);
    expect([k, got]).toEqual([k, k <= 4 ? OLD : NEW]);
  }
});

test("after a torn write the next write and read work, and the old generation's chunks go", async () => {
  await secureStorage.setItem(KEY, OLD);
  await dieAfter(2, NEW);
  await secureStorage.setItem(KEY, "short");
  expect(await secureStorage.getItem(KEY)).toBe("short");
  expect(store.get(`${KEY}.n`)).toBe("b:1:5");
  expect([...store.keys()].filter((k) => k.startsWith(`${KEY}.a.`))).toEqual([]);
  await secureStorage.setItem(KEY, NEW); // back to generation a
  expect(store.get(`${KEY}.n`)).toBe(`a:4:${NEW.length}`);
  expect(await secureStorage.getItem(KEY)).toBe(NEW);
});

test("a missing or short part reads as no session", async () => {
  await secureStorage.setItem(KEY, OLD);
  store.delete(`${KEY}.a.1`);
  expect(await secureStorage.getItem(KEY)).toBeNull();
  await secureStorage.setItem(KEY, OLD);
  store.set(`${KEY}.b.2`, "x"); // the head says the value is longer than the parts
  expect(await secureStorage.getItem(KEY)).toBeNull();
});

test("a session stored before T6-14 (bare count, chunks without a generation) is read and moved on the next write", async () => {
  store.set(`${KEY}.n`, "2");
  store.set(`${KEY}.0`, "ab");
  store.set(`${KEY}.1`, "cd");
  expect(await secureStorage.getItem(KEY)).toBe("abcd");
  await secureStorage.setItem(KEY, "efgh");
  expect(await secureStorage.getItem(KEY)).toBe("efgh");
  expect(store.has(`${KEY}.0`) || store.has(`${KEY}.1`)).toBe(false);
});

test("remove drops the head first, then every chunk", async () => {
  await secureStorage.setItem(KEY, OLD);
  await secureStorage.removeItem(KEY);
  expect(del.mock.calls[0][0]).toBe(`${KEY}.n`);
  expect(store.size).toBe(0);
  expect(await secureStorage.getItem(KEY)).toBeNull();
});

test("an unreadable head is no session", () => {
  for (const raw of [null, "", "0", "-1", "1.5", "c:1:1", "a:0:0", "a:x:1", "abc"]) expect(parseHead(raw)).toBeNull();
  expect(parseHead("3")).toEqual({ gen: null, count: 3, length: null });
  expect(parseHead("b:2:3601")).toEqual({ gen: "b", count: 2, length: 3601 });
});
