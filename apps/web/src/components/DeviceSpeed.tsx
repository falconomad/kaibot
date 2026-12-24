// P7-19 (#1678): Settings > This device: how fast the app starts on this device, from its own last starts (lib/vitals).
import { CardHead } from "./Tiles";
import { readStarts, speedLines } from "../lib/vitals";

export function DeviceSpeed() {
  const lines = speedLines(readStarts());
  return (
    <section className="card ti-card tn-blue" aria-labelledby="speed-h">
      <CardHead icon="clock" id="speed-h">Speed on this device</CardHead>
      {lines ? lines.map((l, i) => <p key={l} className={i ? undefined : "muted"} style={{ margin: i === lines.length - 1 ? 0 : undefined }}>{l}</p>)
        : <p className="muted" style={{ margin: 0 }}>Measured from the next start of the app on this device. Nothing is sent anywhere.</p>}
    </section>
  );
}
