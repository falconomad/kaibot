// Draws a screen the way the app does: theme, answers, and (with `ctx`) the run behind it. `kb` answers by function name.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react-native";
import type { ReactNode } from "react";
import { GestureHandlerRootView } from "react-native-gesture-handler";
import { shellFacts } from "@kaibot/shared/shellstate";
import { serverNow } from "@kaibot/shared/serverclock";
import { tradingState } from "@kaibot/shared/tradingstate";
import type { Overview, Run } from "@kaibot/shared/types";
import { type Frame, FrameCtx } from "../run";
import { ThemeProvider } from "../theme";
import { RUN, overview } from "./fixtures";

export const makeFrame = (o: Overview | undefined = overview(), run: Run = RUN, over: Partial<Frame> = {}): Frame => {
  const link = { offline: false, dbDown: false, since: null }, facts = shellFacts({ run, o, book: null, link, stored: false, failed: false });
  return { facts, ts: o ? tradingState(run, o, undefined, serverNow(), true, null) : null, readAt: null, dbDown: false, online: true, pending: !o,
    ctx: { run, runs: [run], overview: o, link, risk: facts.risk, red: facts.red, stops: facts.stops, pickRun: jest.fn(), meters: { dayPct: facts.dayPct, dd: facts.dd, replay: false, limits: facts.limits } }, ...over };
};
export async function draw(ui: ReactNode, { scheme = "dark", frame, seeds = [] }: { scheme?: "dark" | "light"; frame?: Frame | null; seeds?: { key: unknown[]; data: unknown }[] } = {}) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: Infinity, staleTime: Infinity }, mutations: { gcTime: Infinity } } }); // a finished one keeps no timer, which would keep the run open
  for (const s of seeds) qc.setQueryData(s.key, s.data);
  const wrap = (x: ReactNode) => <GestureHandlerRootView><ThemeProvider scheme={scheme}><QueryClientProvider client={qc}><FrameCtx.Provider value={frame ?? null}>{x}</FrameCtx.Provider></QueryClientProvider></ThemeProvider></GestureHandlerRootView>;
  const r = await render(wrap(ui));
  return { ...r, qc, again: (x: ReactNode) => r.rerender(wrap(x)) };
}
