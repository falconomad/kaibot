// The device's connection, for the offline state and for react-query (no fetch while offline; a refetch when back).
import NetInfo from "@react-native-community/netinfo";
import { focusManager, onlineManager } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { AppState } from "react-native";

export function wireOnline(): () => void {
  return NetInfo.addEventListener((s) => onlineManager.setOnline(s.isConnected !== false));
}
/** Back in the app, what is on screen and old is asked for again, as a browser does when its tab is shown; in the background
 *  nothing is polled. A look at the notifications ("inactive") is not leaving. */
export function wireFocus(): () => void {
  focusManager.setFocused(AppState.currentState !== "background");
  const s = AppState.addEventListener("change", (x) => { if (x !== "inactive") focusManager.setFocused(x === "active"); });
  return () => s.remove();
}
export function useOnline(): boolean {
  const [on, setOn] = useState(onlineManager.isOnline());
  useEffect(() => onlineManager.subscribe(setOn), []);
  return on;
}
