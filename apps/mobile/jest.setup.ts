import "react-native-gesture-handler/jestSetup";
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

// Reanimated and Gesture Handler need the phone: animations are already at their end (src/testkit/reanimated.ts), gestures are
// plain views; the store the web's modules keep things in is a map.
jest.mock("react-native-worklets", () => jest.requireActual("react-native-worklets/src/mock"));
jest.mock("react-native-reanimated", () => ({ __esModule: true, ...jest.requireActual("./src/testkit/reanimated") }));
jest.mock("react-native-safe-area-context", () => { const m = jest.requireActual("react-native-safe-area-context/jest/mock"); return { __esModule: true, ...(m.default ?? m) }; });
jest.mock("expo-haptics", () => ({ selectionAsync: jest.fn(async () => {}), impactAsync: jest.fn(async () => {}), notificationAsync: jest.fn(async () => {}), ImpactFeedbackStyle: { Light: "light" }, NotificationFeedbackType: { Success: "success", Warning: "warning" } }));
const kept = new Map<string, string>();
Object.defineProperty(globalThis, "localStorage", { configurable: true, value: { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => { kept.set(k, String(v)); },
  removeItem: (k: string) => { kept.delete(k); }, clear: () => kept.clear(), key: (i: number) => [...kept.keys()][i] ?? null, get length() { return kept.size; } } });
// Screens are tested on their own: the router is a stand-in that remembers where it was sent (`router.navigate`), and the
// address is what the test puts in `__route`.
jest.mock("expo-router", () => {
  const { createElement, useEffect } = jest.requireActual("react");
  const shown = new Set<() => void>(), hidden = new Set<() => void>(), route = { path: "/", params: {} as Record<string, string>, focused: true, /** back on the page */ focus: () => { route.focused = true; shown.forEach((f) => f()); }, /** another page covers it */ blur: () => { route.focused = false; hidden.forEach((f) => f()); } }, page = { isFocused: () => route.focused };
  const router = { navigate: jest.fn(), push: jest.fn(), replace: jest.fn(), dismissTo: jest.fn(), back: jest.fn(), canGoBack: jest.fn(() => true), setParams: jest.fn(), prefetch: jest.fn() };
  return { router, Stack: Object.assign(() => null, { Screen: () => null }), useRouter: () => router, useNavigation: () => page, usePathname: () => route.path, useLocalSearchParams: () => route.params, useGlobalSearchParams: () => route.params, useFocusEffect: (f: () => void) => useEffect(() => { const left = f() as unknown as (() => void) | undefined; shown.add(f); if (left) hidden.add(left); return () => { shown.delete(f); if (left) hidden.delete(left); left?.(); }; }, [f]),
    Redirect: ({ href }: { href: string }) => { router.replace(href); return null; }, Link: ({ children }: { children?: unknown }) => createElement("Link", null, children), __route: route };
});
