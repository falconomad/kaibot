// The device's connection, for the offline state and for react-query (no fetch while offline; a refetch when back).
import NetInfo from "@react-native-community/netinfo";
import { onlineManager } from "@tanstack/react-query";
import { useEffect, useState } from "react";

export function wireOnline(): () => void {
  return NetInfo.addEventListener((s) => onlineManager.setOnline(s.isConnected !== false));
}
export function useOnline(): boolean {
  const [on, setOn] = useState(onlineManager.isOnline());
  useEffect(() => onlineManager.subscribe(setOn), []);
  return on;
}
