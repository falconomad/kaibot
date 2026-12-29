"""R1-ENGINE-3 (audit loop, Dec 2026): with the minute bars down, the minute's equity counted the broker's price and the
provisional close the last bar, however old: the day closed 193 dollars above its last minute, on a day with a daily
stop. The close now takes the price the last minutes counted."""

from __future__ import annotations

import pytest
from test_brief_daily_stop_stale_bars import _big, _halts


def test_the_close_takes_the_brokers_price_when_the_bars_are_dead(tmp_path, monkeypatch):
    a, f = _big(tmp_path, monkeypatch)
    a.eng.daily_loss_cap = lambda: 1.0
    f.freeze()
    f.broker = 1 - 0.02 / (200 * f._close("B") / a.eng.day.start_equity)
    a.ticks(a.open1, 40, 389)
    eq = a.eng.equity_now()[0]
    a.ticks(a.open1, 389, 390)
    a.after_close(a.open1)
    d = a.store.tables["ledger_day"][-1]
    assert len(_halts(a)) == 1 and d["close_equity"] == pytest.approx(eq, abs=50)
    assert d["close_equity"] < d["start_equity"] * 0.99


def test_without_a_fresh_price_the_close_is_marked_as_before(tmp_path, monkeypatch):
    a, f = _big(tmp_path, monkeypatch)
    f.freeze()
    f.broker, f.bar = None, 1.01
    a.ticks(a.open1, 40, 390)
    a.after_close(a.open1)
    (p,) = [r for r in a.store.tables["ledger_position"] if r["symbol"] == "B" and r["qty"]][-1:]
    assert p["priced"] and p["mark"] == pytest.approx(f.last_close("B"), abs=0.01)


@pytest.mark.parametrize("bar", [1.0, 1.02])
def test_with_live_bars_the_close_is_the_last_bar(tmp_path, monkeypatch, bar):
    a, f = _big(tmp_path, monkeypatch)
    f.bar, f.broker = bar, 0.9
    a.ticks(a.open1, 40, 390)
    a.after_close(a.open1)
    (p,) = [r for r in a.store.tables["ledger_position"] if r["symbol"] == "B" and r["qty"]][-1:]
    assert p["mark"] == pytest.approx(f.last_close("B"), abs=0.01)
