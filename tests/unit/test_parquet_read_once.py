"""Engine audit A4 (stage D): one load of the daily view reads each Parquet file once, and one set of entry checks
keeps one `DailyStore`. Both only skip a second read of the SAME file: a file changed on disk is read again."""

from __future__ import annotations

import os
from collections import Counter
from datetime import timedelta

import numpy as np
import pandas as pd
import pytest
import test_live_daily as T
from test_entry_checks import _bars, _walk, _write_actions, _write_bars

from kaibot.engine import bar_doubts as bd
from kaibot.engine import live_daily as ld
from kaibot.ingest import daily_store as ds
from kaibot.ingest import entry_checks as ec
from kaibot.ingest.daily_bars import actions_path, bars_path


@pytest.fixture
def reads(monkeypatch):
    """How often each Parquet file's rows were read."""
    n, real = Counter(), ds.pq.read_table

    def read_table(path, *a, **kw):
        n[os.path.basename(os.path.dirname(path)) + "/" + os.path.basename(path)] += 1
        return real(path, *a, **kw)

    monkeypatch.setattr(ds.pq, "read_table", read_table)
    return n


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "daily"
    _write_bars(r, "SPY", _bars(_walk(seed=9)))
    _write_bars(r, "AAA", _bars(_walk(seed=2)))
    _write_bars(r, "BBB", _bars(_walk(seed=3)))
    _write_actions(r, [["AAA", "cash_dividend", _bars(_walk(seed=2))["date"].iloc[-3]]])
    return r


def _same_stamp(p, write):
    """Replace a file as the fetch does (a new file moved over it), with the old one's modification time."""
    st = p.stat()
    tmp = p.with_suffix(".tmp")
    os.replace(p, tmp)  # kept, so the new file cannot get the old one's inode
    write()
    os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))


def test_within_a_load_a_file_is_read_once_and_the_answers_are_the_same(root, reads):
    s = ds.DailyStore(root)
    want = [s.bars("AAA", bound=False), s.bars("AAA"), s.actions(), s.actions("AAA")]
    want_panel = s.panel(["AAA", "SPY"])
    reads.clear()
    with ds.read_once():
        with ds.read_once():  # a load inside a load shares it
            got = [ds.DailyStore(root).bars("AAA", bound=False), s.bars("AAA"), s.actions(), s.actions("AAA")]
        panel = ds.DailyStore(root).panel(["AAA", "SPY"])
    for a, b in zip(want, got, strict=True):
        pd.testing.assert_frame_equal(a, b, check_exact=True)
    for f in ds.FIELDS:
        np.testing.assert_array_equal(getattr(want_panel, f), getattr(panel, f))
    assert max(reads.values()) == 1 and reads["bars/symbol=AAA.parquet"] == 1
    s.bars("AAA")
    s.bars("AAA")
    assert reads["bars/symbol=AAA.parquet"] == 3, "nothing is kept once the load is over"


def test_a_file_changed_during_the_load_is_read_again(root):
    s, p = ds.DailyStore(root), bars_path(root, "AAA")
    new = _bars(_walk(seed=2) * 2)
    with ds.read_once():
        old = s.bars("AAA")["c"].iloc[-1]
        _write_bars(root, "AAA", new)
        assert s.bars("AAA")["c"].iloc[-1] == new["c"].iloc[-1] != old
        _same_stamp(p, lambda: _write_bars(root, "AAA", _bars(_walk(seed=2) * 3)))
        assert s.bars("AAA")["c"].iloc[-1] == pytest.approx(old * 3)
        p.unlink()
        with pytest.raises(FileNotFoundError):
            s.bars("AAA")


def test_a_callers_change_to_its_frame_never_reaches_the_next_reader(root):
    s = ds.DailyStore(root)
    with ds.read_once():
        a = s.bars("AAA", bound=False)
        want = a["c"].tolist()
        a.loc[:, "c"] = 1.0
        assert s.bars("AAA", bound=False)["c"].tolist() == want


def test_columns_the_first_read_did_not_ask_for_are_read_from_the_file(root):
    s = ds.DailyStore(root)
    with ds.read_once():
        s.panel(["AAA"])  # date and prices only
        assert "available_ts" in s.bars("AAA")


