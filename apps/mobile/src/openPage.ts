// Opens an address of this app. A tab's own page is gone back to, in the one tab group there is: `navigate` from a page over the
// tabs puts a second group on top of the first, and every one of them stays alive.
import { type Href, router } from "expo-router";
import { TAB_PAGES } from "@kaibot/shared/navmap";

export const openPage = (to: string | { pathname: string; params?: Record<string, string> }) => {
  const path = (typeof to === "string" ? to : to.pathname).split("?")[0];
  if (TAB_PAGES.includes(path)) router.dismissTo(to as Href); else router.navigate(to as Href);
};
