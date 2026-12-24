import { router } from "expo-router";
import { PORTFOLIO } from "@kaibot/shared/portfolioview";
import { Segmented } from "./Segmented";

/** Portfolio's three segments, Open, Closed and Activity (the web's PortfolioSeg): each is a page of its own. */
export function PortfolioSeg({ at }: { at: "open" | "closed" | "activity" }) {
  return <Segmented tabs pages full label="Portfolio" items={PORTFOLIO.map((s) => [s.key, s.label] as const)} value={at}
    onChange={(k) => (k === "activity" ? router.navigate("/activity") : router.navigate({ pathname: "/positions", params: { show: k } }))} />;
}
