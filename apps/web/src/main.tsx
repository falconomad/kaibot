import { QueryClientProvider, useQuery } from "@tanstack/react-query";
import type { Session } from "./lib/supa";
import type { Ended } from "./lib/signinwords";
import { Suspense, lazy, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { lazyPage } from "./components/lazyPage";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes, useLocation, useNavigate, useParams } from "react-router-dom";
import "./tokens.css";
import "./v4tokens.css";
import "./app.css";
import { api, stopRealtime, supa } from "./lib/api";
import { resetUserData, watchUser } from "./lib/session";
import { Shell } from "./components/Shell";
import { aalOf, needsCode } from "./lib/mfa";
import { keptSession, offlineNow } from "./lib/keptsession";
import { Live, loadLow } from "./pages/Home";
import { loadSheet } from "./components/SheetLater";
import { Skeleton } from "./components/Skeleton";
import { BootFrame } from "./components/BootFrame";
import { ErrorBoundary, PageBoundary } from "./components/ErrorBoundary";
import { ROUTE_LOADERS as load } from "./routes";
import { makeQueryClient } from "./lib/queryclient";
import { hasStoredSession, primeGlowArrival, primeGlowFromUrl } from "./lib/glow";
import { startTheme } from "./lib/theme";
import { watchArrivals } from "./lib/arrive";
import { watchStill } from "./lib/motion";
import { calm, importWithRetry, prefetchSafetyWhenIdle } from "./lib/prefetch";
import { SafetyFallback } from "./components/SafetyFallback";
import { preloadPath, prefetchStart, rememberSeen } from "./lib/startup";
import { afterFirstData } from "./pwa/after";
import { keepSnapshot, readSnapshot } from "./lib/snapshot";
import { watchNavDirection } from "./lib/navDirection";
import { deferPopstate } from "./lib/popTransition";
import { holding } from "./lib/writes";
import { KEPT } from "./components/KeptPages";

// Lazy routes (see routes.ts). Sign-in, the shell and Home stay in the first load so the first screen is one round trip.
// P7-3 (#1634): each page is a lazyPage (components/lazyPage.ts): it renders at once when its chunk is loaded, and the
// tab pages' chunks are loaded at the first idle moment after the first screen (TAB_PAGES below).
const Settings = lazyPage(() => load["/settings"](), (m) => m.Settings);
// #1443: Safety holds Pause and Sell everything. Its chunk is warmed after the first screen (lib/prefetch.ts), its import
// tries twice, and if it still cannot load the route shows an inline "Pause buying" (components/SafetyFallback.tsx).
const Health = lazyPage(() => importWithRetry(() => load["/safety"]()), (m) => m.Health);
const Tape = lazyPage(() => load["/activity"](), (m) => m.Tape);
const Results = lazyPage(() => load["/results"](), (m) => m.Results);
const Onboarding = lazyPage(() => load["/start"](), (m) => m.Onboarding);
const TradeDetailPage = lazyPage(() => load["/positions/:id"](), (m) => m.TradeDetailPage);
const Rule = lazyPage(() => load["/rule"](), (m) => m.Rule);
const StockLists = lazyPage(() => load["/rule/lists"](), (m) => m.StockLists);
// Decision 25 (#1341 #1342): the rule-card builder under /rule
const Rules = lazyPage(() => load["/rule/rules"](), (m) => m.Rules);
const RuleScreen = lazyPage(() => load["/rule/rules/:id"](), (m) => m.RuleScreen);
const RuleExperiment = lazyPage(() => load["/rule/rules/:id/later"](), (m) => m.RuleExperiment);
const More = lazyPage(() => load["/more"](), (m) => m.More);
const Positions = lazyPage(() => load["/positions"](), (m) => m.Positions);
const HowItDecides = lazyPage(() => load["/how"](), (m) => m.HowItDecides);
// The single rule builder (owner, 23 Dec 2026): New rule, the twelve steps and a saved rule in one chunk
const NewRule = lazyPage(() => load["/profiles/custom"](), (m) => m.NewRule);
const NewBuilder = lazyPage(() => load["/profiles/custom"](), (m) => m.NewBuilder);
const EditBuilder = lazyPage(() => load["/profiles/custom"](), (m) => m.EditBuilder);
const SavedRule = lazyPage(() => load["/profiles/custom"](), (m) => m.SavedRule);
const SideRunPage = lazyPage(() => load["/side/:id"](), (m) => m.SideRunPage);
// Invites (migration 0045): the registration page and an invited user's page, neither in the first load.
// P7-13 (#1678): the sign-in screens are their own chunk, not in the first load of an owner who is signed in already.
// With no session kept on this device the chunk is asked for at once, beside the first load.
// lazyPages, so a sign-out draws the form at once (preloadDoor: also at an idle moment while signed in).
const signInChunk = () => import("./pages/SignIn");
const SignIn = lazyPage(signInChunk, (m) => m.SignIn);
const MfaCode = lazyPage(signInChunk, (m) => m.MfaCode);
const NotOwner = lazyPage(signInChunk, (m) => m.NotOwner);
// signing in and out as one movement: with that chunk, not in the first load. Until it is here the pages change at once.
let through: typeof import("./lib/door").through = (_way, change) => change();
const preloadDoor = async () => { void import("./lib/door").then((m) => { through = m.through; }, () => null); await Promise.all([SignIn, MfaCode, NotOwner].map((p) => p.preload())); };
const kept = (() => { try { return window.localStorage; } catch { return undefined; } })(); // blocked storage: undefined
if (!hasStoredSession(kept)) void preloadDoor();
/** The sign-in screens behind the first-load skeleton while their chunk arrives. */
const signing = (el: ReactNode) => <Suspense fallback={<Skeleton variant="center" />}>{el}</Suspense>;
const Register = lazy(() => import("./pages/Register").then((m) => ({ default: m.Register })));
const OpenLink = lazy(() => import("./pages/OpenLink").then((m) => ({ default: m.OpenLink })));
const Member = lazy(() => import("./pages/Member").then((m) => ({ default: m.Member })));

