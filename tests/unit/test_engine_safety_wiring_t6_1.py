"""T6-1 (#1682, audit 6): every safety part of the live engine's build is present in the built object.

Each part is optional in its constructor (`None` means "off, as before"), and the unit tests build each one by hand,
so a refactor of `engine/__main__.build()` / `daily_path()` or of `live_daily.for_engine` that drops one (or passes
`None` on one branch) left every test green. Here the real `build()` runs as `python -m kaibot.engine` would run it
(the repository's config, KAIBOT_MULTIDAY=on, fake keys, no network: the news window and the news poll are off) and
the test asserts the TYPE of each part of the built engine and of its daily path:

- the order fence (`FencedBroker`) around the venue,
- the corporate-action guard (`ca`), the daily-data entry checks (`entry_checks`), the pre-send quote source
  (`quotes`), the trade-halt feed (`halts`) of the daily path,
- the ex-date dividends (`ex_dividends`), the recent corporate actions (`recent_actions`) and the daily store's
  action table (`store_actions`) of the engine.

A subprocess, as `tests/test_m10_book_loop.py` does: `build()` reads the environment and imports the live modules,
none of which may leak into the other tests of this process.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

PROGRAM = r"""
import json
import kaibot.engine.__main__ as main
from kaibot.engine.config import Settings
from kaibot.news import NewsDesk

NewsDesk.load_window = lambda self: 0  # the one network read of build(): the news window
eng = main.build(Settings.from_env())
ld = eng.daily


def kind(x):
    return None if x is None else type(x).__name__


print(json.dumps({
    "broker": kind(eng.broker),
    "daily": kind(ld),
    "ca": kind(getattr(ld, "ca", None)),
    "entry_checks": kind(getattr(ld, "entry_checks", None)),
    "quotes": callable(getattr(ld, "quotes", None)),
    "halts": kind(getattr(ld, "halts", None)),
    "ex_dividends": kind(eng.ex_dividends),
    "recent_actions": kind(eng.recent_actions),
    "store_actions": kind(eng.store_actions),
}))
"""

# what the live process must hold; the names are the classes the build wires today
WANT = {
    "broker": "FencedBroker",
    "daily": "LiveDaily",
    "ca": "CorporateActionGuard",
    "entry_checks": "DailyEntryChecks",
    "quotes": True,
    "halts": "HaltFeed",
    "ex_dividends": "ExDateDividends",
    "recent_actions": "RecentActions",
    "store_actions": "StoreActions",
}


@pytest.fixture(scope="module")
def built(tmp_path_factory) -> dict:
    tmp = tmp_path_factory.mktemp("t6_1")
    env = {"PYTHONPATH": str(ROOT / "src"), "PATH": "/usr/bin:/bin", "HOME": str(tmp), "KAIBOT_MULTIDAY": "on",
           "KAIBOT_DATA_DIR": str(tmp), "KAIBOT_DAILY_DATA": str(tmp),
           "ALPACA_API_KEY": "k", "ALPACA_API_SECRET": "s", "ALPACA_SECRET": "s", "FRED_API_KEY": "f",
           "SUPABASE_URL": "http://127.0.0.1:9", "SUPABASE_SERVICE_KEY": "x",
           "KAIBOT_NEWS_POLL": "off", "KAIBOT_HEADLINE_FEED": "off", "KAIBOT_NO_NETWORK": "1"}
    r = subprocess.run([sys.executable, "-c", PROGRAM], capture_output=True, text=True, timeout=300, env=env,
                       cwd=str(tmp))
    assert r.returncode == 0, r.stderr[-3000:]
    return json.loads(r.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize("part", sorted(WANT))
def test_t6_1_the_live_build_holds_every_safety_part(built, part):
    assert built[part] == WANT[part], (
        f"the live engine's build has {part}={built[part]!r}, not {WANT[part]!r}: a safety part was dropped from "
        "engine/__main__.build()/daily_path() or live_daily.for_engine (T6-1, #1682)")
