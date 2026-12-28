// A page: the header, the scrolling column with the web's phone margins, and (on a page pushed over the tabs)
// the tab bar. Pull to refresh when the page can.
import { type ComponentProps, type ReactNode, useContext, useState } from "react";
import { KeyboardAvoidingView, RefreshControl, ScrollView, View } from "react-native";
import { type Anchor } from "@kaibot/shared/glow";
import { useTheme } from "../theme";
import { AppHeader } from "./AppHeader";
import { Back } from "./Back";
import { Credit } from "./Credit";
import { ErrorBoundary } from "./ErrorBoundary";
import { TabBar } from "./TabBar";
import { T } from "./Text";
import { InTabs } from "./inTabs";
import { keyboardBehavior, useEdges } from "./platform";

export interface ScreenProps { children: ReactNode; /** the place it belongs to (its name when the page breaks) */ anchor?: Anchor; /** the page's name, as an h1 */ title?: string; /** the page it came from: the round button before the title */ back?: string | { label: string; to?: string; onPress?: () => void };
  /** a page over the tabs draws the tab bar itself (default: when it has `back`) */ tabs?: boolean; header?: "app" | "plain" | "none"; onRefresh?: () => unknown; refreshing?: boolean;
  /** stays under the scrolling part: a page's one action */ footer?: ReactNode; scrollRef?: ComponentProps<typeof ScrollView>["ref"]; /** no scrolling of its own (a list that scrolls itself) */ fixed?: boolean; /** and no margins: the list has them */ flush?: boolean; /** stays at the top while the page scrolls under it, and what comes after it (the Custom wizard's picture over its controls) */ sticky?: ReactNode; after?: ReactNode; /** what stands in when the page itself breaks (Safety) */ fallback?: (retry: () => void) => ReactNode; testID?: string }

export function Screen({ children, anchor = "more", title, back, tabs = back !== undefined, header = "app", onRefresh, refreshing, footer, scrollRef, fixed = false, flush = false, sticky, after, fallback, testID }: ScreenProps) {
  // without a tab bar below it the page itself keeps clear of the phone's own bar (Android's buttons, the iPhone's home line)
  const t = useTheme(), [pulling, setPulling] = useState(false), inTabs = useContext(InTabs), alone = !inTabs && !tabs, edge = useEdges(), under = alone ? edge.bottom : 0;
  const pull = onRefresh && (() => { setPulling(true); void Promise.resolve(onRefresh()).finally(() => setPulling(false)); });
  const name = title !== undefined && <T size="xl" weight="600" accessibilityRole="header">{title}</T>;
  const top = (
    <>
      {back !== undefined ? <Back {...(typeof back === "string" ? { label: back } : back)}>{name}</Back> : name}
    </>
  );
  const inside = <ErrorBoundary name={title ?? anchor} fallback={fallback}>{children}</ErrorBoundary>;
  const pad = { padding: t.space[4], gap: t.space[4] };
  return (
    <View style={{ flex: 1, backgroundColor: t.c.bg }} testID={testID}>
      {header !== "none" && <AppHeader run={header === "app"} />}
      <KeyboardAvoidingView behavior={keyboardBehavior} style={{ flex: 1 }}>
        {fixed ? <View style={[{ flex: 1 }, !flush && pad, !footer && under > 0 && { paddingBottom: under }]}>{top}{inside}</View> : (
          <ScrollView testID="screen-scroll" ref={scrollRef} stickyHeaderIndices={sticky ? [1] : undefined} style={{ flex: 1 }} contentContainerStyle={[!sticky && pad, { flexGrow: 1, paddingBottom: t.space[2] + (footer ? 0 : under) }]} keyboardShouldPersistTaps="handled" keyboardDismissMode="on-drag" showsVerticalScrollIndicator={false}
            refreshControl={pull ? <RefreshControl refreshing={refreshing ?? pulling} onRefresh={pull} tintColor={t.c.text3} colors={[t.c.accent]} progressBackgroundColor={t.c.surface} /> : undefined}>
            {sticky ? [<View key="top" style={pad}>{top}{inside}</View>,
              <View key="sticky" style={{ paddingHorizontal: t.space[4], paddingVertical: t.space[2], backgroundColor: t.c.bg, borderBottomWidth: 1, borderBottomColor: t.c.line }}>{sticky}</View>, <View key="after" style={pad}>{after}</View>] : <>{top}{inside}</>}
            {header === "app" && <View style={{ flexGrow: 1, justifyContent: "flex-end" }}><Credit /></View>}
          </ScrollView>
        )}
        {footer && <View testID="screen-footer" style={{ paddingHorizontal: t.space[4], paddingTop: t.space[3], paddingBottom: Math.max(t.space[3], under && under + t.space[1]), backgroundColor: t.c.bg, borderTopWidth: 1, borderTopColor: t.c.surface2 }}>{footer}</View>}
      </KeyboardAvoidingView>
      {tabs && !inTabs && <TabBar />}
    </View>
  );
}
