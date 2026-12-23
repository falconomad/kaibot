// N2: what the owner does at the Mac after a damaged-journal stop (docs/ops/ledger.md, "The journal"), for both apps.
import { NAME } from "../brand/brand";

export const JOURNAL_STEPS = [
  `An entry in ${NAME}'s local journal failed its check, so the engine stopped and will refuse every start until the file is dealt with. This is not the engine's night: it will not start by itself.`,
  "At the Mac: move the damaged journal file aside, then restore last night's backup, or start a fresh journal from Supabase (\"Taking over\" in docs/ops/ledger.md). Do not edit the file.",
];
