"""Audit 8, D9-2: one stored bar that the vendor withdraws must not stop the decisions for days. The stored bars are
kept, the key is recorded like a lagging one, and what the engine says is the true reason and a cure that works.
The nights are the night job's own (21:15 and 01:45 ET) with its own flag (--incremental)."""

from __future__ import annotations

from datetime import date

import pyarrow.parquet as pq
import pytest
from daily_helpers import load_script
from test_fetch_session_k_1235 import REQS, SYMS, args
from test_one_lagging_key_a8 import NIGHTS, Halted, runs

from kaibot.engine import live_daily as ld
from kaibot.ingest import daily_bars as db


class Withdrawing(Halted):
    """`dropped`: (symbol, session) bars the vendor no longer serves."""

    def __init__(self):
        super().__init__()
        self.dropped: set[tuple[str, date]] = set()

    def get(self, path, params=None):
        out = super().get(path, params)
        if "bars" in out:
            sym, lo = path.split("/")[3], params["start"][:10]
            out["bars"] = [b for b in out["bars"] if b["t"][:10] >= lo
                           and (sym, date.fromisoformat(b["t"][:10])) not in self.dropped]
        return out


@pytest.fixture
def nights(tmp_path):
    fd, root, api = load_script(), tmp_path / "daily", Withdrawing()

    def go(night, which=(0, 1), **kw):
        api.upto = min(night, NIGHTS[-1])
        return [fd.download(args(incremental=True, **kw), api, REQS, root, runs(night)[i]) for i in which]

    assert go(NIGHTS[0], (0,)) == [0]
    return root, api, go


def held(root, key):
    return pq.read_table(db.bars_path(root, key)).column("date").to_pylist()


def why(root, k):
    """What the engine's loader says of session `k`."""
    return ld.StoreLoader(root.parent, root.parent / "u.yaml", mode="today")._missing(k, runs(k)[1])


def test_one_withdrawn_bar_costs_one_repeat_and_no_decision(nights, capsys):
    root, api, go = nights
    api.dropped = {("S07", NIGHTS[0])}
    before = held(root, "S07")
    assert go(NIGHTS[1], (0,)) == [1]
    said = capsys.readouterr().out
    assert "S07 (Alpaca's answer from" in said and "halted" not in said
    text = why(root, NIGHTS[1])
    assert "withdrew a stored bar of S07" in text and "3 hours" in text and len(text) <= 200
    assert go(NIGHTS[1], (1,)) == [0]  # was 1, every night until the weekly full download
    [m] = db.read_complete(root)["missing"]
    assert m["key"] == "S07" and "lacks 1 stored session" in m["reason"] and "halted" not in m["reason"]
    assert held(root, "S07") == before  # nothing dropped, nothing made up
    assert why(root, NIGHTS[1]) is None
    # D10-1 (round 3): known now, it gets its new bars each night, as SPY does, and is no longer without a price
    for night in NIGHTS[2:4]:
        capsys.readouterr()
        assert go(night, (0,)) == [0]
        done = db.read_complete(root)
        assert done["through"] == night.isoformat() and done["missing"] == []
        assert [x["key"] for x in done["kept"]] == ["S07"] and str(NIGHTS[0]) in done["kept"][0]["reason"]
        assert held(root, "S07") == before + [d for d in NIGHTS[1:4] if d <= night]  # the withdrawn bar stays too
        assert "S07" in capsys.readouterr().out


def test_a_known_withdrawn_bar_opens_the_door_for_that_stock_only(nights):
    root, api, go = nights
    api.dropped = {("S07", NIGHTS[0])}
    assert go(NIGHTS[1]) == [1, 0]
    api.dropped.add(("S08", NIGHTS[0]))  # another stock: asked twice, as before
    assert go(NIGHTS[2]) == [1, 0]
    done = db.read_complete(root)
    assert [x["key"] for x in done["missing"]] == ["S08"] and [x["key"] for x in done["kept"]] == ["S07"]


def test_a_known_one_whose_recent_bars_are_all_gone_is_not_joined_to_the_new_ones(nights):
    """QA on #2107: a new listing under an old ticker. Alpaca serves none of the ten stored sessions it is asked for,
    only new bars at another price: they are another company's, so they are not put behind the old company's."""
    root, api, go = nights
    before = held(root, "S07")
    api.dropped = {("S07", d) for d in before}
    assert go(NIGHTS[1]) == [1, 0]
    for night in NIGHTS[2:4]:
        go(night)
        done = db.read_complete(root)
        assert held(root, "S07") == before and done["through"] == night.isoformat()
        assert [x["key"] for x in done["missing"]] == ["S07"] and not done.get("kept")  # no bar of the day: buys wait
    api.dropped = {("S07", d) for d in before[:-1]}  # one common session is enough
    go(NIGHTS[4], (0,))
    assert held(root, "S07") == before + [d for d in NIGHTS[1:5]]


def test_the_repair_by_hand_still_takes_alpacas_history_of_a_known_one(nights):
    root, api, go = nights
    api.dropped = {("S07", NIGHTS[0])}
    assert go(NIGHTS[1]) == [1, 0] and go(NIGHTS[2], (0,)) == [0] and NIGHTS[0] in held(root, "S07")
    go(NIGHTS[2], (1,), refresh=True, allow_shorter=True, symbols="S07", pit_universe=False)
    assert NIGHTS[0] not in held(root, "S07") and NIGHTS[2] in held(root, "S07")


