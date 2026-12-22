// Themes in the Rule area (owner, 14 Dec 2026). One or more themes from the config (`themes`; data/themes.json when
// the server sends none) are shown as tiles; the chosen themes' stocks are listed and run through the same ticker
// check as any list (kb_check_ticker, then the checker on Vercel; RuleListPick.useListCheck). "Save as a list" keeps
// only the accepted tickers as one of the owner's lists ("Theme: Semiconductors"), never overwriting a list of the
// same name. A theme is only a starting point: it picks which stocks a rule may buy, and nothing trades from it.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState, type Dispatch, type SetStateAction } from "react";
import { useRunCtx } from "./Shell";
import { ListCheck, useListCheck } from "./RuleListPick";
import { TileStack } from "./TileStack";
import { api } from "../lib/api";
import type { Themes } from "../lib/config";
import { LIST_MIN } from "../lib/rules";
import { dateWord } from "../lib/fmt";
import { freeName, themeBlocker, themeListName, themeUnion } from "../lib/themelists";
import { isMissingFunction, rpcErrorText, type SavedList } from "../lib/tickers";
import themesJson from "../data/themes.json";
import sectorFile from "../data/sector_lists.json";
import { SECTOR_NAME_PREFIX, isSectorKey, pickHint, readySectors, sectorMeta, withSectors, type SectorFile } from "../lib/sectorlists";

// C7-7 (#1615): the S&P 500's sectors as ready lists, beside the themes (a theme alone is too small for a rule)
// those that fit a list first; the larger ones after, with the reason
const SECTORS = readySectors(sectorFile as SectorFile).sort((a, b) => Number(b.fits) - Number(a.fits));

/** The themes the server's config names, else the ones shipped with the dashboard. */
export function useThemes(): Themes {
  const ctx = useRunCtx() as ReturnType<typeof useRunCtx> | undefined;
  const run = ctx?.run;
  const paper = run?.kind === "paper";
  const q = useQuery({ queryKey: ["config", run?.id], queryFn: () => api.getConfig(run!.id), enabled: paper && !!run, staleTime: 60_000,
    retry: false, refetchOnWindowFocus: false });
  const got = q.data?.themes;
  return got && typeof got === "object" && Object.keys(got).length ? got : (themesJson as Themes);
}

type Save = { kind: "idle" } | { kind: "saving" } | { kind: "error"; text: string };

/** Pick themes, see their stocks checked, save them as a list. `onSaved` gets the saved list's name.
 *  `picked` lets a parent keep the chosen themes when this unmounts: the rule builder on a phone shows one field at a
 *  time, and a window crossing 760 px swaps its layout; without it the picks were lost and the save went disabled. */
