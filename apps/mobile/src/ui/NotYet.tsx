import { NAME } from "@kaibot/shared/brand";
import { Screen, type ScreenProps } from "./Screen";
import { EmptyState } from "./States";

/** A page that is still being built for the phone: says so, and where it is on the web app meanwhile. */
export function NotYet({ title, web, ...screen }: { title: string; web: string } & Omit<ScreenProps, "children" | "title">) {
  return <Screen title={title} {...screen}><EmptyState>{`This page is still being built for the phone. It is on the web app of ${NAME} at ${web}.`}</EmptyState></Screen>;
}
