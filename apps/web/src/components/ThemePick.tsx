// Themes in the Rule area (owner, 14 Dec 2026). One or more themes from the config (`themes`; data/themes.json when
// the server sends none) are shown as tiles; the chosen themes' stocks are listed and run through the same ticker
// check as any list (kb_check_ticker, then the checker on Vercel; lib/hooks/useLists). "Save as a list" keeps
// only the accepted tickers as one of the owner's lists ("Theme: Semiconductors"), never overwriting a list of the
// same name. A theme is only a starting point: it picks which stocks a rule may buy, and nothing trades from it.
import { useQuery } from "@tanstack/react-query";
import { Suspense, lazy, useState, type Dispatch, type SetStateAction } from "react";
import { useRunCtx } from "./Shell";
import { ListCheck } from "./RuleListPick";
import { TileStack } from "./TileStack";
import { GroupBody } from "./GroupCard";
import { groupLook } from "../lib/hues";
import { api } from "../lib/api";
import type { Themes } from "../lib/config";
import { LIST_MIN } from "../lib/rules";
import { dateWord } from "../lib/fmt";
import { MAX_TICKERS } from "../lib/tickers";
import { SECTORS, SECTORS_AS_OF, themesOf } from "../lib/hooks/useLists";
import { useThemePick } from "../lib/webLists";
import { useWhileOpen } from "../profiles/useStart";
import { isSectorKey, pickHint, sectorMeta, type ReadySector } from "../lib/sectorlists";

const ThemePreview = lazy(() => import("./ThemePreview"));
/** The themes the server's config names, else the ones shipped with the dashboard. */
export function useThemes(): Themes {
  const ctx = useRunCtx() as ReturnType<typeof useRunCtx> | undefined;
  const run = ctx?.run;
  const paper = run?.kind === "paper";
  const q = useQuery({ queryKey: ["config", run?.id], queryFn: () => api.getConfig(run!.id), enabled: paper && !!run, staleTime: 60_000,
    retry: false, refetchOnWindowFocus: false });
  return themesOf(q.data?.themes);
}

/** Pick themes, see their stocks checked, save them as a list. `onSaved` gets the saved list's name.
 *  `picked` lets a parent keep the chosen themes when this unmounts: the rule builder on a phone shows one field at a
 *  time, and a window crossing 760 px swaps its layout; without it the picks were lost and the save went disabled. */
/** `preview` (Rules › Lists): a tap opens the group's stocks in a sheet, and "Add to my pick" is there; without it (the rule
 *  builder) a tap picks the group and fans its tiles out. */
export function ThemeLists({ onSaved, idPrefix = "th", picked, preview = false }: {
  onSaved: (name: string) => void; idPrefix?: string; preview?: boolean; picked?: [string[], Dispatch<SetStateAction<string[]>>];
}) {
  const plain = useThemes();
  const { keys, groups, toggle, symbols, name, check, blocker, save, saveIt, refused } = useThemePick(plain, useWhileOpen(onSaved), picked);
  const [at, setAt] = useState<number | null>(null);
  const [seen, setSeen] = useState(false); // the sheet's chunk is asked for at the first tap, then kept
  const card = (g: ReadySector) => {
    const on = keys.includes(g.key), look = groupLook(g.key, g.symbols), sector = isSectorKey(g.key);
    const meta = sector ? sectorMeta(g, LIST_MIN) : `${g.symbols.length} stocks`;
    const id = `${idPrefix}-${g.key.replace(":", "-")}`;
    return preview ? (
      <button key={g.key} type="button" id={id} className={`gc ${look.hue}${on ? " picked" : ""}`} aria-haspopup="dialog"
        onClick={() => { setSeen(true); setAt(groups.indexOf(g)); }}>
        <GroupBody name={g.label} icon={look.icon} symbols={g.symbols} meta={g.fits ? `${g.symbols.length} stocks` : `${g.symbols.length} stocks · over ${MAX_TICKERS}`} on={on} narrow />
        <span className="sr-only">{on ? ", picked" : ""}. See its stocks</span>
      </button>
    ) : (
      <button key={g.key} type="button" id={id} className={`gc ${look.hue}`} aria-pressed={on} disabled={!g.fits} onClick={() => toggle(g.key)}>
        <GroupBody name={g.label} icon={look.icon} symbols={g.symbols} meta={meta} on={on} open={on} />
      </button>
    );
  };
  const grid = `gc-grid${preview ? " narrow" : ""}`;
  return (
    <div className="themes-pick">
      <p className="rules-label themes-h" id={`${idPrefix}-th-h`}>Themes <span className="muted">· small groups to combine</span></p>
      <div className={grid} role="group" aria-labelledby={`${idPrefix}-th-h`}>{groups.filter((g) => !isSectorKey(g.key)).map(card)}</div>
      <p className="rules-label themes-h" id={`${idPrefix}-sec-h`}>Sectors of the S&amp;P 500 <span className="muted">· ready lists, stocks as of {dateWord(SECTORS_AS_OF)}</span></p>
      <div className={grid} role="group" aria-labelledby={`${idPrefix}-sec-h`}>{SECTORS.map(card)}</div>
      {keys.length > 0 && check.info && (
        <details className="themes-stocks" open={refused > 0 || undefined}>
          <summary>Stocks in {name}</summary>
          <ListCheck items={check.items} info={check.info} retry={check.retry} editLink={false} />
        </details>
      )}
      <div className={`themes-save${keys.length ? " on" : ""}`}>
        {keys.length > 0 && <TileStack symbols={symbols} />}
        <span className={save.kind === "error" ? "loss" : "muted"} role={save.kind === "error" ? "alert" : "status"}>
          {save.kind === "error" ? save.text
            : blocker && keys.length ? blocker
            : keys.length ? `Saves ${check.info?.accepted ?? 0} checked stocks as “${name}”${refused ? `; ${refused} refused ${refused === 1 ? "is" : "are"} left out` : ""}.`
            : pickHint(plain, LIST_MIN)}
        </span>
        <button type="button" className={blocker ? undefined : "primary"} disabled={!!blocker || save.kind === "saving"} onClick={() => void saveIt()}>
          {save.kind === "saving" ? "Saving…" : "Save as a list"}
        </button>
      </div>
      {seen && <Suspense fallback={null}><ThemePreview groups={groups} at={at} move={setAt} picked={keys} toggle={toggle} onClose={() => setAt(null)} /></Suspense>}
    </div>
  );
}
