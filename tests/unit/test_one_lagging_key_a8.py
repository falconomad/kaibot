"""Audit 8, D8-4: one stock without the session's bar (halted, or just delisted) must not fail both runs of the night
and raise "prices missed their deadline". The nights here are the night job's own: 21:15 and 01:45 ET
(install_service.sh), 41 live keys."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta

import pytest
from daily_helpers import load_script
from test_fetch_session_k_1235 import DAYS, REQS, SYMS, K, Vendor, args

from kaibot.engine import live_daily as ld
from kaibot.ingest import daily_bars as db
from kaibot.ingest.alpaca_history import ET
from kaibot.ingest.entry_checks import data_deadline

NIGHTS = DAYS[-6:]


def runs(night: date) -> list[datetime]:
    first = datetime.combine(night, time(21, 15), ET)
    return [first.astimezone(UTC), (first + timedelta(hours=4, minutes=30)).astimezone(UTC)]


class Halted(Vendor):
    """`gone`: symbol -> its last session (delisted or halted after it); `upto`: the newest session there is."""

    def __init__(self):
        super().__init__()
        self.gone: dict[str, date] = {}
        self.upto = K

    def get(self, path, params=None):
        out = super().get(path, params)
        if "bars" in out:
            last = min(self.upto, self.gone.get(path.split("/")[3], self.upto))
            out["bars"] = [b for b in out["bars"] if b["t"][:10] <= last.isoformat()]
        return out


@pytest.fixture
def nights(tmp_path):
    fd, root, api = load_script(), tmp_path / "daily", Halted()

    def go(night, which=(0, 1)):
        api.upto = night
        return [fd.download(args(), api, REQS, root, runs(night)[i]) for i in which]

    assert go(NIGHTS[0], (0,)) == [0]
    return root, api, go


def test_a_company_that_ends_costs_one_repeat_on_its_first_night_and_none_after(nights, capsys):
    root, api, go = nights
    api.gone["S07"] = NIGHTS[0]
    assert go(NIGHTS[1]) == [1, 0]  # was [1, 1], and the third ask at the deadline
    assert runs(NIGHTS[1])[1] < data_deadline(NIGHTS[1])
    for night in NIGHTS[2:]:
        capsys.readouterr()
        assert go(night, (0,)) == [0]
        done = db.read_complete(root)
        assert done["through"] == night.isoformat() and done["live"] - done["holding"] == 1
        [m] = done["missing"]  # never silent: the marker, the log and the decision's record name it
        assert m["key"] == "S07" and m["last"] == NIGHTS[0].isoformat() and "halted or late" in m["reason"]
        assert ld.fetch_note(done)["missing"] == ["S07"]
        out = capsys.readouterr().out
        assert "S07" in out.split("recorded without it:")[1]


def test_a_stock_that_trades_again_and_then_lags_is_new_again(nights):
    root, api, go = nights
    api.gone["S07"] = NIGHTS[0]
    assert go(NIGHTS[1]) == [1, 0]
    api.gone["S07"] = NIGHTS[2]
    assert go(NIGHTS[2], (0,)) == [0] and db.read_complete(root)["missing"] == []
    assert go(NIGHTS[3], (0,)) == [1]  # its last bar moved: not the same halt


def test_a_new_halt_beside_a_known_one_still_waits_for_its_second_ask(nights):
    root, api, go = nights
    api.gone["S07"] = NIGHTS[0]
    assert go(NIGHTS[1]) == [1, 0]
    api.gone["S08"] = NIGHTS[1]
    assert go(NIGHTS[2]) == [1, 0]
    assert {m["key"] for m in db.read_complete(root)["missing"]} == {"S07", "S08"}


def test_asks_close_together_are_not_the_second_run(nights):
    root, api, go = nights
    api.gone["S07"] = NIGHTS[0]
    api.upto = NIGHTS[1]
    fd, at = load_script(), runs(NIGHTS[1])[0]
    assert [fd.download(args(), api, REQS, root, at + timedelta(minutes=m)) for m in (0, 10, 20)] == [1, 1, 0]


def test_a_vendor_late_for_the_market_is_never_recorded_however_long(nights):
    root, api, go = nights
    api.gone = dict.fromkeys(SYMS[1:11], NIGHTS[0])
    assert go(NIGHTS[1]) == [1, 1]
    assert db.read_complete(root)["through"] == NIGHTS[0].isoformat()


