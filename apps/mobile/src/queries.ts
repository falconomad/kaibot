import { QueryClient } from "@tanstack/react-query";

export const makeQueryClient = () => new QueryClient({ defaultOptions: { queries: { staleTime: 30_000, retry: 1 },
  // A command pressed without a connection fails at once and says so. The library's own way is to hold it and send it by
  // itself when the connection is back, perhaps hours later: no command of the owner's is ever kept waiting on the phone.
  mutations: { networkMode: "always" } } });
