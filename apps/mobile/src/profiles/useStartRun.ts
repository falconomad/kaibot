// The start of a run on a phone's page: once it is answered the page opens Home, and until then its button stays off
// (startview.ts). A page that stays alive underneath may start another run when the owner is back on it (R21-APP-3).
import { openPage } from "@/openPage";
import { useFocusEffect } from "expo-router";
import { useCallback, useEffect, useRef } from "react";
import { useProfileStart } from "@kaibot/shared/profiles/useStart";
import { useWhenShown } from "../ui/platform";

export function useStartRun() {
  const home = useWhenShown(() => openPage("/")), s = useProfileStart(home), start = useRef(s.start), left = useRef(false);
  useEffect(() => { start.current = s.start; });
  // not as it is left (it is in sight while the next page slides in), nor for an answer that came meanwhile: that one opens Home first
  useFocusEffect(useCallback(() => { if (left.current) start.current.reset(); left.current = false; return () => { left.current = start.current.isSuccess; }; }, []));
  return { s, home };
}