/** A lazy page inside the shell. Each page has its own error boundary (#738): a page that throws (or whose chunk fails)
 *  shows a short message with Retry in the page area, and the header, the navigation and the halt bar keep working.
 *  P7-3 (#1634): no Suspense of its own. The shell has one above the page area, and a navigation is a transition, so
 *  while a chunk loads the page on screen stays (a skeleton shows only when nothing is on screen yet: a cold start on
 *  that address). */
const page = (name: string, el: ReactNode, _variant: "list" | "detail" = "list", fallback?: (retry: () => void) => ReactNode) => (
  <PageBoundary key={name} name={name} fallback={fallback}>{el}</PageBoundary>
);

/** The tab pages' elements: the routes below and the shell, which builds them ahead of their first visit, use the same ones. */
const TABS = {
  "/": <PageBoundary key="Home" name="Home"><Live /></PageBoundary>,
  "/positions": page("Positions", <Positions />),
  "/rule/rules": page("Rules", <Rules />),
  "/safety": page("Safety", <Health />, "list", (retry) => <SafetyFallback retry={retry} />),
  "/more": page("More", <More />),
};

/** P7-3 (#1634): the pages a tab or a segment opens, loaded at the first idle moment after the owner's first screen
 *  (Safety's chunk is warmed first, lib/prefetch.ts), one after another. The service worker stores them anyway. */
const TAB_PAGES = [Health, Positions, Rules, More, Tape, StockLists, Rule, Results, Settings, TradeDetailPage, RuleScreen, HowItDecides];
/** The four tabs first, then their first answers (lib/warm), then `ready`: the shell may build the tab pages ahead (when the
 *  answers are in, or after 3 s without them); then the pages below the tabs. Every step waits for a calm moment. */
function preloadTabsWhenIdle(ready: () => void) {
  const load = async (pages: { preload: () => Promise<void> }[]) => { for (const p of pages) { await calm(); await p.preload(); } };
  const go = async () => {
    await calm();
    await loadSheet().catch(() => undefined); // the red bar's and the PAPER pill's sheet (a tap before this asks for it itself)
    await load(TAB_PAGES.slice(0, 4));
    await calm();
    await import("./lib/warm").then((m) => Promise.race([m.warmTabs(qc), new Promise((r) => setTimeout(r, 3_000))])).catch(() => undefined);
    await calm();
    ready();
    await load(TAB_PAGES.slice(4));
    await calm();
    await preloadDoor();
  };
  setTimeout(() => { void go(); }, 300);
}

