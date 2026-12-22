"""QA-Ops on #1935 (M38 B3, #1907): paper is proven through the broker's wrappers, and proven again at the send.

1. `broker_is_paper` judges the broker behind the known wrappers (the lease's fence, the fault layer): the simulator
   behind either is paper, the paper adapter behind the fence is paper, and anything else behind them is not, whatever
   the wrapper itself says. Only a wrapper that declares `wraps_broker` on its class is opened, a bounded number of
   times; an attribute an adapter merely happens to have is never followed.
2. The pre-send load: a book on the relaxed ceilings with a broker that is not provably paper withholds every buy of
   the pass (one `multi_day_error`, step `presend_paper`, per session); sales still go. Before, the only guard was how
   the builder had been built. A book on the hard ceilings is not asked."""

from __future__ import annotations

import pytest
from test_presend_gate import POL, Quoted, _first_plan, _orders_on, data  # noqa: F401  (the module's fixture)

from kaibot.broker.faulty import FaultyBroker
from kaibot.broker.sim import SimBroker
from kaibot.engine import live_daily as ld
from kaibot.engine import profile_limits
from kaibot.engine.config import PAPER_TRADING_URL
from kaibot.engine.daily import momentum_limits
from kaibot.engine.fence import FencedBroker
from kaibot.engine.profile_limits import broker_is_paper
from kaibot.risk.gate import CUSTOM_PAPER_CEILINGS
from kaibot.strategies.momentum import VERSIONS

OTHER = "https://broker.example.invalid"


class _Adapter:
    def __init__(self, base):
        self.base = base


def _sim() -> SimBroker:
    s = SimBroker.__new__(SimBroker)
    s.name = "sim"
    return s


def test_the_simulator_is_paper_through_the_fence_and_the_fault_layer():
    sim = _sim()
    assert broker_is_paper(sim)
    assert broker_is_paper(FencedBroker(sim))
    assert broker_is_paper(FaultyBroker(sim, 1))
    assert broker_is_paper(FencedBroker(FaultyBroker(sim, 1)))


def test_the_adapter_behind_the_fence_is_judged_by_its_own_url():
    assert broker_is_paper(FencedBroker(_Adapter(PAPER_TRADING_URL)))
    for inner in (_Adapter(OTHER), _Adapter(None), object(), None):
        assert not broker_is_paper(FencedBroker(inner))


def test_what_a_wrapper_says_itself_does_not_count():
    f = FencedBroker(_Adapter(OTHER))
    f.base = PAPER_TRADING_URL
    assert not broker_is_paper(f)


@pytest.mark.parametrize("attr", ["inner", "sim", "wraps_broker"])
def test_an_attribute_an_adapter_happens_to_have_is_not_followed(attr):
    a = _Adapter(OTHER)
    setattr(a, attr, "sim" if attr == "wraps_broker" else _sim())
    a.sim = _sim()
    assert not broker_is_paper(a) and not broker_is_paper(FencedBroker(a))


def test_a_loop_of_wrappers_ends_and_is_not_paper():
    f = FencedBroker(None)
    f.inner = f
    assert not broker_is_paper(f)


# ------------------------------------------------------------------ at the send


def _relaxed(s):
    return ld.live_builder(s, momentum_limits(s, POL, 100.0), CUSTOM_PAPER_CEILINGS)


def _not_paper(monkeypatch):
    monkeypatch.setattr(profile_limits, "broker_is_paper", lambda b: False)


def test_a_relaxed_book_buys_nothing_on_a_broker_that_is_not_proven_paper(data, tmp_path, monkeypatch):  # noqa: F811
    (tmp_path / "dry").mkdir()
    s, day, buys, _ = _first_plan(data, tmp_path)
    assert buys
    _not_paper(monkeypatch)
    h = Quoted(data, s, _relaxed(s), tmp_path)
    h.run()
    assert not [o for o in h.broker.orders.values() if o["side"] == "buy"]
    held = [b for *_, b in h.journal.entries(kinds=("md_withheld",)) if b["session"] == str(day)]
    assert held and all("paper" in b["why"] for b in held)
    ev = [b for k, b in h.events if k == "multi_day_error" and b.get("step") == "presend_paper"]
    assert len([b for b in ev if b["session"] == str(day)]) == 1  # once per session, not per tick


def test_a_relaxed_book_on_the_simulator_sends_its_buys(data, tmp_path):  # noqa: F811
    (tmp_path / "dry").mkdir()
    s, day, buys, _ = _first_plan(data, tmp_path)
    h = Quoted(data, s, _relaxed(s), tmp_path)
    h.run()
    assert [o for o in _orders_on(h, day) if o["side"] == "buy"]
    assert not [b for k, b in h.events if k == "multi_day_error" and b.get("step") == "presend_paper"]


def test_a_book_on_the_hard_ceilings_is_not_asked(data, tmp_path, monkeypatch):  # noqa: F811
    (tmp_path / "dry").mkdir()
    s, day, buys, _ = _first_plan(data, tmp_path)
    _not_paper(monkeypatch)
    h = Quoted(data, VERSIONS["trend_momentum"], ld.live_builder(s, momentum_limits(s, POL, 100.0)), tmp_path)
    h.run()
    assert [o for o in _orders_on(h, day) if o["side"] == "buy"]
