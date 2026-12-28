// The app's frame: the providers, the fonts, and the one guard that shows the dashboard only to a signed-in session that
// has passed its second factor (the web's gate). Inside it, the run on screen (src/run.tsx); every page draws its own
// header from that. `install` first: storage (modules shared with the web keep drafts, logos and choices in it) and what
// makes a phone quick.
import { openPage } from "@/openPage";
import "@/install";
import "@/drafts";
import { Outfit_400Regular } from "@expo-google-fonts/outfit/400Regular";
import { Outfit_500Medium } from "@expo-google-fonts/outfit/500Medium";
import { Outfit_600SemiBold } from "@expo-google-fonts/outfit/600SemiBold";
import { Outfit_700Bold } from "@expo-google-fonts/outfit/700Bold";
import { QueryClientProvider } from "@tanstack/react-query";
import { useFonts } from "expo-font";
import { Stack, usePathname } from "expo-router";
import * as SplashScreen from "expo-splash-screen";
import { NavigationBar } from "expo-navigation-bar";
import { StatusBar } from "expo-status-bar";
import { type ReactNode, memo, useEffect, useMemo, useState } from "react";
import { View } from "react-native";
import { GestureHandlerRootView } from "react-native-gesture-handler";
import { SafeAreaProvider } from "react-native-safe-area-context";
import { anchorFor } from "@kaibot/shared/glow";
import { Held, PageWait } from "@/Held";
import { AuthProvider, beforeSignOut, useAuth } from "@/auth";
import { wireFocus, wireOnline } from "@/net";
import { leave, onTap, startCheck } from "@/notify";
import { makeQueryClient } from "@/queries";
import { RunProvider, pageOfRun } from "@/run";
import { ThemeProvider, useTheme } from "@/theme";
import { Screen } from "@/ui/Screen";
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
  // Android's notifications (src/notify.ts): a tap opens its page once the owner is in; this phone's address and time zone are checked
  useEffect(() => { if (!inside) return; const checks = startCheck(), taps = onTap((page) => openPage(pageOfRun(page) as never)); return () => { checks(); taps(); }; }, [inside]);
  // the logo stays until the stored session is read, so the first page on screen has something on it; not longer than a
  // moment: a slow answer gets the page's skeleton
  const waiting = state.kind === "loading";
  useEffect(() => { const h = () => void SplashScreen.hideAsync().catch(() => {}); if (!waiting) return h(); const id = setTimeout(h, SPLASH_MS); return () => clearTimeout(id); }, [waiting]);
  if (waiting) return <View style={{ flex: 1 }} pointerEvents="none"><Screen anchor={anchorFor(path)} header="plain" tabs><PageWait path={path} /></Screen></View>;
  return (
    <RunProvider on={inside} snapshot={snapshot}><Pages inside={inside} /></RunProvider>
  );
}
// not around the tabs: taken off the screen, their navigator would forget the page that was asked for. They hold each page themselves.
const held = ({ children, route }: { children: ReactNode; route: { name: string } }) => (route.name === "(tabs)" ? <>{children}</> : <Held>{children}</Held>);
/** The navigator. It is drawn again only when the theme or the session changes, never for an answer or a new address. */
const Pages = memo(function Pages({ inside }: { inside: boolean }) {
  const t = useTheme(), still = useStill();
  const options = useMemo(() => ({ headerShown: false, contentStyle: { backgroundColor: t.c.bg }, animation: still ? "none" as const : "default" as const, gestureEnabled: true }), [t, still]);
  // signing in and out: one page fades into the other, as on the web (lib/door.ts), never a slide
  const door = { animation: still ? "none" as const : "fade" as const };
  return (
    <>
      <StatusBar style={t.scheme === "dark" ? "light" : "dark"} />
      {/* Android's back, home and recents buttons: light on the dark theme, dark on the light one, whatever the phone's own setting */}
      <NavigationBar style={t.scheme === "dark" ? "light" : "dark"} />
      <Stack screenLayout={held} screenOptions={options}>
        <Stack.Protected guard={inside}>
          {["(tabs)", "start", "positions/[id]", "rule/rules/new", "rule/rules/[id]/index", "rule/rules/[id]/experiment", "profiles/custom/index", "profiles/custom/[id]/index", "profiles/custom/[id]/edit", "side/[id]"].map((n) => <Stack.Screen key={n} name={n} options={n === "(tabs)" ? door : undefined} />)}
        </Stack.Protected>
        <Stack.Protected guard={!inside}><Stack.Screen name="sign-in" options={door} /><Stack.Screen name="register" /></Stack.Protected>
        {/* the e-mail's button (src/signin/OpenLink.tsx): it decides by itself where to go on, signed in or not */}
        <Stack.Screen name="open" options={{ animation: "none" }} />
      </Stack>
    </>
  );
});
