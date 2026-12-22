// The pages a tab or a segment opens (the web's TAB_PAGES, lib/navmap.ts): they stay alive and change with a fade, never
// a push. A page that is not on screen rests (`activityEnabled`): it keeps what it shows and where it stood, but asks for
// nothing and is not drawn again until it is back. Five of them are tabs; the tab bar (ui/TabBar.tsx) shows which tab a page belongs to.
import { Tabs, router, usePathname } from "expo-router";
import { useEffect, useMemo, useRef } from "react";
import { useFrame } from "@/run";
import { TabBar } from "@/ui/TabBar";
import { useStill } from "@/ui/motion";

/** SDK 58 draws only the screens declared here: a page missing from this list is a blank screen (routes.test.ts). */
const PAGES = ["index", "positions", "activity", "rule/rules/index", "rule/lists", "rule/index", "safety", "more", "results", "settings", "how"];

/** The four other tabs are built while the owner reads the first one, one after another, so the first tap on a tab finds its
 *  page ready. */
const WARM = ["/positions", "/rule/rules", "/safety", "/more"] as const, FIRST = 1500, EACH = 450;
const bar = () => <TabBar />;

export default function TabsLayout() {
  const still = useStill(), ready = !!useFrame()?.ctx.overview;
  const options = useMemo(() => ({ headerShown: false, animation: still ? "none" as const : "fade" as const, transitionSpec: { animation: "timing" as const, config: { duration: still ? 0 : 90 } }, lazy: true, sceneStyle: { backgroundColor: "transparent" } }), [still]);
  // a page that was opened already is left alone: building it again would forget its address ("Closed", a filter)
  const path = usePathname(), seen = useRef(new Set<string>());
  useEffect(() => { seen.current.add(path); }, [path]);
  useEffect(() => {
    if (!ready) return;
    const ids = WARM.map((to, i) => setTimeout(() => { if (!seen.current.has(to)) router.prefetch(to); }, FIRST + i * EACH));
    return () => ids.forEach(clearTimeout);
  }, [ready]);
  return (
    <Tabs activityEnabled backBehavior="history" tabBar={bar} screenOptions={options}>
      {/* Safety never rests: a command on its way must find its page listening when the answer comes */}
      {PAGES.map((n) => <Tabs.Screen key={n} name={n} activityEnabled={n === "safety" ? false : undefined} />)}
    </Tabs>
  );
}
