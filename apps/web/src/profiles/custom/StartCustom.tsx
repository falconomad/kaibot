// Start a saved Custom profile (the wizard's last step lands here, on the profile's page): agent A's StartFooter with the
// pot, Side run or Main run and the start-over warning. Nothing is saved again and nothing waits for the past-price test.
import { useNavigate } from "react-router-dom";
import { StartFooter } from "../StartFooter";
import { useProfileStart } from "../useStart";
import { startNote } from "./wizardwords";

export function StartCustom({ id, version, dirty, rule }: { id: number; version: number; dirty: boolean; /** the saved version's rule */ rule?: string | null }) {
  const nav = useNavigate();
  const s = useProfileStart(() => nav("/"));
  return (
    <section className="card cp-start" aria-labelledby="cp-start-h">
      <h2 id="cp-start-h">Start it on paper</h2>
      <StartFooter s={s} intent={{ kind: "custom", settings: {}, profileId: id }}
        note={startNote(version, dirty)} rule={rule} />
    </section>
  );
}