def test_the_weekly_full_download_ends_it_and_says_which_bar_is_gone(nights, capsys):
    root, api, go = nights
    api.dropped = {("S07", NIGHTS[0])}
    assert go(NIGHTS[1]) == [1, 0]
    meta = db.read_meta(db.bars_path(root, "S07"))
    db.write_table(pq.read_table(db.bars_path(root, "S07")), db.bars_path(root, "S07"),
                   {**meta, "full_at": (runs(NIGHTS[2])[0] - db.FULL_EVERY).isoformat()})
    capsys.readouterr()
    assert go(NIGHTS[2], (0,)) == [0]
    assert f"withdrew the stored session(s) {NIGHTS[0]}" in capsys.readouterr().out
    assert db.read_complete(root)["missing"] == [] and NIGHTS[0] not in held(root, "S07")


@pytest.mark.parametrize("n", [1, 3])
def test_the_weekly_full_download_is_taken_also_with_several_withdrawn_bars(nights, n):
    """Second review of #2107: the new bars joined beside three withdrawn ones made the file longer than Alpaca's full
    answer, which was refused for two nights. A bar missing without being known still refuses it."""
    root, api, go = nights
    gone = held(root, "S07")[-n:]
    api.dropped = {("S07", d) for d in gone}
    assert go(NIGHTS[1]) == [1, 0] and go(NIGHTS[2], (0,)) == [0]
    p = db.bars_path(root, "S07")
    db.write_table(pq.read_table(p), p, {**db.read_meta(p),
                                         "full_at": (runs(NIGHTS[3])[0] - db.FULL_EVERY).isoformat()})
    before, known = held(root, "S07"), set(api.dropped)
    api.dropped = known | {("S07", d) for d in before[5:7]}  # cut short in the middle: not the known bars
    assert go(NIGHTS[3], (0,)) == [1] and held(root, "S07") == before
    api.dropped = known
    assert go(NIGHTS[3], (1,)) == [0] and db.read_complete(root)["missing"] == []
    assert held(root, "S07") == [d for d in before if d not in gone] + [NIGHTS[3]]
    assert not db.read_meta(p).get("withdrawn")


def test_an_answer_cut_short_once_heals_at_the_next_run(nights):
    root, api, go = nights
    api.dropped = {("S07", NIGHTS[0])}
    assert go(NIGHTS[1], (0,)) == [1]
    api.dropped = set()
    assert go(NIGHTS[1], (1,)) == [0] and db.read_complete(root)["missing"] == []


def test_many_withdrawn_bars_are_the_vendors_fault_and_never_recorded(nights, capsys):
    root, api, go = nights
    api.dropped = {(s, NIGHTS[0]) for s in SYMS[1:11]}
    assert go(NIGHTS[1]) == [1, 1] and go(NIGHTS[2]) == [1, 1]
    assert db.read_complete(root)["through"] == NIGHTS[0].isoformat()
    assert "Too many to record" in capsys.readouterr().out
    text = why(root, NIGHTS[2])
    assert "10 stocks" in text and "Data team" in text and "--allow-shorter" not in text and len(text) <= 200


def test_five_are_few_and_the_sixth_is_too_many(nights):
    root, api, go = nights
    api.dropped = {(s, NIGHTS[0]) for s in SYMS[1:1 + db.LAG_RECORD_MIN]}
    assert go(NIGHTS[1]) == [1, 0]
    api.dropped.add((SYMS[10], NIGHTS[1]))
    assert go(NIGHTS[2]) == [1, 1]


def test_a_late_vendor_beside_one_withdrawn_bar_is_called_late(nights, capsys):
    root, api, go = nights
    api.dropped = {("S07", NIGHTS[0])}
    api.gone = dict.fromkeys(SYMS[10:20], NIGHTS[0])
    assert go(NIGHTS[1]) == [1, 1]
    assert "the vendor is late" in capsys.readouterr().out and "has not finished" in why(root, NIGHTS[1])


def test_a_known_withdrawn_bar_is_not_blamed_for_a_new_halt(nights):
    root, api, go = nights
    api.dropped = {("S07", NIGHTS[0])}
    assert go(NIGHTS[1]) == [1, 0]
    api.gone["S08"] = NIGHTS[1]
    assert go(NIGHTS[2], (0,)) == [1] and "has not finished" in why(root, NIGHTS[2])
    assert go(NIGHTS[2], (1,)) == [0]


def test_a_key_that_holds_the_session_already_blocks_nothing(nights):
    """The holiday night (Fri 25 Dec) asks every key again for a session the store holds."""
    root, api, go = nights
    assert go(NIGHTS[-1], (0,)) == [0]
    k = NIGHTS[-1]
    cov = db.session_coverage(root, SYMS, k, SYMS, runs(k)[1], (), {"S07": "lacks one"})
    assert cov["complete"] and cov["kept"] == [{"key": "S07", "last": k.isoformat(), "reason": "lacks one"}]
    assert cov["holding"] == cov["live"] and cov["missing"] == []
    many = db.session_coverage(root, SYMS, k, SYMS, runs(k)[1], (), dict.fromkeys(SYMS[1:11], "lacks one"))
    assert not many["complete"] and len(many["withdrawn"]) == 10


def test_the_command_fits_the_kind_of_key():
    cmd = db.accept_command(["AAA", "BBB@2026-11-05", "CCC"])
    assert "--symbols AAA,CCC && " in cmd and cmd.endswith("--allow-shorter --key BBB@2026-11-05")


def test_the_reason_stays_short_with_long_keys(tmp_path):
    k = NIGHTS[1]
    keys = [f"LONG{c}@2026-11-05" for c in "ABCDE"]
    db._write_json(db.lagging_path(tmp_path), {"session": k.isoformat(), "refused": dict.fromkeys(keys, "x"),
                                               "withdrawn": keys, "few": True})
    assert len(db.refused_reason(tmp_path, k)) <= 200
