// The pages a tab or a segment opens (the web's TAB_PAGES, lib/navmap.ts): they stay alive and change with a fade, never
// a push. A page that is not on screen rests (`activityEnabled`): it keeps what it shows and where it stood, but asks for
// nothing and is not drawn again until it is back. Five of them are tabs; the tab bar (ui/TabBar.tsx) shows which tab a page belongs to.
import { Tabs } from "expo-router";
import { useMemo } from "react";
import type { ReactNode } from "react";
import { Held } from "@/Held";
import { useFrame } from "@/run";
import { Warm } from "@/warm";
import { TabBar } from "@/ui/TabBar";
import { InTabs } from "@/ui/inTabs";
import { useStill } from "@/ui/motion";

/** SDK 58 draws only the screens declared here: a page missing from this list is a blank screen (routes.test.ts). */
const PAGES = ["index", "positions", "activity", "rule/rules/index", "rule/lists", "rule/index", "safety", "more", "results", "settings", "how"];

const held = ({ children, route }: { children: ReactNode; route: { name: string } }) => <Held at={`/${route.name.replace(/(^|\/)index$/, "")}`}>{children}</Held>;
const bar = () => <TabBar />;
export default function TabsLayout() {
  const still = useStill(), ready = !!useFrame()?.ctx.overview;
  const options = useMemo(() => ({ headerShown: false, animation: still ? "none" as const : "fade" as const, transitionSpec: { animation: "timing" as const, config: { duration: still ? 0 : 90 } }, lazy: true, sceneStyle: { backgroundColor: "transparent" } }), [still]);
  return (
    <InTabs.Provider value>
    <Warm ready={ready} />
    <Tabs screenLayout={held} activityEnabled backBehavior="history" tabBar={bar} screenOptions={options}>
      {/* Safety never rests: a command on its way must find its page listening when the answer comes */}
      {PAGES.map((n) => <Tabs.Screen key={n} name={n} activityEnabled={n === "safety" ? false : undefined} />)}
    </Tabs>
    </InTabs.Provider>
  );
}
