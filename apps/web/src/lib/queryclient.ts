import { MutationCache, QueryClient, onlineManager } from "@tanstack/react-query";
import { offlineNow } from "./keptsession";
import { STALE } from "./poll";
import { again, refuseOffline, retryDelay } from "./writes";

/** The app's one query client. Mutations: never held for later (lib/writes.ts); offline they fail before anything runs, a
 *  look-up first included. */
export function makeQueryClient(): QueryClient {
  // The library takes a connection for granted until the first "offline" event: a start without one asked, failed, and
  // showed "You seem to be offline" instead of the last visit's figures (lib/snapshot.ts).
  if (offlineNow()) onlineManager.setOnline(false);
  return new QueryClient({
    mutationCache: new MutationCache({ onMutate: () => refuseOffline() }),
    defaultOptions: {
      // the library asks again by itself when the window has the focus
      queries: { retry: again, retryDelay, staleTime: STALE.default, refetchIntervalInBackground: false },
      mutations: { networkMode: "always" },
    },
  });
}
