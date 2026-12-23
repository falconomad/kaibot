// #1255 (audit 4, O-6): how far main is ahead of the release the engine runs, on Safety › Technical details.
// The engine's heartbeat says what runs (`code_sha`, "rel-20261211-1@66ace2fe", or a bare sha on a hand start). The count
// comes from GitHub's public REST API for the public repository, asked from the browser with no token (none exists here):
//   GET /repos/falconomad/kaibot/compare/main...<sha>?per_page=1  -> behind_by: how many commits main has that <sha> lacks
// (asked this way round, the answer carries no file list: about 27 kB, where main...<sha> reversed is over 1 MB), and
//   GET /repos/falconomad/kaibot/tags?per_page=10               -> the newest release tag ("rel-YYYYMMDD-n").
// Both answers are kept for 30 minutes in localStorage per running sha, so a page that is opened often asks GitHub at
// most twice in half an hour (its free limit is 60 requests an hour per address). Anything that fails says "not known".
// The repository is renamed from the first name to the second (docs/ops/one_kaibo_folder.md): the other is asked when one gives nothing.
import { REPO_NAMES } from "../brand/brand";
export const REPO_APIS = REPO_NAMES.map((n) => `https://api.github.com/repos/falconomad/${n}`);
export const KEEP_MS = 30 * 60_000;
const KEY = "kb-release-behind";

export interface Running { label: string | null; sha: string | null }
/** "rel-20261211-1@66ace2fe" -> { label: "rel-20261211-1", sha: "66ace2fe" }; a bare sha has no label. */
export function parseRunning(code: string | null | undefined): Running | null {
  const s = (code ?? "").trim();
  if (!s) return null;
  const at = s.lastIndexOf("@");
  const label = at > 0 ? s.slice(0, at) : /^rel-/.test(s) ? s : null;
  const tail = at > 0 ? s.slice(at + 1) : s;
  const sha = /^[0-9a-f]{7,40}$/i.test(tail) ? tail.toLowerCase() : null;
  return label || sha ? { label, sha } : null;
}

export interface Behind { behind: number | null; newest: string | null; at: number }

/** The newest "rel-YYYYMMDD-n" among tag names (by date, then number), or null. */
export function newestRelease(names: readonly string[]): string | null {
  const key = (n: string) => { const m = /^rel-(\d{8})-(\d+)$/.exec(n); return m ? Number(m[1]) * 1000 + Number(m[2]) : null; };
  let best: string | null = null, bestK = -1;
  for (const n of names) { const k = key(n); if (k !== null && k > bestK) { best = n; bestK = k; } }
  return best;
}

type Store = Pick<Storage, "getItem" | "setItem">;
const store = (): Store | undefined => { try { return globalThis.localStorage; } catch { return undefined; } };

/** Main's lead over `ref` (a sha or a tag) and the newest release, from the cache when it is under 30 minutes old. */
export async function releaseBehind(ref: string, now = Date.now(), f: typeof fetch = fetch, s: Store | undefined = store()): Promise<Behind> {
  try {
    const c = JSON.parse(s?.getItem(KEY) ?? "null") as (Behind & { ref: string }) | null;
    if (c && c.ref === ref && now - c.at < KEEP_MS && now >= c.at) return { behind: c.behind, newest: c.newest, at: c.at };
  } catch { /* a broken cache is asked again */ }
  const get = async (path: string) => {
    let status = 0;
    for (const api of REPO_APIS) {
      const r = await f(`${api}${path}`, { headers: { Accept: "application/vnd.github+json" }, credentials: "omit", referrerPolicy: "no-referrer" }).catch(() => null);
      if (r?.ok) return r.json() as Promise<unknown>;
      status = r?.status ?? 0;
      if (status === 403 || status === 429) break; // the hourly limit: a second question costs one more
    }
    throw new Error(`GitHub answered ${status}`);
  };
  const [cmp, tags] = await Promise.allSettled([get(`/compare/main...${encodeURIComponent(ref)}?per_page=1`), get("/tags?per_page=10")]);
  const n = cmp.status === "fulfilled" ? (cmp.value as { behind_by?: unknown })?.behind_by : null;
  const behind = typeof n === "number" && Number.isInteger(n) && n >= 0 ? n : null;
  const names = tags.status === "fulfilled" && Array.isArray(tags.value)
    ? tags.value.map((t) => (t as { name?: unknown })?.name).filter((x): x is string => typeof x === "string") : [];
  const out: Behind = { behind, newest: newestRelease(names), at: now };
  if (behind === null && out.newest === null) throw new Error("GitHub gave no answer");
  try { s?.setItem(KEY, JSON.stringify({ ...out, ref })); } catch { /* full or private storage: not kept */ }
  return out;
}

/** The line on Safety: "Main is 38 commits ahead of rel-20261211-1, the release the engine runs." */
export function behindText(run: Running, b: Behind | null | undefined): string {
  const name = run.label ?? (run.sha ? `code ${run.sha.slice(0, 8)}` : "the running code");
  if (!b || b.behind === null) return `How far main is ahead of ${name} is not known right now (GitHub did not answer).`;
  if (b.behind === 0) return `The engine runs ${name}, which is everything on main.`;
  return `Main is ${b.behind} commit${b.behind === 1 ? "" : "s"} ahead of ${name}, the ${run.label ? "release" : "code"} the engine runs.`;
}

/** Why main waits: the release path (docs/ops; audit 4, O-6). Said once, under the line, only when main is ahead. */
export const WHY_BEHIND = "Changes reach the engine only in a release: it needs a green soak and fuzz run first and is "
  + "installed outside market hours, so main is usually a day or two ahead.";
