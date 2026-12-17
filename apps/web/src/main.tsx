import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import type { Session } from "./lib/supa";
import { Suspense, lazy, useEffect, useState, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes, useLocation, useParams } from "react-router-dom";
import "./tokens.css";
import "./v4tokens.css";
import "./app.css";
import { api, stopRealtime, supa } from "./lib/api";
import { resetUserData, watchUser } from "./lib/session";
import { Shell } from "./components/Shell";
import { MfaCode, NotOwner, SignIn } from "./pages/SignIn";
import { aalOf, needsCode } from "./lib/mfa";
import { Live } from "./pages/Live";
import { Skeleton } from "./components/Skeleton";
import { ErrorBoundary, PageBoundary } from "./components/ErrorBoundary";
import { ROUTE_LOADERS as load } from "./routes";
import { STALE } from "./lib/poll";
import { primeGlowArrival, primeGlowFromUrl } from "./lib/glow";
import { startTheme } from "./lib/theme";
import { importWithRetry, prefetchSafetyWhenIdle } from "./lib/prefetch";
import { SafetyFallback } from "./components/SafetyFallback";
import { preloadPath, prefetchStart, rememberSeen } from "./lib/startup";
import { afterFirstData } from "./pwa/after";

// Lazy routes (see routes.ts). Sign-in, the shell and Home stay in the first load so the first screen is one round trip.
const Settings = lazy(() => load["/settings"]().then((m) => ({ default: m.Settings })));
// #1443: Safety holds Pause and Sell everything. Its chunk is warmed after the first screen (lib/prefetch.ts), its import
// tries twice, and if it still cannot load the route shows an inline "Pause buying" (components/SafetyFallback.tsx).
const Health = lazy(() => importWithRetry(() => load["/safety"]()).then((m) => ({ default: m.Health })));
const Tape = lazy(() => load["/activity"]().then((m) => ({ default: m.Tape })));
const Results = lazy(() => load["/results"]().then((m) => ({ default: m.Results })));
const Onboarding = lazy(() => load["/start"]().then((m) => ({ default: m.Onboarding })));
const TradeDetailPage = lazy(() => load["/positions/:id"]().then((m) => ({ default: m.TradeDetailPage })));
const Rule = lazy(() => load["/rule"]().then((m) => ({ default: m.Rule })));
// #1320: the retired day rules' pages, behind the Rule page's "Retired day-rule settings" row (not in the navigation)
const Strategy = lazy(() => load["/rule/retired"]().then((m) => ({ default: m.Strategy })));
const StrategyHome = lazy(() => load["/rule/retired"]().then((m) => ({ default: m.StrategyHome })));
const StockLists = lazy(() => load["/rule/lists"]().then((m) => ({ default: m.StockLists })));
const FineTune = lazy(() => load["/rule/retired/fine-tune"]().then((m) => ({ default: m.FineTune })));
// Decision 25 (#1341 #1342): the rule-card builder under /rule
const Rules = lazy(() => load["/rule/rules"]().then((m) => ({ default: m.Rules })));
const RuleScreen = lazy(() => load["/rule/rules/:id"]().then((m) => ({ default: m.RuleScreen })));
const RuleExperiment = lazy(() => load["/rule/rules/:id/later"]().then((m) => ({ default: m.RuleExperiment })));
const RuleConfirm = lazy(() => load["/rule/rules/:id/later"]().then((m) => ({ default: m.RuleConfirm })));
const More = lazy(() => load["/more"]().then((m) => ({ default: m.More })));
const Positions = lazy(() => load["/positions"]().then((m) => ({ default: m.Positions })));
const HowItDecides = lazy(() => load["/how"]().then((m) => ({ default: m.HowItDecides })));
// Invites (migration 0045): the registration page and an invited user's page, neither in the first load.
const Register = lazy(() => import("./pages/Register").then((m) => ({ default: m.Register })));
const Member = lazy(() => import("./pages/Member").then((m) => ({ default: m.Member })));

/** A lazy page inside the shell: while its chunk loads, the header and nav stay put and only the page area shows a skeleton.
 *  Each page has its own error boundary (#738): a page that throws (or whose chunk fails) shows a short message with
 *  Retry in the page area, and the header, the navigation and the halt bar keep working. */
