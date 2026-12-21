// P7-7 (#1638): the frame index.html is painted with (boot/frame.ts, written in by the build). It is read from the page
// before React's first render, and drawn again as it was, so that render puts back exactly what is on screen (and the
// frame's code is not in the first load). Shown while the gate waits for the session and the ownership check. Without a
// frame in the page (the dev server's tests), the centred skeleton as before.
import { Skeleton } from "./Skeleton";

const root = typeof document !== "undefined" ? document.getElementById("root") : null;
/** The frame's markup as the page had it, read once when this module loads (before React renders into #root). */
export const BOOT_HTML = root?.querySelector(".boot-frame") ? root.innerHTML : "";

export function BootFrame() {
  if (!BOOT_HTML) return <Skeleton variant="center" />;
  return <div className="boot-host" dangerouslySetInnerHTML={{ __html: BOOT_HTML }} />;
}
