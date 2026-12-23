"""#2029 (audit 8, D8-7): the revisions of a download that stops early (an HTTP error, the engine's 45-minute kill) are
judged by the hold too. The bars fetched before the stop are already replaced, so the next run sees no difference."""

from __future__ import annotations

import json
import random

import pytest
from test_revision_settling import NIGHTS, NOW, SYMS, K, back, settle
from test_revision_settling import store as store

from kaibot.common.http import HttpError
from kaibot.ingest import daily_bars as db
from kaibot.ingest import data_alarms as da


class Killed(BaseException):
    """The process dies here (SIGKILL): no code of the run follows."""


@pytest.fixture
def night(store, monkeypatch):
    """`night(n, stop, err)`: the job of NIGHTS[n], broken off with `err` when it asks for the symbol `stop`."""
    root, api, run = store
    real = api.get

    def go(n, stop=None, err=None):
        def get(path, params=None):
            if stop and f"/{stop}/bars" in path:
                raise err
            return real(path, params)

        monkeypatch.setattr(api, "get", get)
        return run(n, incremental=True)

    return root, api, go


def stop_night(night, n, stop, err):
    try:
        return night(n, stop, err)[0]
    except Killed:
        return "killed"


@pytest.mark.parametrize("err,first", [(HttpError(500, "x"), da.HOLD_EXIT), (Killed(), "killed")])
def test_a_mass_price_revision_before_the_stop_holds(night, err, first):
    root, api, go = night
    settle(api, NIGHTS[1], random.Random(1))
    api.scale(SYMS[1:41], back(NIGHTS[1], 1), c=1.05)  # 40 closes, all before the stop
    assert stop_night(go, 1, SYMS[45], err) == first
    assert go(1)[0] == da.HOLD_EXIT
    hold = da.active_hold(root)
    assert hold["values"] == 40 and hold["key_count"] == 40
    assert db.read_complete(root)["through"] == NIGHTS[0].isoformat()
    # confirmed: the next run marks the store, nothing is counted twice
    assert da.confirm_hold(root, NOW + (NIGHTS[1] - K)) is not None
    assert go(1)[0] == 0 and db.read_complete(root)["through"] == NIGHTS[1].isoformat()


def test_a_revision_split_over_the_stop_is_counted_once_as_a_whole(night):
    root, api, go = night
    api.scale(SYMS[1:31], back(NIGHTS[1], 1), c=1.05)
    assert stop_night(go, 1, SYMS[16], HttpError(500, "x")) == 1  # 15 so far: under the limit
    assert da.active_hold(root) is None
    assert go(1)[0] == da.HOLD_EXIT and da.active_hold(root)["values"] == 30


def test_ordinary_nights_with_a_stop_each_never_hold(night):
    root, api, go = night
    rng = random.Random(1526)
    for n in range(1, len(NIGHTS)):
        settle(api, NIGHTS[n], rng)
        api.scale([SYMS[n]], back(NIGHTS[n], 1), o=1 - 0.01 / 658.72)
        assert stop_night(go, n, SYMS[30], HttpError(500, "x")) == 1
        rc, rep = go(n)
        assert rc == 0 and rep["counted"] == 1 and rep["routine"] > 100 and da.active_hold(root) is None
        assert not db.pending_path(root).exists()  # judged: the next night starts from zero


def test_an_unreadable_count_holds(night):
    root, _, go = night
    db.pending_path(root).write_text("{half")
    assert go(1)[0] == da.HOLD_EXIT and "unreadable" in da.active_hold(root)["keys"][0]


def test_confirming_accepts_what_a_killed_run_left(night, tmp_path):
    from daily_helpers import load_script

    root, api, go = night
    api.scale(SYMS[1:41], back(NIGHTS[1], 1), c=1.05)
    assert stop_night(go, 1, SYMS[45], Killed()) == "killed"
    assert sum(v for v, _ in json.loads(db.pending_path(root).read_text()).values()) == 40
    da.hold_on_alarm(root, {"verdict": "ALARM", "values": 99, "keys": ["AAA"]}, NOW)
    assert load_script().main(["--data", str(tmp_path), "--confirm-revisions"], now=NOW) == 0
    assert go(1)[0] == 0


