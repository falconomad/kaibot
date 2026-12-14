// The app's frame: the providers, and the one guard that shows the dashboard only to a signed-in session that has
// passed its second factor (the web's gate). Everything else is the sign-in screen.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Stack } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useEffect, useState } from "react";
import { SafeAreaProvider } from "react-native-safe-area-context";
import { AuthProvider, useAuth } from "@/auth";
import { wireOnline } from "@/net";
import { ThemeProvider, useTheme } from "@/theme";

export default function Root() {
  const [qc] = useState(() => new QueryClient({ defaultOptions: { queries: { staleTime: 15_000, retry: 1 } } }));
  useEffect(() => wireOnline(), []);
  return (
    <SafeAreaProvider>
      <ThemeProvider>
        <QueryClientProvider client={qc}>
          <AuthProvider>
            <Frame />
          </AuthProvider>
        </QueryClientProvider>
      </ThemeProvider>
    </SafeAreaProvider>
  );
}

function Frame() {
  const t = useTheme();
  const { state } = useAuth();
  const inside = state.kind === "signedIn";
  const header = { headerStyle: { backgroundColor: t.c.bg }, headerTintColor: t.c.text, headerShadowVisible: false,
    contentStyle: { backgroundColor: t.c.bg } };
  return (
    <>
      <StatusBar style={t.scheme === "dark" ? "light" : "dark"} />
      <Stack screenOptions={header}>
        <Stack.Protected guard={inside}>
          <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
          <Stack.Screen name="results" options={{ title: "Results" }} />
          <Stack.Screen name="rule" options={{ title: "Rule" }} />
          <Stack.Screen name="settings" options={{ title: "Settings" }} />
          <Stack.Screen name="help" options={{ title: "Help" }} />
        </Stack.Protected>
        <Stack.Protected guard={!inside}>
          <Stack.Screen name="sign-in" options={{ headerShown: false }} />
        </Stack.Protected>
      </Stack>
    </>
  );
}
