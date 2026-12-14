// The phone tabs of page map v5 (section 5): Home · Positions · Activity · Safety · More. Results, Rule and Settings
// are under More, as on the web.
import { Tabs } from "expo-router";
import { type ColorValue, Text } from "react-native";
import { useTheme } from "@/theme";

const glyph = (g: string) => function Icon({ color }: { color: ColorValue }) { return <Text style={{ color, fontSize: 18 }}>{g}</Text>; };

export default function TabsLayout() {
  const t = useTheme();
  return (
    <Tabs screenOptions={{ headerStyle: { backgroundColor: t.c.bg }, headerTintColor: t.c.text, headerShadowVisible: false,
      tabBarStyle: { backgroundColor: t.c.surface, borderTopColor: t.c.line }, tabBarActiveTintColor: t.c.accentText,
      tabBarInactiveTintColor: t.c.text3, sceneStyle: { backgroundColor: t.c.bg } }}>
      <Tabs.Screen name="index" options={{ title: "Home", headerTitle: "kaibo · paper", tabBarIcon: glyph("⌂") }} />
      <Tabs.Screen name="positions" options={{ title: "Positions", tabBarIcon: glyph("≡") }} />
      <Tabs.Screen name="activity" options={{ title: "Activity", tabBarIcon: glyph("≣") }} />
      <Tabs.Screen name="safety" options={{ title: "Safety", tabBarIcon: glyph("◇") }} />
      <Tabs.Screen name="more" options={{ title: "More", tabBarIcon: glyph("⋯") }} />
    </Tabs>
  );
}