const page = (name: string, el: ReactNode, variant: "list" | "detail" = "list", fallback?: (retry: () => void) => ReactNode) => (
  <PageBoundary key={name} name={name} fallback={fallback}><Suspense fallback={<Skeleton variant={variant} />}>{el}</Suspense></PageBoundary>
);

// Polls pause in hidden tabs; a refocus refetches only data older than 30 s (lib/poll.ts), so switching back to the tab
// doesn't fire every query at once.
const qc = new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: true, staleTime: STALE.default,
  refetchIntervalInBackground: false } } });

// The theme (#720): index.html's inline script set it before the first paint; from here it follows Settings, the device
// (System) and other tabs.
startTheme();

// Sign-out, or another account in this tab: drop every cached answer and the realtime channels (lib/session.ts). Wired
// before Gate subscribes, so the cache is empty before the next screen renders.
watchUser(supa.auth, () => resetUserData(qc, stopRealtime));

// P7-1 (#1632): with a stored session that needs no two-factor code, the shell's first questions (runs, and the overview,
// book, pot line and health of the run shown last) go out now, beside the ownership check, not one after another.
rememberSeen(qc);
void supa.auth.getSession().then(({ data }) => {
  if (data.session && !needsCode(aalOf(data.session))) {
    prefetchStart(qc);
    preloadPath(window.location.pathname); // P7-6 (#1637): a deep link's page code, beside the data
  }
}).catch(() => { /* the gate asks again and shows its own state */ });

