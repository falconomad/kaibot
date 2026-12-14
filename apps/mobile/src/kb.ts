import type { KbApi } from "@kaibot/shared/kbapi";
import { useAuth } from "./auth";

/** The kb_* answers of the signed-in client (screens are only shown signed in, app/_layout.tsx). */
export function useKb(): KbApi {
  const { client } = useAuth();
  if (!client) throw new Error("no client");
  return client.kb;
}
