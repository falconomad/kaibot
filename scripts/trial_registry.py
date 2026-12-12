"""The one trial registry (issue #126, audit F5): count it, or copy it into the database.

python scripts/trial_registry.py count [--data data] [--env .env]
    Configurations tried so far: the number the walk-forward scripts, the trial report and both gates deflate
    by. Without --env only the file is read; with --env the database tables are merged in (a run that is in the
    file and in a table counts once).

python scripts/trial_registry.py push --env ~/Projects/kaibot-secrets/.env [--data data] [--yes]
    Copy the trials that kaibot.trial_registry does not have yet from data/trials.jsonl into it, so an engine
    in a container or in the cloud reads the same registry without a mounted file. Needs migration 0015
    (applied by the stakeholder). Insert only; without --yes it only says how many rows it would add.

python scripts/trial_registry.py mirror [--data data] [--helper-env FILE] [--dry-run]
    #1246 (audit 4 R-7): the same copy as the HELPER (helper.env; KAIBOT_HELPER_ENV_FILE, else
    ~/Projects/kaibot-secrets/helper.env), never the service key, through migration 0068's three functions: send the
    trials the table lacks, then compare the table's trial ids with the file's (sha256 of the sorted ids). Prints one
    JSON object with `status`: match (exit 0), mismatch (exit 1) or unverified (exit 2: no helper.env, 0068 not
    applied, the database not reachable). The research runner runs it after every job. The first run is the
    backfill: every trial of the file goes in.

python scripts/trial_registry.py compare FILE_A FILE_B
    #873 (audit 3 O-8): the two registry files on the Mac (the engine checkout's and the runner's) side by side:
    rows, trials, configurations as counted (decision 21), and the trial ids only one of them has. Exit 0 when they
    hold the same trials, 1 when they differ. Reads only.

python scripts/trial_registry.py union --into FILE_A FILE_B [--yes]
    Append to FILE_A every trial of FILE_B that FILE_A lacks (by trial id), unchanged, under the registry's lock.
    Never rewrites or removes a line. Without --yes it only says how many rows it would add. Afterwards the two
    checkouts read one file (scripts/install_runner.sh links the runner's data/trials.jsonl to the engine's).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from kaibot.evaluation import trials  # noqa: E402


def make_store(env_file: str):
    """The engine's database client from a .env file (the key is read, never printed)."""
    from kaibot.engine.config import DEFAULT_SUPABASE_URL
    from kaibot.engine.store import Store

    env = {}
    for line in Path(env_file).read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            env[k.strip()] = v.split(" #")[0].strip().strip('"').strip("'")
    env = {**env, **os.environ}
    key = env.get("SUPABASE_SERVICE_KEY") or env.get("SUPABASE_SERVICE_ROLE_KEY")
    if not key:
        sys.exit(f"no SUPABASE_SERVICE_KEY in {env_file}")
    return Store(env.get("SUPABASE_URL", DEFAULT_SUPABASE_URL).rstrip("/"), key)


def make_helper(helper_file: str = ""):
    """#1246: the helper's session from the helpers' own env file, or (None, why not). Nothing of the file is
    printed; a helper.env that holds a service key is refused (helper_session.helper_env)."""
    from kaibot.common.helper_session import HelperSession, helper_env
    from kaibot.engine.config import DEFAULT_SUPABASE_URL

    try:
        env = helper_env(helper_file or None)
    except SystemExit as e:
        return None, f"helper.env refused: {str(e)[-160:]}"
    if env is None:
        return None, "no helper.env (docs/ops/helper_role.md)"
    return HelperSession.from_env(env, DEFAULT_SUPABASE_URL), ""


def _mirror(a, f: Path, helper_factory) -> dict:
    rows, unreadable = trials.read_jsonl(f)
    out: dict = {"file": str(f.name), "present": f.is_file(), "unreadable_lines": unreadable}
    session, why = helper_factory(a.helper_env)
    if session is None:
        out |= {"status": "unverified", "why": why}
    else:
        try:
            out |= trials.mirror(session, rows, send=not a.dry_run)
            out["status"] = "match" if out["match"] else "mismatch"
        except Exception as e:  # noqa: BLE001 - 0068 not applied, the helper not listed, no network: said, exit 2
            out |= {"status": "unverified", "why": f"{type(e).__name__}: {str(e)[:160]}"}
    print(json.dumps(out, indent=1))
    if out["status"] != "match":
        raise SystemExit(1 if out["status"] == "mismatch" else 2)
    return out


