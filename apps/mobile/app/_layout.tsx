// The app's frame: the providers, the fonts, and the one guard that shows the dashboard only to a signed-in session that
// has passed its second factor (the web's gate). Inside it, the run on screen (src/run.tsx); every page draws its own
// header from that. `install` first: storage (modules shared with the web keep drafts, logos and choices in it) and what
// makes a phone quick.
import "@/install";
import { Outfit_400Regular } from "@expo-google-fonts/outfit/400Regular";
import { Outfit_500Medium } from "@expo-google-fonts/outfit/500Medium";
import { Outfit_600SemiBold } from "@expo-google-fonts/outfit/600SemiBold";
import { Outfit_700Bold } from "@expo-google-fonts/outfit/700Bold";
import { QueryClientProvider } from "@tanstack/react-query";
import { useFonts } from "expo-font";
import { Redirect, Stack, router, usePathname } from "expo-router";
import * as SplashScreen from "expo-splash-screen";
import { NavigationBar } from "expo-navigation-bar";
import { StatusBar } from "expo-status-bar";
import { type ReactNode, memo, useEffect, useMemo, useState } from "react";
import { View } from "react-native";
import { GestureHandlerRootView } from "react-native-gesture-handler";
import { SafeAreaProvider } from "react-native-safe-area-context";
import { anchorFor } from "@kaibot/shared/glow";
import { pageHeading } from "@kaibot/shared/pagetitle";
import { hm } from "@kaibot/shared/shellstate";
import { AuthProvider, beforeSignOut, useAuth } from "@/auth";
import { wireFocus, wireOnline } from "@/net";
import { leave, onTap, recheck } from "@/notify";
import { makeQueryClient } from "@/queries";
import { RunProvider, useFrame, useGate } from "@/run";
import { ThemeProvider, useTheme } from "@/theme";
import { Button } from "@/ui/Button";
import { Card } from "@/ui/Card";
import { Screen } from "@/ui/Screen";
import { ErrorState, Loading } from "@/ui/States";
import { T } from "@/ui/Text";
import { ToastProvider } from "@/ui/Toast";
import { useStill } from "@/ui/motion";

const SPLASH_MS = 1200;
void SplashScreen.preventAutoHideAsync().catch(() => {});

export default function Root() {
  const [qc] = useState(makeQueryClient);
  // a font that does not load leaves the phone's own: the figures matter more than the letters
  const [fonts, failed] = useFonts({ Outfit_400Regular, Outfit_500Medium, Outfit_600SemiBold, Outfit_700Bold });
  const ready = fonts || !!failed;
  useEffect(() => wireOnline(), []);
  useEffect(() => wireFocus(), []);
  useEffect(() => beforeSignOut(leave), []);
  if (!ready) return null;
  return (
    <GestureHandlerRootView style={{ flex: 1 }}>
      <SafeAreaProvider>
        <ThemeProvider>
          <QueryClientProvider client={qc}>
            <AuthProvider><ToastProvider><Frame /></ToastProvider></AuthProvider>
          </QueryClientProvider>
        </ThemeProvider>
      </SafeAreaProvider>
    </GestureHandlerRootView>
  );
}

function Frame() {
  const { state, snapshot } = useAuth(), path = usePathname(), inside = state.kind === "signedIn";
  // Android's notifications (src/notify.ts): a tap opens its page once the owner is in; at start this phone's address is checked
  useEffect(() => { if (!inside) return; void recheck(); return onTap((page) => router.navigate(page as never)); }, [inside]);
  // the logo stays until the stored session is read, so the first page on screen has something on it; not longer than a
  // moment: a slow answer gets the page's skeleton
  const waiting = state.kind === "loading";
  useEffect(() => { const h = () => void SplashScreen.hideAsync().catch(() => {}); if (!waiting) return h(); const id = setTimeout(h, SPLASH_MS); return () => clearTimeout(id); }, [waiting]);
  if (waiting) return <View style={{ flex: 1 }} pointerEvents="none"><Screen anchor={anchorFor(path)} header="plain" tabs><PageWait path={path} /></Screen></View>;
  return (
    <RunProvider on={inside} snapshot={snapshot}><Pages inside={inside} /></RunProvider>
  );
}
/** What stands on a page that waits: its name and its skeleton, never an empty page. */
function PageWait({ path }: { path: string }) {
  const name = pageHeading(path);
  return <>{name && <T size="xl" accessibilityRole="header">{name}</T>}<Loading variant={path === "/" ? "dashboard" : "list"} titled={!!name} /></>;
}
const held = ({ children }: { children: ReactNode }) => <Held>{children}</Held>;
/** The navigator. It is drawn again only when the theme or the session changes, never for an answer or a new address. */
const Pages = memo(function Pages({ inside }: { inside: boolean }) {
  const t = useTheme(), still = useStill();
  const options = useMemo(() => ({ headerShown: false, contentStyle: { backgroundColor: t.c.bg }, animation: still ? "none" as const : "default" as const, gestureEnabled: true }), [t, still]);
  return (
    <>
      <StatusBar style={t.scheme === "dark" ? "light" : "dark"} />
      {/* Android's back, home and recents buttons: light on the dark theme, dark on the light one, whatever the phone's own setting */}
      <NavigationBar style={t.scheme === "dark" ? "light" : "dark"} />
      <Stack screenLayout={held} screenOptions={options}>
        <Stack.Protected guard={inside}>
          {["(tabs)", "start", "positions/[id]", "rule/rules/[id]/index", "rule/rules/[id]/experiment", "profiles/custom/index", "profiles/custom/[id]", "side/[id]"].map((n) => <Stack.Screen key={n} name={n} />)}
        </Stack.Protected>
        <Stack.Protected guard={!inside}><Stack.Screen name="sign-in" options={{ animation: "fade" }} /><Stack.Screen name="register" /></Stack.Protected>
      </Stack>
    </>
  );
});
/** A page waits here while there is no run behind it: its skeleton, an error with a retry, or the first screen ("Start
 *  your first paper run"), as on the web. The pages that start a run need none. */
function Held({ children }: { children: ReactNode }) {
  const gate = useGate(), path = usePathname(), t = useTheme(), frame = useFrame(), kept = frame?.ctx.asOf;
  // the last visit's figures are Home's only: every other page waits for live answers, and offline says so
  if (!gate && kept && path !== "/")
    return (
      <Screen anchor={anchorFor(path)} tabs>
        {frame.online ? <PageWait path={path} /> : <Card><T weight="600">{`Offline · as of ${hm(kept.at)}`}</T><T tone="text2">{`This page needs a connection. Home shows the figures from ${hm(kept.at)}.`}</T>
          <Button kind="link" label="Home" onPress={() => router.navigate("/")} style={{ marginTop: -t.space[2], minWidth: t.size.tap }} /></Card>}
      </Screen>
    );
  if (!gate || path === "/start" || path.startsWith("/profiles/")) return children;
  if (gate.kind === "none") return <Redirect href="/start" />;
  return <Screen anchor={anchorFor(path)} header="plain" tabs>{gate.kind === "error" ? <ErrorState what="Your runs" error={gate.error} retry={gate.retry} /> : <PageWait path={path} />}</Screen>;
}
