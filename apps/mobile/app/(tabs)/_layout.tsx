// The pages a tab or a segment opens (the web's TAB_PAGES, lib/navmap.ts): they stay alive and change with a fade, never
// a push. Five of them are tabs; the tab bar (ui/TabBar.tsx) shows which tab a page belongs to.
import { Tabs } from "expo-router";
import { TabBar } from "@/ui/TabBar";
import { useStill } from "@/ui/motion";

/** SDK 58 draws only the screens declared here: a page missing from this list is a blank screen (routes.test.ts). */
const PAGES = ["index", "positions", "activity", "rule/rules/index", "rule/lists", "rule/index", "safety", "more", "results", "settings", "how"];

export default function TabsLayout() {
  const still = useStill();
  return (
    <Tabs backBehavior="history" tabBar={() => <TabBar />} screenOptions={{ headerShown: false, animation: still ? "none" : "fade", lazy: true, sceneStyle: { backgroundColor: "transparent" } }}>
      {PAGES.map((n) => <Tabs.Screen key={n} name={n} />)}
    </Tabs>
  );
}