def main(argv: list[str] | None = None, store_factory=make_store, helper_factory=make_helper) -> dict:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=["count", "push", "mirror", "compare", "union"])
    ap.add_argument("files", nargs="*", help="compare: two registry files; union: the file to copy from")
    ap.add_argument("--into", default="", help="union: the registry file that receives the missing trials")
    ap.add_argument("--data", default=str(ROOT / "data"), help="folder with trials.jsonl")
    ap.add_argument("--env", default="", help=".env with the Supabase service key (count: optional)")
    ap.add_argument("--yes", action="store_true", help="push: really insert the rows")
    ap.add_argument("--helper-env", default="", help="mirror: the helpers' env file (default helper.env)")
    ap.add_argument("--dry-run", action="store_true", help="mirror: compare only, write nothing")
    a = ap.parse_args(argv)
    f = Path(a.data) / "trials.jsonl"
    if a.command in ("compare", "union"):
        return _compare_or_union(a)
    if a.command == "mirror":
        return _mirror(a, f, helper_factory)
    if a.command == "count":
        out = trials.load(store_factory(a.env) if a.env else None, f).summary()
    else:
        if not a.env:
            sys.exit("push needs --env (the database to copy into)")
        rows, unreadable = trials.read_jsonl(f)
        store = store_factory(a.env)
        try:
            have = {r.get("trial_id") for r in trials._select_all(store, trials.TABLE, "id,trial_id")}
        except Exception as e:  # noqa: BLE001
            sys.exit(f"kaibot.{trials.TABLE} cannot be read ({type(e).__name__}): has migration 0015 been applied?")
        new = [r for r in trials.merge(rows) if r["trial_id"] not in have]
        out = {"file": str(f), "trials_in_file": len(trials.merge(rows)), "unreadable_lines": unreadable,
               "already_in_database": len(have), "to_add": len(new), "added": 0}
        if a.yes:
            out["added"] = trials.push(store, rows)
    print(json.dumps(out, indent=1))
    return out


def _side(path: Path) -> dict:
    rows, bad = trials.read_jsonl(path)
    merged = trials.merge(rows)
    return {"file": str(path), "rows": len(rows), "unreadable_lines": bad, "trials": len(merged),
            "configurations": trials.count_configurations(rows, bad), "ids": {r["trial_id"] for r in merged},
            "merged": merged}


def _compare_or_union(a) -> dict:
    if a.command == "compare":
        if len(a.files) != 2:
            sys.exit("compare needs two registry files")
        x, y = (_side(Path(p)) for p in a.files)
    else:
        if not a.into or len(a.files) != 1:
            sys.exit("union needs --into FILE_A and one FILE_B")
        x, y = _side(Path(a.into)), _side(Path(a.files[0]))
    only_x, only_y = sorted(x["ids"] - y["ids"]), sorted(y["ids"] - x["ids"])
    out = {k: {f: v for f, v in side.items() if f not in ("ids", "merged")} for k, side in (("a", x), ("b", y))}
    out |= {"only_in_a": len(only_x), "only_in_b": len(only_y), "only_in_a_sample": only_x[:10],
            "only_in_b_sample": only_y[:10],
            "same": not only_x and not only_y and x["configurations"] == y["configurations"]}
    if a.command == "union":
        missing = set(only_y)
        add = [r for r in y["merged"] if r["trial_id"] in missing]
        out["to_add"], out["added"] = len(add), 0
        if a.yes:
            # verbatim (as FILE_B logged them, with their own trial ids), under the registry's lock; never a rewrite
            out["added"] = trials.copy_rows(a.into, add)
    print(json.dumps(out, indent=1))
    if a.command == "compare" and not out["same"]:
        raise SystemExit(1)
    return out


if __name__ == "__main__":
    main()
