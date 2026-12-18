"""Audit 6, from the tests team (#1682's "better" option, T6-13 and T6-8 of #1688).

- `python -m kaibot.engine --check` says "safety parts: all on" from the BUILT object, or names each part that is
  off (`engine/__main__.safety_parts`, `safety_line`). An off fence is a FAILED line.
- `fence_orders` used to do nothing, silently, when the engine's broker was not a `FencedBroker`; now a broker of
  this package that is not fenced stops the start (TypeError); a simulator or a test double is warned about.
- T6-8: the book end's "cancel every working order" (`book_risk` step 3, `LiveDaily.close_book`) had no test with a
  working order at that moment: see `tests/test_a6_t6_8_book_end_cancel.py`."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from kaibot.broker.alpaca import AlpacaPaper
from kaibot.broker.sim import SimBroker
from kaibot.engine import __main__ as engine_main
from kaibot.engine.fence import FencedBroker


def _eng(broker=None, daily=None, **kw):
    base = dict(broker=broker if broker is not None else FencedBroker(AlpacaPaper("k", "s")), daily=daily,
                ex_dividends=object(), recent_actions=object(), store_actions=object())
    base.update(kw)
    return SimpleNamespace(**base)


def _daily(**kw):
    base = dict(ca=object(), entry_checks=object(), quotes=lambda syms: {}, halts=object())
    base.update(kw)
    return SimpleNamespace(**base)


def test_t6_1_safety_parts_all_on():
    parts = engine_main.safety_parts(_eng(daily=_daily()))
    assert parts and all(parts.values())
    assert engine_main.safety_line(parts) == "safety parts: all on"


@pytest.mark.parametrize("part", ["ca", "entry_checks", "quotes", "halts"])
def test_t6_1_a_daily_part_that_is_off_is_named(part):
    parts = engine_main.safety_parts(_eng(daily=_daily(**{part: None})))
    assert parts[part] is False
    line = engine_main.safety_line(parts)
    assert line.startswith("safety parts: OFF") and part in line


@pytest.mark.parametrize("part", ["ex_dividends", "recent_actions", "store_actions"])
def test_t6_1_an_engine_part_that_is_off_is_named(part):
    line = engine_main.safety_line(engine_main.safety_parts(_eng(daily=_daily(), **{part: None})))
    assert line.startswith("safety parts: OFF") and part in line


def test_t6_1_an_unfenced_broker_is_named():
    line = engine_main.safety_line(engine_main.safety_parts(_eng(broker=AlpacaPaper("k", "s"), daily=_daily())))
    assert "OFF" in line and "fence" in line


def test_t6_1_without_the_daily_path_only_the_fence_counts():
    parts = engine_main.safety_parts(_eng(daily=None, recent_actions=None, store_actions=None))
    assert parts == {"fence": True}
    assert engine_main.safety_line(parts) == "safety parts: all on"


def test_t6_1_check_prints_the_safety_line():
    import inspect

    src = inspect.getsource(engine_main.main)
    assert "safety_line(" in src and "safety_parts(eng)" in src


def test_t6_13_fence_orders_refuses_an_unfenced_paper_broker():
    with pytest.raises(TypeError, match="fence"):
        engine_main.fence_orders(SimpleNamespace(broker=AlpacaPaper("k", "s")), lease=object())


def test_t6_13_fence_orders_sets_the_lease_of_a_fenced_broker():
    b = FencedBroker(AlpacaPaper("k", "s"))
    lease = object()
    engine_main.fence_orders(SimpleNamespace(broker=b), lease)
    assert b.lease is lease


def test_t6_13_fence_orders_warns_for_the_simulator_and_test_doubles(caplog):
    class Double:
        pass

    for b in (SimBroker.__new__(SimBroker), Double()):
        engine_main.fence_orders(SimpleNamespace(broker=b), lease=object())  # no raise
    assert "not fenced" in caplog.text