// Polls pause in hidden tabs; a refocus refetches only data older than 30 s (lib/poll.ts), so switching back to the tab
// doesn't fire every query at once.
const qc = makeQueryClient();

// The theme (#720): index.html's inline script set it before the first paint; from here it follows Settings, the device
// (System) and other tabs.
startTheme(); watchStill(); watchArrivals();

// Sign-out, or another account in this tab: drop every cached answer and the realtime channels (lib/session.ts). Wired
// before Gate subscribes, so the cache is empty before the next screen renders.
watchUser(supa.auth, () => resetUserData(qc, stopRealtime));

// P7-1 (#1632): with a stored session that needs no two-factor code, the shell's first questions (runs, and the overview,
// book, pot line and health of the run shown last) go out now, beside the ownership check, not one after another.
rememberSeen(qc);
// P7-2 (#1633): the owner's last figures are kept, dated, for the next start (lib/snapshot.ts)
keepSnapshot(qc);
const askFirst = () => {
  prefetchStart(qc);
  if (window.location.pathname === "/") void loadLow(); // Home's second file: what stands under its chart
};
void supa.auth.getSession().then(({ data }) => {
  if (data.session && !needsCode(aalOf(data.session))) {
    askFirst();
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

const asksCode = (s: Session | null | undefined) => !!s && needsCode(aalOf(s));
/** Who is here, and `entering`: the card that let them in stays (its button says "Checking…") until the server has answered
 *  whose dashboard this is, so the way in is one movement and not three screens (lib/door.ts). */
type Here = { session: Session | null | undefined; entering: false | "form" | "code" };

function Gate() {
  const [{ session, entering }, setHere] = useState<Here>(() => ({ session: (offlineNow() && keptSession()) || undefined, entering: false }));
  const latest = useRef(session), navigate = useRef(useNavigate());
  useEffect(() => {
    const go = (s: Session | null) => {
      const was = latest.current;
      latest.current = s;
      // a start, or the same person with a fresh token: nothing moves
      if (was === undefined || (!!was === !!s && asksCode(was) === asksCode(s))) { setHere((h) => ({ ...h, session: s })); return; }
      if (s && !asksCode(s)) {
        askFirst(); // beside the ownership check, as at a start with a kept session
        setHere({ session: s, entering: was ? "code" : "form" });
        return;
      }
      // `latest`: whatever became true in the frame between
      through(s || asksCode(was) ? "step" : "out", () => {
        const root = document.documentElement.dataset;
        if (root.leaving) navigate.current("/", { replace: true }); // Sign out was tapped: the next sign-in opens Home, as the e-mail's link does
        delete root.leaving;
        setHere({ session: latest.current, entering: false });
      });
    };
    // no connection: the library answers "none" for a session it could not renew; the one kept here still stands
    supa.auth.getSession().then(({ data, error }) => go(data.session ?? (error?.name === "AuthRetryableFetchError" ? keptSession() : null)));
    const { data } = supa.auth.onAuthStateChange((e, s) => { if (s || e !== "INITIAL_SESSION") go(s); });
    return () => data.subscription.unsubscribe();
  }, []);
  // Two-factor sign-in (#892; lib/mfa.ts): an account with a verified authenticator app gives its code before anything
  // of the dashboard is fetched. Decided from the session in this render (no flash); an account without one is let
  // through as before, so turning MFA on can't lock the owner out.
  const code = asksCode(session);
  // Server decides ownership: the first account to sign in claims the dashboard; everyone else is refused.
  // P7-2 (#1633): this account's last figures, at most 24 h old (lib/snapshot.ts). Written only for the owner, so while the
  // check is on its way it lets the shell open on them, labelled with their time; the server's answer still decides.
  const uid = session && !code ? session.user.id : null;
  const snap = useMemo(() => readSnapshot(uid), [uid]);
  // an answer from before the code is not the answer after it (lib/meorcode.ts)
  const asked = useRef(code);
  asked.current ||= code;
  // why the sign-in form is here, when the server ended this session (lib/meorcode.ts); a session in its place ends that
  const ended = useRef<Ended | null>(null);
  if (code || entering) ended.current = null;
  const owner = useQuery({ queryKey: ["owner", session?.user.id, asked.current], queryFn: api.claimOwner, enabled: !!session && !code, staleTime: Infinity,
    ...(snap && { placeholderData: true, ...holding }) });
  // Not the owner: an invited member (0045's kb_me) gets their own page; anyone else, or before 0045, "Not your dashboard".
  // A member whose profile was not made at confirmation gets it made here first (0046's kb_profile_repair, #635).
  const me = useQuery({ queryKey: ["me", session?.user.id, asked.current], queryFn: async () => (await import("./lib/meorcode")).meOrCode(api.meAtSignIn, () => supa.auth.refreshSession(),
    () => { ended.current = snap ? "two-factor" : "over"; return supa.auth.signOut({ scope: "local" }); }), enabled: !!session && owner.data === false,
    staleTime: Infinity, retry: 1 });
  const answered = owner.isError || owner.fetchStatus === "paused" || (owner.data === false ? !me.isPending || me.fetchStatus === "paused" : !owner.isPending);
  useEffect(() => {
    if (entering && answered) through("in", () => setHere((h) => ({ ...h, entering: false })));
  }, [entering, answered]);
  const { pathname, search } = useLocation();
  // #1443: once the owner's dashboard is on the screen, warm the Safety page's chunk at the next idle moment
  const isOwner = !!session && !code && owner.data === true;
  const [ready, setReady] = useState(false);
  useEffect(() => { if (isOwner) { prefetchSafetyWhenIdle(); preloadTabsWhenIdle(() => setReady(true)); } }, [isOwner]);
  // the pages one tap below the tab on screen: their answers are asked for once that tab has settled
  useEffect(() => {
    if (!ready) return;
    const t = window.setTimeout(() => { void import("./lib/warm").then((m) => m.warmBelow(qc, pathname), () => null); }, 600);
    return () => window.clearTimeout(t);
  }, [ready, pathname]);
  // W6-23 (#1585): after the first screen, check that this device's notifications still reach it (lib/pushcheck, lazy)
  useEffect(() => {
    if (!isOwner) return;
    const t = window.setTimeout(() => {
      void import("./lib/pushcheck").then((m) => m.startPushCheck(), () => null);
      // P7-19 (#1678): this start's speed, kept on this device only (lib/vitals, lazy)
      void import("./lib/vitals").then((m) => m.startVitals(), () => null);
    }, 4000);
    return () => window.clearTimeout(t);
  }, [isOwner]);

  // P7-7 (#1638): until the session is known, and while the owner check runs, the frame index.html was painted with stays
  // the page behind a sign-in e-mail's button: on to the phone app or the website, signed in here or not (lib/openlink.ts)
  if (pathname === "/open") return signing(<OpenLink />);
  if (session === undefined) return <BootFrame />;
  if (!session || entering === "form") return pathname === "/register"
    ? <Suspense fallback={<Skeleton variant="center" />}><Register search={search} /></Suspense> : signing(<SignIn ended={ended.current} />);
  if (code || entering === "code") return signing(<MfaCode session={session} />);
  // M-4 (#1231): offline at a cold start the ownership check is paused (react-query waits for a connection), not
  // failed: say so instead of a skeleton that never ends; it runs by itself when the connection is back.
  // "Not the owner" is only half an answer: who it is then can fail or wait in the same way.
  const who = owner.data === false ? me : owner, retry = () => { void who.refetch(); };
  if (who.isPending && who.fetchStatus === "paused") return signing(<NotOwner failed paused retry={retry} />);
  if (owner.isPending) return <BootFrame />;
  if (owner.data === false && me.isPending) return <Skeleton variant="center" />;
  if (owner.data === false && me.data?.member) {
    return <Suspense fallback={<Skeleton variant="center" />}><Member name={me.data.name} canInvite={me.data.can_invite === true} /></Suspense>;
  }
  if (owner.isError || owner.data === false) return signing(<NotOwner failed={who.isError} error={who.error} retry={retry} />);
  return (
    <Suspense fallback={<Skeleton variant="center" />}>
    <Routes>
      <Route element={<Shell snapshot={snap} tabs={TABS} ready={ready} />}>
        <Route index element={TABS["/"]} />
        <Route path="positions" element={TABS["/positions"]} />
        <Route path="positions/:id" element={page("Position detail", <TradeDetailPage />, "detail")} />
        <Route path="activity" element={page("Activity", <Tape />)} />
        <Route path="more" element={TABS["/more"]} />
        {/* v4: Trades is now Positions and Tape is Activity; old links keep working */}
        <Route path="trades" element={<Navigate to="/positions" replace />} />
        <Route path="trades/:id" element={<OldTrade />} />
        <Route path="tape" element={<Navigate to="/activity" replace />} />
        <Route path="holdings" element={<Navigate to="/positions" replace />} />
        {/* page map v6 (#1600): the tab names as addresses */}
        <Route path="portfolio" element={<Moved to="/positions" />} />
        <Route path="rules" element={<Moved to="/rule/rules" />} />
        <Route path="rules/lists" element={<Moved to="/rule/lists" />} />
        {/* #1321: Results replaces Report; the old address opens it (page_map_v5 section 8) */}
        <Route path="results" element={page("Results", <Results />)} />
        <Route path="report" element={<Moved to="/results" />} />
        {/* page_map_v5.md section 8: Engine is now Safety (with the controls from Run & settings) */}
        <Route path="safety" element={TABS["/safety"]} />
        <Route path="health" element={<Moved to="/safety" />} />
        {/* #1339 (page_map_v5 section 8): Go / no-go and Strategy are the Rule page now; old links keep working */}
        <Route path="rule" element={page("Rule", <Rule />)} />
        {/* #1602 (owner, 17 Dec 2026): the retired day rules' pages are removed; their old addresses open Rules */}
        <Route path="rule/retired/*" element={<Navigate to="/rule/rules" replace />} />
        <Route path="rule/lists" element={page("Stock lists", <StockLists />)} />
        <Route path="rule/rules" element={TABS["/rule/rules"]} />
        {/* one route for /new and /:id, so the builder stays mounted when its first save gives the draft its address */}
        <Route path="rule/rules/new" element={page("New rule", <NewRule />)} />
        <Route path="rule/rules/:id" element={page("Rule card", <RuleScreen />)} />
        {/* R7: opened from a passed rule's card ("Run as a paper experiment…"). N7-5 (#1604): R8 "Confirm this week's
            orders" had no link and nothing runs a paper experiment yet, so its route and screen are removed until the
            engine side is scheduled (git history keeps them) */}
        <Route path="rule/rules/:id/experiment" element={page("Paper experiment", <RuleExperiment />)} />
        <Route path="gate" element={<Moved to="/rule#evidence" />} />
        <Route path="strategy/*" element={<Navigate to="/rule/rules" replace />} />
        <Route path="settings" element={page("Settings", <Settings />)} />
        <Route path="how" element={page("How it decides", <HowItDecides />)} />
        <Route path="profiles/custom" element={page("Rule builder", <NewBuilder />)} />
        <Route path="profiles/custom/:id" element={page("Rule", <SavedRule />)} />
        <Route path="profiles/custom/:id/edit" element={page("Rule builder", <EditBuilder />)} />
        <Route path="side/:id" element={page("Side run", <SideRunPage />)} />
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

// A return from the emailed sign-in link drops its marker from the address. Otherwise, a signed-out first load (sign-in or
// /register) has sign-in's light from the first frame (lib/glow.ts).
if (!primeGlowFromUrl()) primeGlowArrival();

// D7-1 (#1660): each navigation's direction from the history index (not the address depth), on <html data-nav>, before
// React draws the new page. Between two kept tab pages it is a tab change.
deferPopstate(); // before the router and watchNavDirection: Back slides too (lib/popTransition.ts)
watchNavDirection((p) => KEPT.includes(p));
// its keyframes: a stylesheet of its own, fetched once the first screen is up (first-load CSS budget)
setTimeout(() => { void import("./navtransitions.css"); }, 500);

createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={qc}>
    <BrowserRouter><ErrorBoundary name="App"><Gate /></ErrorBoundary></BrowserRouter>
  </QueryClientProvider>,
);
