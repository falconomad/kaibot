"""R21-ENGINE-1: a split that reaches the corporate-actions table after its ex-date's evening. The side run played that
evening with the old shares at the new price and never came back to it. The real store, its gate and its loader."""

from __future__ import annotations

from datetime import UTC, date, datetime

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from test_live_daily import _stamped_store
from test_side_runs import Server, custom, side_run
from test_side_runs import _any_time_of_day as _any_time_of_day

from kaibot.engine import live_daily as ld
from kaibot.evaluation import side_runs as sr
from kaibot.ingest.daily_bars import bars_path

I0, NOW = 280, datetime(2030, 1, 1, tzinfo=UTC)


class Store:
    """The fixture store with one stock split on `ex` in its bars; `list_it` puts the split in the table."""

    def __init__(self, root, sym=None, ex=None, ratio=2.0):
        def edit(s, df):
            if s == sym:
                after = (df["date"] >= ex).to_numpy()
                for c in ("o", "h", "l", "c"):
                    df.loc[after, c] = df.loc[after, c] / ratio
                df["v"] = df["v"].astype(float)
                df.loc[after, "v"] = df.loc[after, "v"] * ratio
            return df

        root.mkdir()
        self.root, self.sym, self.ex, self.ratio = root, sym, ex, ratio
        self.uni, self.data = _stamped_store(root, edit=edit)
        self.load = ld.StoreLoader(root, self.uni, mode="today")

    def list_it(self):
        f = self.root / "daily" / "corporate_actions.parquet"
        t = pq.read_table(f)
        d = t.to_pandas()
        row = {**dict.fromkeys(d.columns), "key": self.sym, "symbol": self.sym, "type": "forward_split"
               if self.ratio > 1 else "reverse_split", "ex_date": self.ex, "ratio": self.ratio, "rate": np.nan}
        row = {k: v for k, v in row.items() if k in d.columns}
        pq.write_table(pa.Table.from_pandas(pd.concat([d, pd.DataFrame([row])]), schema=t.schema,
                                            preserve_index=False), f)

    def spoil(self, day):
        """The bar of `day` with its high under its low: the gate leaves the stock out for it (`ohlc_order`)."""
        f = bars_path(self.root / "daily", self.sym)
        t = pq.read_table(f)
        d = t.to_pandas()
        at = (pd.to_datetime(d["date"]).dt.date == pd.Timestamp(day).date()).to_numpy()
        assert at.sum() == 1
        d.loc[at, "h"] = d.loc[at, "l"] * 0.9
        pq.write_table(pa.Table.from_pandas(d, schema=t.schema, preserve_index=False), f)

    def evening(self, srv, i):
        return sr.evening(srv, through=self.data.day(i), loader=self.load, hold=lambda *a, **k: None, now=NOW,
                          log=lambda s: None)


@pytest.fixture(scope="module")
def plain(tmp_path_factory):
    """(the store without a split, a stock held for some sessions, the session after that)."""
    s = Store(tmp_path_factory.mktemp("plain") / "s")
    srv, i = Server(side_run(s.data, I0)), I0
    while True:
        with pytest.MonkeyPatch.context() as mp:  # `_any_time_of_day` comes after a module's fixture
            mp.setattr(sr, "around_close", lambda now: False)
            s.evening(srv, i)
        old = [p for p in srv.runs[1]["state"]["positions"] if date.fromisoformat(p["entry"]) < s.data.day(i)]
        i += 1
        if old:
            return s, old[0]["symbol"], i


def played(srv, rid=1):
    return [d["day"]["session"] for d in srv.days.get(rid, [])]


@pytest.mark.parametrize("ratio", [2.0, 10.0, 0.1])
@pytest.mark.parametrize("late", [1, 3])
def test_a_split_listed_some_evenings_late_is_waited_for_and_played_in_order(plain, tmp_path, ratio, late):
    p, sym, x = plain
    a, b = (Store(tmp_path / n, sym, p.data.day(x), ratio) for n in "ab")
    a.list_it()  # listed in time: what the late one must come to
    ref, srv = Server(custom(p.data, I0, stop_loss_pct=15)), Server(custom(p.data, I0, stop_loss_pct=15))
    for i in range(I0, x + late):
        a.evening(ref, i)
        out = b.evening(srv, i)
        if i >= x:
            assert out["failed"] == [] and list(out["waiting"]) == [1] and out["played"] == 0
            assert sym in srv.notes[1] and "no split is listed yet" in srv.notes[1] and len(srv.notes[1]) <= 300
            assert srv.runs[1]["last_session"] == str(p.data.day(x - 1))
    b.list_it()
    srv.notes.clear()
    a.evening(ref, x + late)
    out = b.evening(srv, x + late)
    assert out["waiting"] == {} and out["played"] == late + 1 and srv.notes == {}
    assert srv.days == ref.days and srv.runs[1]["state"] == ref.runs[1]["state"]
    assert [r["kind"] for d in srv.days[1] for r in d["ledger"] if r["symbol"] == sym].count("split") == 1


