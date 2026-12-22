// The app's frame: the providers, the fonts, and the one guard that shows the dashboard only to a signed-in session that
// has passed its second factor (the web's gate). Inside it, the run on screen (src/run.tsx); every page draws its own
// header from that. `localStorage` first: modules shared with the web keep drafts, logos and choices in it.
import "expo-sqlite/localStorage/install";
import { Outfit_400Regular } from "@expo-google-fonts/outfit/400Regular";
import { Outfit_500Medium } from "@expo-google-fonts/outfit/500Medium";
import { Outfit_600SemiBold } from "@expo-google-fonts/outfit/600SemiBold";
import { Outfit_700Bold } from "@expo-google-fonts/outfit/700Bold";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useFonts } from "expo-font";
import { Redirect, Stack, usePathname } from "expo-router";
import * as SplashScreen from "expo-splash-screen";
import { StatusBar } from "expo-status-bar";
import { type ReactNode, useEffect, useState } from "react";
import { GestureHandlerRootView } from "react-native-gesture-handler";
import { SafeAreaProvider } from "react-native-safe-area-context";
import { anchorFor } from "@kaibot/shared/glow";
import { AuthProvider, useAuth } from "@/auth";
import { wireOnline } from "@/net";
import { RunProvider, useGate } from "@/run";
import { ThemeProvider, useTheme } from "@/theme";
import { PageGlow } from "@/ui/PageGlow";
import { Screen } from "@/ui/Screen";
import { ErrorState, Loading } from "@/ui/States";
import { ToastProvider } from "@/ui/Toast";
import { useStill } from "@/ui/motion";

void SplashScreen.preventAutoHideAsync().catch(() => {});

export default function Root() {
  const [qc] = useState(() => new QueryClient({ defaultOptions: { queries: { staleTime: 30_000, retry: 1 } } }));
  // a font that does not load leaves the phone's own: the figures matter more than the letters
  const [fonts, failed] = useFonts({ Outfit_400Regular, Outfit_500Medium, Outfit_600SemiBold, Outfit_700Bold });
  const ready = fonts || !!failed;
  useEffect(() => wireOnline(), []);
  useEffect(() => { if (ready) void SplashScreen.hideAsync().catch(() => {}); }, [ready]);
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
  const t = useTheme(), still = useStill(), { state } = useAuth(), inside = state.kind === "signedIn", path = usePathname();
  if (state.kind === "loading") return <PageGlow anchor="home" />; // the stored session is being read: neither page yet
  return (
    <RunProvider path={path} on={inside}>
      <StatusBar style={t.scheme === "dark" ? "light" : "dark"} />
      <Stack screenLayout={({ children }) => <Held>{children}</Held>} screenOptions={{ headerShown: false, contentStyle: { backgroundColor: t.c.bg }, animation: still ? "none" : "default", gestureEnabled: true }}>
        <Stack.Protected guard={inside}>
          {["(tabs)", "start", "positions/[id]", "rule/rules/[id]/index", "rule/rules/[id]/experiment", "profiles/custom/index", "profiles/custom/[id]", "side/[id]"].map((n) => <Stack.Screen key={n} name={n} />)}
        </Stack.Protected>
        <Stack.Protected guard={!inside}><Stack.Screen name="sign-in" options={{ animation: "fade" }} /><Stack.Screen name="register" /></Stack.Protected>
      </Stack>
    </RunProvider>
  );
}
/** A page waits here while there is no run behind it: its skeleton, an error with a retry, or the first screen ("Start
 *  your first paper run"), as on the web. The pages that start a run need none. */
function Held({ children }: { children: ReactNode }) {
  const gate = useGate(), path = usePathname();
  if (!gate || path === "/start" || path.startsWith("/profiles/")) return children;
  if (gate.kind === "none") return <Redirect href="/start" />;
  return <Screen anchor={anchorFor(path)} header="plain" tabs>{gate.kind === "error" ? <ErrorState what="Your runs" error={gate.error} retry={gate.retry} /> : <Loading variant={path === "/" ? "dashboard" : "list"} />}</Screen>;
}