/** An old address to a new one, keeping the query string (and a hash of its own, else the old one's). */
function Moved({ to }: { to: string }) {
  const { search, hash } = useLocation();
  const [path, own] = to.split("#");
  return <Navigate to={`${path}${search}${own ? `#${own}` : hash}`} replace />;
}

/** /trades/:id (before v4) -> /positions/:id, keeping the query (?tab=...). */
function OldTrade() {
  const { id } = useParams();
  const { search } = useLocation();
  return <Navigate to={`/positions/${id}${search}`} replace />;
}

function Gate() {
  const [session, setSession] = useState<Session | null | undefined>(undefined);
  useEffect(() => {
    supa.auth.getSession().then(({ data }) => setSession(data.session));
    const { data } = supa.auth.onAuthStateChange((_e, s) => setSession(s));
    return () => data.subscription.unsubscribe();
  }, []);
  // Two-factor sign-in (#892; lib/mfa.ts): an account with a verified authenticator app gives its code before anything
  // of the dashboard is fetched. Decided from the session in this render (no flash); an account without one is let
  // through as before, so turning MFA on can't lock the owner out.
  const code = !!session && needsCode(aalOf(session));
  // Server decides ownership: the first account to sign in claims the dashboard; everyone else is refused.
  const owner = useQuery({ queryKey: ["owner", session?.user.id], queryFn: api.claimOwner, enabled: !!session && !code, staleTime: Infinity });
  // Not the owner: an invited member (0045's kb_me) gets their own page; anyone else, or before 0045, "Not your dashboard".
  // A member whose profile was not made at confirmation gets it made here first (0046's kb_profile_repair, #635).
  const me = useQuery({ queryKey: ["me", session?.user.id], queryFn: api.meAtSignIn, enabled: !!session && owner.data === false,
    staleTime: Infinity, retry: 1 });
  const { pathname, search } = useLocation();
  // #1443: once the owner's dashboard is on the screen, warm the Safety page's chunk at the next idle moment
  const isOwner = !!session && !code && owner.data === true;
  useEffect(() => { if (isOwner) prefetchSafetyWhenIdle(); }, [isOwner]);
  // W6-23 (#1585): after the first screen, check that this device's notifications still reach it (lib/pushcheck, lazy)
  useEffect(() => {
    if (!isOwner) return;
    const t = window.setTimeout(() => { void import("./lib/pushcheck").then((m) => m.startPushCheck(), () => null); }, 4000);
    return () => window.clearTimeout(t);
  }, [isOwner]);

  if (session === undefined) return <Skeleton variant="center" />;
  if (!session) return pathname === "/register"
    ? <Suspense fallback={<Skeleton variant="center" />}><Register search={search} /></Suspense> : <SignIn />;
  if (code) return <MfaCode session={session} />;
  // M-4 (#1231): offline at a cold start the ownership check is paused (react-query waits for a connection), not
  // failed: say so instead of a skeleton that never ends; it runs by itself when the connection is back.
  if (owner.isPending && owner.fetchStatus === "paused") return <NotOwner failed paused retry={() => { void owner.refetch(); }} />;
  if (owner.isPending) return <Skeleton variant="center" />;
  if (owner.data === false && me.isPending) return <Skeleton variant="center" />;
  if (owner.data === false && me.data?.member) {
    return <Suspense fallback={<Skeleton variant="center" />}><Member name={me.data.name} canInvite={me.data.can_invite === true} /></Suspense>;
  }
  if (owner.isError || owner.data === false) return <NotOwner failed={owner.isError} error={owner.error} retry={() => { void owner.refetch(); }} />;
  return (
    <Suspense fallback={<Skeleton variant="center" />}>
    <Routes>
      <Route element={<Shell />}>
        <Route index element={<PageBoundary key="Home" name="Home"><Live /></PageBoundary>} />
        <Route path="positions" element={page("Positions", <Positions />)} />
        <Route path="positions/:id" element={page("Position detail", <TradeDetailPage />, "detail")} />
        <Route path="activity" element={page("Activity", <Tape />)} />
        <Route path="more" element={page("More", <More />)} />
        {/* v4: Trades is now Positions and Tape is Activity; old links keep working */}
        <Route path="trades" element={<Navigate to="/positions" replace />} />
        <Route path="trades/:id" element={<OldTrade />} />
        <Route path="tape" element={<Navigate to="/activity" replace />} />
        <Route path="holdings" element={<Navigate to="/positions" replace />} />
        {/* #1321: Results replaces Report; the old address opens it (page_map_v5 section 8) */}
        <Route path="results" element={page("Results", <Results />)} />
        <Route path="report" element={<Moved to="/results" />} />
        {/* page_map_v5.md section 8: Engine is now Safety (with the controls from Run & settings) */}
        <Route path="safety" element={page("Safety", <Health />, "list", (retry) => <SafetyFallback retry={retry} />)} />
        <Route path="health" element={<Moved to="/safety" />} />
        {/* #1339 (page_map_v5 section 8): Go / no-go and Strategy are the Rule page now; old links keep working */}
        <Route path="rule" element={page("Rule", <Rule />)} />
        <Route path="rule/retired" element={page("Strategy", <Strategy />)}>
          <Route index element={<StrategyHome />} />
          <Route path="fine-tune" element={<FineTune />} />
        </Route>
        <Route path="rule/lists" element={page("Stock lists", <StockLists />)} />
        <Route path="rule/rules" element={page("Rules", <Rules />)} />
        {/* one route for /new and /:id, so the builder stays mounted when its first save gives the draft its address */}
        <Route path="rule/rules/:id" element={page("Rule card", <RuleScreen />)} />
        {/* R7 and R8: not in any menu until the engine runner exists (after the 16 Dec release) */}
        <Route path="rule/rules/:id/experiment" element={page("Paper experiment", <RuleExperiment />)} />
        <Route path="rule/rules/:id/confirm" element={page("Confirm orders", <RuleConfirm />)} />
        <Route path="gate" element={<Moved to="/rule#evidence" />} />
        <Route path="strategy" element={<Moved to="/rule" />} />
        <Route path="strategy/fine-tune" element={<Moved to="/rule/retired/fine-tune" />} />
        <Route path="settings" element={page("Settings", <Settings />)} />
        <Route path="how" element={page("How it decides", <HowItDecides />)} />
      </Route>
      <Route path="start" element={<PageBoundary key="Start" name="Start"><Onboarding /></PageBoundary>} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
    </Suspense>
  );
}

// The installable web app (#481): the service worker and the install offer. P7-5 (#1636): fetched and registered only
// once the first screen has its data (or after 6 s), then when the browser is idle (pwa/install.ts).
if (import.meta.env.PROD) afterFirstData(qc, () => { void import("./pwa/start"); });

// Landing from the emailed sign-in link: the glow starts where sign-in had it (lib/glow.ts). Otherwise, a signed-out
// first load (sign-in or /register) plays sign-in's entrance, the mirror of the sign-out drift.
if (!primeGlowFromUrl()) primeGlowArrival();

createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={qc}>
    <BrowserRouter><ErrorBoundary name="App"><Gate /></ErrorBoundary></BrowserRouter>
  </QueryClientProvider>,
);