def test_an_older_bad_bar_of_the_stock_does_not_hide_the_split(plain, tmp_path):
    """Round 22, remark 1: the gate gave one reason for a stock, the bad bar's, and the run played that evening with the
    old shares at the new price."""
    p, sym, x = plain
    s, srv = Store(tmp_path / "s", sym, p.data.day(x)), Server(side_run(p.data, I0))
    for i in range(I0, x):
        s.evening(srv, i)
    s.spoil(p.data.day(x - 3))
    out = s.evening(srv, x)
    assert out["played"] == 0 and list(out["waiting"]) == [1] and "no split is listed yet" in srv.notes[1]
    why = s.load(p.data.day(x), NOW).dropped[sym]
    assert why.startswith(f"{sym} {p.data.day(x)} split_not_applied:") and "ohlc_order" in why


def test_a_split_never_listed_is_waited_for_as_long_as_the_gate_does_and_then_said(plain, tmp_path):
    p, sym, x = plain
    s, srv = Store(tmp_path / "s", sym, p.data.day(x)), Server(side_run(p.data, I0))
    for i in range(I0, x + 5):
        s.evening(srv, i)
    assert played(srv)[-1] == str(p.data.day(x - 1))
    out = s.evening(srv, x + 5)
    assert out["played"] == 6 and out["waiting"] == {} and out["failed"] == []
    assert sym in srv.notes[1] and str(p.data.day(x)) in srv.notes[1] and "real price change" in srv.notes[1]
    srv.notes.clear()  # 0108 clears the note at every recorded session
    s.evening(srv, x + 6)
    assert srv.runs[1]["state"]["unlisted"] and "real price change" in srv.notes[1]  # as the figures, it stays


def test_one_run_waits_the_others_play_and_a_long_gap_does_not_wait_at_all(plain, tmp_path):
    p, sym, x = plain
    s = Store(tmp_path / "s", sym, p.data.day(x))
    srv = Server(side_run(p.data, I0), custom(p.data, x - 1) | {"id": 2})  # run 2 holds nothing yet
    late = Server(side_run(p.data, I0))
    for i in range(I0, x + 2):
        s.evening(srv, i)
        if i < x:
            s.evening(late, i)
    assert played(srv)[-1] == str(p.data.day(x - 1)) and played(srv, 2)[-1] == str(p.data.day(x + 1))
    assert s.evening(late, x + 7)["played"] == 8  # the Mac was off: the gate's sessions are over


@pytest.mark.parametrize("ratio", [2.0, 0.1])
def test_a_stock_about_to_be_bought_is_left_out_that_evening_and_said(plain, tmp_path, ratio):
    """Its size was worked out at the old price: a tenfold price bought ten times the money. The main run would not
    buy it either (`ingest/entry_checks`)."""
    p, *_ = plain
    srv, i = Server(side_run(p.data, I0)), I0
    while not (srv.runs[1]["state"] or {}).get("positions"):
        p.evening(srv, i)
        i += 1
    x = i - 1  # the session that bought
    bought = [r["symbol"] for r in srv.days[1][-1]["ledger"] if r["side"] == "buy"]
    s, srv = Store(tmp_path / "s", bought[0], p.data.day(x), ratio), Server(side_run(p.data, I0))
    for i in range(I0, x + 1):
        out = s.evening(srv, i)
    got = [r["symbol"] for r in srv.days[1][-1]["ledger"] if r["side"] == "buy"]
    assert out["waiting"] == {} and bought[0] not in got and set(got) >= set(bought[1:])
    assert srv.days[1][-1]["day"]["cash"] >= 0
    assert bought[0] in srv.notes[1] and "not bought" in srv.notes[1]
    s.evening(srv, x + 1)  # nor carried to the next session
    assert bought[0] not in [r["symbol"] for r in srv.days[1][-1]["ledger"]]


def test_a_step_that_shows_up_only_after_its_session_was_played_is_said_and_not_waited_for(plain, tmp_path):
    """A run of before this fix, or bars corrected later: that session is recorded and never played again."""
    p, sym, x = plain
    s, srv = Store(tmp_path / "s", sym, p.data.day(x)), Server(side_run(p.data, I0))
    for i in range(I0, x + 1):
        p.evening(srv, i)
    assert s.evening(srv, x + 1)["played"] == 1 and sym in srv.notes[1] and "real price change" in srv.notes[1]
