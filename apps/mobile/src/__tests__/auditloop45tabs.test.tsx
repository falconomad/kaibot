/* eslint-disable import/first, @typescript-eslint/no-require-imports -- the mocks stand before what they replace; the app folder is read as it is */
// R45-PHONE-1: opened on the last visit's figures, a tab opens its page. With the real app/ folder, its layouts and the real
// expo-router: the stand-in of jest.setup.ts has no navigator that could forget the page that was asked for.
jest.mock("expo-router", () => jest.requireActual("expo-router"));
jest.mock("expo-sqlite/localStorage/install", () => ({}));
jest.mock("expo-linking", () => ({ ...jest.requireActual("expo-linking"), createURL: (p: string) => `kaibo://${p}`, resolveScheme: () => "kaibo", addEventListener: () => ({ remove() {} }) }));
jest.mock("react-native-safe-area-context", () => {
  const m = jest.requireActual("react-native-safe-area-context/jest/mock"), x = m.default ?? m;
  return { __esModule: true, ...x, SafeAreaListener: ({ children }: { children?: unknown }) => children ?? null };
});
import { onlineManager } from "@tanstack/react-query";
import { act, fireEvent, render, screen } from "@testing-library/react-native";
import { fakeClient, sessionOf } from "../testkit/client";
import { RUN, overview } from "../testkit/fixtures";

const mockRpc = { kb_claim_owner: true, kb_runs: [RUN], kb_overview: overview(), kb_book: null, kb_health: {}, kb_equity_series: [] } as Record<string, unknown>;
const mockMade = fakeClient({ session: sessionOf(), rpc: mockRpc });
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
const open = async () => {
  localStorage.setItem("kb.snap.v1", JSON.stringify({ v: 1, uid: "u1", at: Date.now() - 3_600_000, runs: [RUN], runId: RUN.id, overview: overview(), book: null, series: null }));
  process.env.EXPO_ROUTER_IMPORT_MODE = "sync";
  await render(<ExpoRoot context={inMemoryContext(pages)} location="/" />);
  await wait(500);
};
const tab = async (name: RegExp) => { fireEvent.press(screen.getAllByRole("tab", { name }).at(-1)!); await wait(2_000); return getRouteInfoFromState(navigationRef.getRootState()).pathname as string; };
afterEach(() => { onlineManager.setOnline(true); localStorage.clear(); });

// one test, one tap: a second render of the real router in the same file finds no tabs (also with live answers)
test("without a connection Safety opens, with its two controls", async () => {
  onlineManager.setOnline(false);
  await open();
  expect(await tab(/^Safety/)).toBe("/safety");
  expect(screen.getAllByText(/Pause buying/).length).toBeGreaterThan(0);
});
