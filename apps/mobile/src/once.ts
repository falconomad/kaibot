import { useCallback, useRef } from "react";

/** A command is sent once per press: the mutation says it is busy only at its next draw, so a second tap in that moment
 *  would send it again. `run` ignores it until the first one is answered. Give it `mutateAsync`: its answer comes also when
 *  the page has gone to rest behind another tab, where the callbacks of `mutate` are never called. */
export function useOnce() {
  const out = useRef(false);
  return useCallback((send: () => Promise<unknown>) => {
    if (out.current) return;
    out.current = true;
    void send().catch(() => {}).finally(() => { out.current = false; }); // the page reads the error from the mutation
  }, []);
}
