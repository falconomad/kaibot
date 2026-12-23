import { useEffect, useState } from "react";

/** #886: whether this device has a connection (navigator.onLine and its events). */
export function useOnline(): boolean {
  const [on, set] = useState(() => (typeof navigator === "undefined" ? true : navigator.onLine !== false));
  useEffect(() => {
    const up = () => set(true), down = () => set(false);
    window.addEventListener("online", up);
    window.addEventListener("offline", down);
    return () => { window.removeEventListener("online", up); window.removeEventListener("offline", down); };
  }, []);
  return on;
}