def test_the_live_view_reads_each_file_once_and_a_later_load_sees_the_new_file(tmp_path, reads):
    uni, d = T._stamped_store(tmp_path)
    day = d.day(len(d.dates) - 1)
    late = T._at(day, T.time(23, 0)) + timedelta(days=1)
    loader = ld.StoreLoader(tmp_path, uni, mode="today")
    reads.clear()
    first = loader(day, late)
    # these two are also read once by the "is the session in?" check, before the load
    assert reads.pop("bars/symbol=SPY.parquet") == reads.pop("daily/corporate_actions.parquet") == 2
    assert reads and max(reads.values()) == 1, reads.most_common(3)
    sym = first.symbols[int(first.stocks[0])]
    p = bars_path(tmp_path / "daily", sym)
    t = ds.pq.read_table(p)
    c = t.column("c").to_pylist()
    c[-1] = c[-1] * 1.001
    t = t.set_column(t.schema.get_field_index("c"), "c", ds.pa.array(c, ds.pa.float64()))
    ds.pq.write_table(t.replace_schema_metadata(t.schema.metadata), p)
    again = loader(day, late)
    assert again.raw_c[-1, again.col(sym)] == c[-1] != first.raw_c[-1, first.col(sym)]


def test_a_view_that_fails_leaves_nothing_behind(root, monkeypatch):
    def boom(*a, **kw):
        raise ValueError("stop")

    monkeypatch.setattr(ds.DailyStore, "panel", boom)
    with pytest.raises(ValueError, match="stop"), ds.read_once():
        ds.DailyStore(root).bars("AAA")
        ds.DailyStore(root).panel(["AAA"])
    assert ds._ONCE.get() is None


# ---------------------------------------------------------------- one store in the entry checks


@pytest.fixture
def stores(monkeypatch):
    """Every `DailyStore` made."""
    made, real = [], ds.DailyStore.__init__

    def init(self, root):
        made.append(root)
        real(self, root)

    monkeypatch.setattr(ds.DailyStore, "__init__", init)
    return made


def _answers(chk, names=("AAA", "BBB")):
    return [(chk.stock_findings(s), chk.stock_blocks(s)) for s in names]


@pytest.mark.parametrize("cls", [ec.DailyEntryChecks, bd.BuyChecks])
def test_the_entry_checks_keep_one_store_with_the_answers_of_fresh_ones(root, stores, cls):
    on = frozenset({"daily_bar_stale", "split_not_applied"})
    shared = cls(root, on)
    first = _answers(shared)
    assert len(stores) == 1
    assert first == [a for s in ("AAA", "BBB") for a in _answers(cls(root, on), (s,))]
    assert "_store" not in repr(shared) and cls(root, on) == cls(root, on)


def test_the_kept_store_reads_a_changed_bars_or_actions_file_again(root):
    c = _walk(seed=2)
    c[-20:] *= 0.5
    chk = ec.DailyEntryChecks(root, frozenset({"split_not_applied"}))
    codes = lambda: [b.code for b in chk.stock_blocks("AAA")]  # noqa: E731
    assert codes() == []
    _write_bars(root, "AAA", _bars(c))
    assert codes() == ["split_not_applied"]
    _write_actions(root, [["AAA", "forward_split", _bars(c)["date"].iloc[-20]]])
    assert codes() == []
    actions_path(root).unlink()
    assert codes() == ["split_not_applied"]


def test_the_kept_store_never_uses_an_old_actions_table_even_with_the_old_modification_time(root):
    """The split decides what is a volume jump (`_volume_flag`), through the store's own cache of the table."""
    b = _bars(_walk(seed=2))
    b.loc[len(b) - 1, "v"] = 1e6 * 60  # above the bound, unless a 2-for-1 split that day doubled the shares
    _write_bars(root, "AAA", b)
    chk = bd.BuyChecks(root, frozenset())
    assert np.isnan(chk._bars("AAA")["v"].iloc[-1])
    _same_stamp(actions_path(root), lambda: _write_actions(root, [["AAA", "forward_split", b["date"].iloc[-1]]]))
    assert chk._bars("AAA")["v"].iloc[-1] == 6e7