export function ThemeLists({ onSaved, idPrefix = "th", picked }: {
  onSaved: (name: string) => void; idPrefix?: string; picked?: [string[], Dispatch<SetStateAction<string[]>>];
}) {
  const plain = useThemes();
  const themes = useMemo(() => withSectors(plain, SECTORS), [plain]);
  const qc = useQueryClient();
  const own = useState<string[]>([]);
  const [keys, setKeys] = picked ?? own;
  const [save, setSave] = useState<Save>({ kind: "idle" });
  const symbols = useMemo(() => themeUnion(themes, keys), [themes, keys]);
  const labels = keys.map((k) => themes[k]?.label ?? k);
  // one sector alone (or sectors only) is "Sector: Utilities"; anything with a theme keeps the theme name
  const name = keys.length && keys.every(isSectorKey) ? themeListName(labels).replace(/^Theme: /, SECTOR_NAME_PREFIX) : themeListName(labels);
  // the check runs on a list that is not saved yet; its "name" is only the label the check reads out
  const pseudo: SavedList | null = useMemo(() => (symbols.length ? { name: name || "these themes", updated_at: symbols.join(","), symbols: symbols.map((symbol) => ({ symbol, status: "unchecked" as const })) } : null),
    [name, symbols]);
  const check = useListCheck(pseudo);
  const blocker = themeBlocker(keys, symbols)
    ?? (check.info?.checking ? "Waiting for the ticker check…" : null)
    ?? (check.info && check.info.accepted === 0 ? "No ticker of these themes passed the check." : null);

  async function saveIt() {
    if (blocker || !check.info) return;
    setSave({ kind: "saving" });
    try {
      const lists = await qc.fetchQuery({ queryKey: ["tickerLists"], queryFn: api.tickerLists, staleTime: 0 }).catch(() => null);
      const nm = freeName(name, (lists?.lists ?? []).map((l) => l.name));
      const ok = check.items.filter((i) => i.state === "accepted").map((i) => i.symbol);
      await api.saveTickerList(nm, ok);
      await Promise.all([qc.invalidateQueries({ queryKey: ["tickerLists"] }), qc.invalidateQueries({ queryKey: ["rules"] })]);
      setSave({ kind: "idle" });
      setKeys([]);
      onSaved(nm);
    } catch (e) {
      setSave({ kind: "error", text: isMissingFunction(e) ? "Saved lists need a database update that isn't applied yet." : rpcErrorText(e) });
    }
  }

  const refused = check.info?.refused.length ?? 0;
  return (
    <div className="themes-pick">
      <p className="rules-label themes-h" id={`${idPrefix}-sec-h`}>Sectors of the S&amp;P 500 <span className="muted">· ready lists, stocks as of {dateWord((sectorFile as SectorFile).as_of)}</span></p>
      <div className="rules-tiles" role="group" aria-labelledby={`${idPrefix}-sec-h`}>
        {SECTORS.map((s) => {
          const on = keys.includes(s.key);
          return (
            <button key={s.key} type="button" className="rules-tile" aria-pressed={on} id={`${idPrefix}-${s.key.replace(":", "-")}`} disabled={!s.fits}
              onClick={() => { setSave({ kind: "idle" }); setKeys((xs) => (on ? xs.filter((x) => x !== s.key) : [...xs, s.key])); }}>
              <span className="rules-tile-in">
                <span className="rules-tile-top"><b>{s.label}</b><span className={`rules-mark${on ? " on" : ""}`} aria-hidden="true">{on ? "✓" : ""}</span></span>
                <span className="muted rules-tile-meta">{sectorMeta(s, LIST_MIN)}</span>
              </span>
            </button>
          );
        })}
      </div>
      <p className="rules-label themes-h" id={`${idPrefix}-th-h`}>Themes <span className="muted">· small groups to combine</span></p>
      <div className="rules-tiles" role="group" aria-labelledby={`${idPrefix}-th-h`}>
        {Object.entries(plain).map(([k, t]) => {
          const on = keys.includes(k);
          return (
            <button key={k} type="button" className="rules-tile" aria-pressed={on} id={`${idPrefix}-${k}`}
              onClick={() => { setSave({ kind: "idle" }); setKeys((xs) => (on ? xs.filter((x) => x !== k) : [...xs, k])); }}>
              <span className="rules-tile-in">
                <span className="rules-tile-top"><b>{t.label}</b><span className={`rules-mark${on ? " on" : ""}`} aria-hidden="true">{on ? "✓" : ""}</span></span>
                <TileStack symbols={t.symbols} />
                <span className="muted rules-tile-meta">{t.symbols.length} stocks</span>
              </span>
            </button>
          );
        })}
      </div>
      {keys.length > 0 && check.info && <>
        <p className="rules-label">Stocks in {name}</p>
        <ListCheck items={check.items} info={check.info} retry={check.retry} editLink={false} />
      </>}
      <div className="themes-save">
        <button type="button" className={blocker ? undefined : "primary"} disabled={!!blocker || save.kind === "saving"} onClick={() => void saveIt()}>
          {save.kind === "saving" ? "Saving…" : "Save as a list"}
        </button>
        <span className={save.kind === "error" ? "loss" : "muted"} role={save.kind === "error" ? "alert" : "status"}>
          {save.kind === "error" ? save.text
            : blocker && keys.length ? blocker
            : keys.length ? `Saves ${check.info?.accepted ?? 0} checked stocks as “${name}”${refused ? `; ${refused} refused ${refused === 1 ? "is" : "are"} left out` : ""}. You can edit it later like any list.`
            : pickHint(plain, LIST_MIN)}
        </span>
      </div>
    </div>
  );
}
