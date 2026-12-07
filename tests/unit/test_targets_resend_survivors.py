"""#546 (weekly mutation testing), target `targets` (engine/targets.py): `_resend`, the check before an orphaned
intent (#775) is sent again under its own client id, and `_orphans`, called directly with fakes. Written for the
survivors of run 47654169044 (6 Dec 2026): 21 of the 25 names its summary shows were in `_resend`, mostly the
reasons it gives and the edges of its comparisons."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from kaibot.broker.protocol import OrderRequest
from kaibot.engine.execution import ExecutionRefused
from kaibot.engine.orders import OrderRecord
from kaibot.engine.targets import Target, _orphans, _resend

NOW = datetime(2026, 8, 3, 19, 53, tzinfo=UTC)
COID = "kb7-trend_momentum-B-20260803-target-1"
T = Target("trend_momentum", "B", 23)


def rec(side="buy", qty=23.0, **kw):
    return OrderRecord(coid=COID, strategy="trend_momentum", symbol="B", side=side, qty=qty, **kw)


class OM:
    def __init__(self, resendable=True, blocked=None, working=(), orphan=lambda r, s: True):
        self._resendable, self._blocked, self._working, self._orphan = resendable, blocked, list(working), orphan
        self.blocked_calls = []

    def resendable(self, r):
        return self._resendable

    def blocked(self, symbol, but=None):
        self.blocked_calls.append((symbol, but))
        return self._blocked

    def working(self, symbol=None, strategy=None):
        return [r for r in self._working if r.symbol == symbol and r.strategy == strategy]

    def orphan(self, r, session):
        return self._orphan(r, session)


class Policy:
    def __init__(self, refuse=None, request=None):
        self.refuse, self.req, self.calls = refuse, request, []

    def request(self, symbol, side, qty, now, coid, *, bid=None, ask=None):
        self.calls.append((symbol, side, qty, now, coid, bid, ask))
        if self.refuse:
            raise ExecutionRefused(self.refuse)
        return self.req or OrderRequest(symbol, side, round(qty, 6), "market", "day", coid)  # whole shares


def resend(diff=23.0, r=None, *, om=None, policy=None, held=None, reconciler=None, stops=None, presend=None,
           quotes=None):
    return _resend(om or OM(), policy or Policy(), T, diff, r or rec(), held or {}, now=NOW, reconciler=reconciler,
                   stops=stops, presend=presend, quotes=quotes)


def test_an_orphan_whose_lookup_has_not_answered_waits():
    assert resend(om=OM(resendable=False)) == (
        "skipped", f"order {COID} is unconfirmed (a restart): waiting for its lookup by client order id")


@pytest.mark.parametrize(("diff", "r"), [(-23.0, rec()), (22.0, rec()), (24.0, rec()), (23.0, rec(qty=22.0))])
def test_an_orphan_the_target_no_longer_wants_as_it_is_waits(diff, r):
    assert resend(diff, r) == (
        "skipped", f"order {COID} is unconfirmed (a restart) and the target moved: waiting for its lookup")


def test_the_same_buy_goes_again_and_a_rounding_error_of_the_shares_is_the_same():
    p = Policy()
    assert resend(23.0 + 1e-10, policy=p, quotes={"B": (99.0, 101.0)}) is None
    assert p.calls == [("B", "buy", pytest.approx(23.0), NOW, COID, 99.0, 101.0)]


def test_the_same_sale_goes_again_when_its_stop_frees_the_shares():
    released = []
    stops = SimpleNamespace(release=lambda key, left: released.append((key, left)) or True)
    assert resend(-23.0, rec(side="sell"), stops=stops, held={("trend_momentum", "B"): 30.0}) is None
    assert released == [(("trend_momentum", "B"), 7.0)]


def test_a_sale_whose_stop_does_not_free_the_shares_is_deferred():
    stops = SimpleNamespace(release=lambda key, left: False)
    assert resend(-23.0, rec(side="sell"), stops=stops) == ("deferred",)
    assert resend(23.0, stops=stops) is None  # a buy never asks the stop


def test_a_block_on_the_symbol_other_than_the_orphan_itself_skips():
    om = OM(blocked="an unresolved order blocks B")
    assert resend(om=om) == ("skipped", "an unresolved order blocks B")
    assert om.blocked_calls == [("B", COID)]  # the orphan's own record never blocks it


def test_the_reconciliation_is_asked_with_the_side_purpose_and_shares():
    asked = []
    rc = SimpleNamespace(allows=lambda sym, side, purpose, qty: asked.append((sym, side, purpose, qty)) or "differs")
    assert resend(-23.0, rec(side="sell"), reconciler=rc) == ("skipped", "differs")
    assert asked == [("B", "sell", "target", 23.0)]
    rc = SimpleNamespace(allows=lambda *a: None)
    assert resend(reconciler=rc) is None


def test_the_presend_gate_withholds_with_the_side():
    seen = []
    gate = lambda t, side, qty: seen.append((t, side, qty)) or "spread too wide"  # noqa: E731
    assert resend(presend=gate) == ("withheld", "buy", "spread too wide")
    assert seen == [(T, "buy", 23.0)]
    assert resend(presend=lambda *a: None) is None


def test_a_request_the_policy_refuses_now_skips_with_its_reason():
    assert resend(policy=Policy(refuse="no quote")) == ("skipped", "no quote")


def test_a_request_with_other_terms_than_the_orphans_waits():
    other = OrderRequest("B", "buy", 23.0, "limit", "day", COID, 101.0)
    assert resend(policy=Policy(request=other)) == (
        "skipped", f"order {COID} is unconfirmed (a restart) and its terms are not today's: waiting for its lookup")


def test_orphans_are_the_sleeves_working_orders_the_manager_calls_orphaned():
    a, b = rec(), rec()
    b.coid = "kb7-trend_momentum-B-20260803-target-2"
    c = OrderRecord(coid="x", strategy="other", symbol="B", side="buy", qty=1.0)
    om = OM(working=[a, b, c], orphan=lambda r, s: r is a and s == "2026-08-03")
    assert _orphans(om, T, "2026-08-03") == [a]
    assert _orphans(om, T, "2026-08-04") == []
