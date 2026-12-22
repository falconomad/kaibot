import { useQuery } from "@tanstack/react-query";
import { library } from "@kaibot/shared/rulesApi";

/** The owner's rules, lists and tests left: one question for the whole Rules area, under the web's key. */
export const useRulesLibrary = () => useQuery({ queryKey: ["rules"], queryFn: library, staleTime: 30_000 });
