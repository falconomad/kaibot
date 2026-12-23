// The web's lib/visible for a phone (webResolver.js puts it in its place): is the app on screen? The price stream and
// other work that only draws stop while it is not.
import { useSyncExternalStore } from "react";
import { AppState } from "react-native";

const subscribe = (on: () => void) => { const s = AppState.addEventListener("change", on); return () => s.remove(); };
export const useVisible = (): boolean => useSyncExternalStore(subscribe, () => AppState.currentState !== "background");
