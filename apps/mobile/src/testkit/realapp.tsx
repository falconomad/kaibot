/* eslint-disable import/first, @typescript-eslint/no-require-imports -- the mocks stand before what they replace; the app folder is read as it is */
// The real app/ folder with its layouts and the real expo-router (jest.setup.ts has a stand-in with no navigator). Import it first, and one
// test in a file: a second render of the real router in the same file finds no tabs.
jest.mock("expo-router", () => jest.requireActual("expo-router"));
jest.mock("expo-sqlite/localStorage/install", () => ({}));
jest.mock("expo-linking", () => ({ ...jest.requireActual("expo-linking"), createURL: (p: string) => `kaibo://${p}`, resolveScheme: () => "kaibo", addEventListener: () => ({ remove() {} }) }));
jest.mock("react-native-safe-area-context", () => {
  const m = jest.requireActual("react-native-safe-area-context/jest/mock"), x = m.default ?? m;
  return { __esModule: true, ...x, SafeAreaListener: ({ children }: { children?: unknown }) => children ?? null };
});
import { act, fireEvent, render, screen } from "@testing-library/react-native";
import { fakeClient, sessionOf } from "../testkit/client";
import { RUN, overview } from "../testkit/fixtures";

const mockRpc = { kb_claim_owner: true, kb_runs: [RUN], kb_overview: overview(), kb_book: null, kb_health: {}, kb_equity_series: [] } as Record<string, unknown>;
export const mockMade = fakeClient({ session: null, rpc: mockRpc });
Object.assign(mockMade.client, { realtime: async () => { throw new Error("none"); } });
jest.mock("../supabase", () => ({ getClient: () => mockMade.client }));

const { readdirSync } = jest.requireActual("fs") as typeof import("fs"), { join } = jest.requireActual("path") as typeof import("path");
const pages: Record<string, never> = {};
const walk = (d: string, k: string) => { for (const f of readdirSync(d, { withFileTypes: true })) { const p = join(d, f.name), n = k + f.name.replace(/\.tsx$/, ""); if (f.isDirectory()) walk(p, `${n}/`); else pages[n] = require(p) as never; } };
walk(join(__dirname, "../../app"), "");

// not the library's renderRouter: it stops the clock, and the next test files of this worker then wait for ever
const { ExpoRoot } = require("expo-router/build/ExpoRoot"), { inMemoryContext } = require("expo-router/build/testing-library/context-stubs");
const { navigationRef } = require("expo-router/build/global-state/navigationRef"), { getRouteInfoFromState } = require("expo-router/build/global-state/getRouteInfoFromState");
const wait = (ms: number) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
export const go = async (f: () => void) => { await act(async () => { f(); }); await wait(700); };
export const signIn = () => mockMade.emit("SIGNED_IN", sessionOf());
/** Opens the app: signed in, or on the sign-in page. */
export const open = async (inside = true) => {
  process.env.EXPO_ROUTER_IMPORT_MODE = "sync";
  if (inside) signIn();
  await render(<ExpoRoot context={inMemoryContext(pages)} location="/" />);
  await wait(700);
};
/** The whole address on the screen, with its query. */
export const at = () => { const r = getRouteInfoFromState(navigationRef.getRootState()); return (r.unstable_globalHref ?? r.pathname) as string; };
/** Presses a tab and says where that leads. */
export const tab = async (name: RegExp) => { await fireEvent.press(screen.getAllByRole("tab", { name }).at(-1)!); await wait(1_500); return at(); };
type State = { index?: number; routes: { name: string; state?: State }[] };
const count = (s: State): number => s.routes.slice(0, (s.index ?? s.routes.length - 1) + 1).reduce((n, r) => n + (r.name === "(tabs)" ? 1 : r.name === "__root" && r.state ? count(r.state) : 0), 0);
/** How many tab groups lie on top of each other (one that src/warm.ts builds ahead comes after the page that is open). */
export const groups = () => count(navigationRef.getRootState());
