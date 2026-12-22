// Native modules that Jest cannot run: SecureStore and NetInfo get in-memory stand-ins.
jest.mock("expo-secure-store", () => {
  const m = new Map<string, string>();
  return {
    AFTER_FIRST_UNLOCK_THIS_DEVICE_ONLY: 0,
    getItemAsync: jest.fn(async (k: string) => m.get(k) ?? null),
    setItemAsync: jest.fn(async (k: string, v: string) => { m.set(k, v); }),
    deleteItemAsync: jest.fn(async (k: string) => { m.delete(k); }),
    __store: m,
  };
});
jest.mock("@react-native-community/netinfo", () => ({ addEventListener: jest.fn(() => () => {}), fetch: jest.fn(async () => ({ isConnected: true })) }));

// A shared CI runner can be slow: the find* queries wait up to 5 s, not 1, and a file's first test (it compiles the
// screen) gets longer than the wait inside it.
jest.setTimeout(30_000);
// eslint-disable-next-line @typescript-eslint/no-require-imports
require("@testing-library/react-native").configure({ asyncUtilTimeout: 5000 });
