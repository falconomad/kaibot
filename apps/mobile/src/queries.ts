import { MutationCache, QueryClient } from "@tanstack/react-query";
import { again } from "./patient";
import { refuseOffline } from "@kaibot/shared/writes";

export const makeQueryClient = () => new QueryClient({
  // A command pressed without a connection fails at once and says so, before anything runs (lib/writes.ts, as on the web).
  // The library's own way is to hold it and send it by itself when the connection is back, perhaps hours later.
  mutationCache: new MutationCache({ onMutate: () => refuseOffline() }),
  defaultOptions: { queries: { staleTime: 30_000, retry: again }, mutations: { networkMode: "always" } } });
