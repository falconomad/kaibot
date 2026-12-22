import { useCallback, useRef } from "react";

/** A command is sent once per press: the mutation says it is busy only at its next draw, so a second tap in that moment
 *  would send it again. `run` ignores it until the first one is answered. */
export function useOnce() {
  const out = useRef(false);
  return useCallback((send: (answered: { onSettled: () => void }) => void) => {
    if (out.current) return;
    out.current = true;
    send({ onSettled: () => { out.current = false; } });
  }, []);
}
