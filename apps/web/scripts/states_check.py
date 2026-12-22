"""Browser checks of the audit 4 states (M-3, M-4, M-5 and later). Dev-only, like mobile_check.py, and on its mock.

Each state is one module in scripts/states/ with a `NAME` and a `run(browser, dist, fails)`; this runner imports every
one of them (a new state is a new file, so two PRs never edit the same lines). Every request to the placeholder Supabase
URL is answered by the mock (or refused, for the offline states): no production data, account or key is used.

    cd apps/web && npm run check:states            # builds against the placeholder project, then runs every state
    python scripts/states_check.py --dist dist [--only m3_signin_link]
"""
from __future__ import annotations

import argparse
import importlib
import pathlib
import sys

from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def modules(only: str | None) -> list:
    names = sorted(p.stem for p in (HERE / "states").glob("*.py") if not p.stem.startswith("_"))
    if only:
        names = [n for n in names if n in only.split(",")]
    return [importlib.import_module(f"states.{n}") for n in names]


def main(a) -> int:
    import mobile_check as mc  # the mock, the context with a fixed clock, the page-error watch

    dist = pathlib.Path(a.dist).resolve()
    fails: list[str] = []
    mods = modules(a.only)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for m in mods:
            before = len(fails)
            try:
                m.run(browser, dist, fails)
            except Exception as e:  # a state that breaks off is a failure, and the states after it still run
                fails.append(f"{m.NAME}: broke off: {type(e).__name__}: {str(e).splitlines()[0] if str(e) else ''}")
                for ctx in list(browser.contexts):
                    ctx.close()
            print(f"{m.NAME}: {'PASS' if len(fails) == before else 'FAIL'}", flush=True)
        browser.close()
    for e in dict.fromkeys(mc.PAGE_ERRORS):
        fails.append(f"a page threw: {e}")
    print("\n".join("FAIL " + f for f in fails) or f"PASS: {len(mods)} state(s)")
    return 1 if fails else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dist", required=True)
    ap.add_argument("--only", help="comma-separated module names in scripts/states/")
    sys.exit(main(ap.parse_args()))
