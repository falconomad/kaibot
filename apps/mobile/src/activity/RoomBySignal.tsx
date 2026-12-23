import { useQuery } from "@tanstack/react-query";
import { router } from "expo-router";
import { View } from "react-native";
import { Transcript } from "../trade/Transcript";
import { Button } from "../ui/Button";
import { ErrorState } from "../ui/States";
import { T } from "../ui/Text";
import { api } from "../webapi";

/** The agent room of a setup that was never traded (the web's RoomBySignal, kb_room). */
export function RoomBySignal({ signalId, close }: { signalId: number; close: () => void }) {
  const q = useQuery({ queryKey: ["room", signalId], queryFn: () => api.room(signalId) });
  if (q.isPending) return <T tone="text2">Loading the transcript…</T>;
  if (q.isError) return <ErrorState compact what="The transcript" error={q.error} retry={() => void q.refetch()} />;
  const d = q.data;
  if (!d) return <T tone="text2">No room session for this setup.</T>;
  return (
    <View>
      {d.trade && <Button kind="link" go label="Open the trade" onPress={() => { close(); router.push(`/positions/${d.trade!.id}`); }} />}
      <Transcript s={d.session} trade={d.trade} />
    </View>
  );
}
