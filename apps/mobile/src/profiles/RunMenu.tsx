// The run switcher's sheet. STUB: frontend B builds it (the web's profiles/RunMenu.tsx); the header already opens it.
import type { Run } from "@kaibot/shared/types";
import { Row, Rows } from "../ui/Row";
import { Sheet } from "../ui/Sheet";
import { Icon } from "../ui/Icon";

export interface RunMenuProps { open: boolean; onClose: () => void; run: Run; runs: Run[]; pickRun?: (id: number) => void; todayPnl: number | null }
export function RunMenu({ open, onClose, run, runs, pickRun }: RunMenuProps) {
  return (
    <Sheet open={open} onClose={onClose} title="Runs">
      <Rows label="Runs">{runs.filter((r) => r.kind === "paper").map((r) => (
        <Row key={r.id} title={r.label ?? `Run ${r.id}`} end={r.id === run.id ? <Icon d="check" /> : undefined} onPress={() => { pickRun?.(r.id); onClose(); }} />))}</Rows>
    </Sheet>
  );
}
