"""#1595 (audit 6, area R, P3): R6-8, R6-9, R6-10, R6-11, R6-12. Written before the fixes.

R6-8: `gate.evaluate` sized a SELL like a buy: $100 held (1 share), a sale at 100 was approved for 199 shares.
R6-9: SimBroker shortcuts: `close_position` ignored a network cut, the script and `calls`; a buy with no price skipped
      the cash check; `trading_blocked` / `account_blocked` were only reported, never enforced.
R6-10: the Alpaca adapter let a non-JSON 2xx body (`JSONDecodeError`) and a raw `OSError` out as non-`BrokerError`.
R6-11: `close_position`'s DELETE was retried; after a lost answer the retry's 404 read as "nothing held".
R6-12: `profiles.py` read `allow_overnight: "false"` as True, `max_gross_pct: true` as 1.0, and a missing book key
       as the dataclass default.
"""

from __future__ import annotations

import http.client
import io
import json
import urllib.error

import pandas as pd
import pytest
import yaml
from test_sim_broker import DAY, NEXT, buy, et, flat, run, venue

from kaibot.broker import BrokerError, OrderRequest, alpaca
from kaibot.risk.gate import Proposal, RiskPolicy, Side, Snapshot, evaluate


# ---------------------------------------------------------------- R6-8: a sale is never sized above the shares held
def _snap(**kw):
    base = dict(equity=100_000, day_start_equity=100_000, open_positions=1, symbol_exposure=100.0, open_risk=0,
                quote_age_s=5, kill_switch=False, reconciled=True, market_open=True)
    base.update(kw)
    return Snapshot(**base)


POL = RiskPolicy(risk_per_trade_pct=0.5, max_position_pct=10, max_open_risk_pct=2, max_daily_loss_pct=1.5,
                 max_positions=8)


def test_r6_8_a_sale_is_never_approved_for_more_shares_than_are_held():
    v = evaluate(Proposal("X", Side.SELL, 100.0, 101.0), _snap(), POL)
    assert v.qty <= 1, f"a sale of a $100 holding at $100 was sized at {v.qty} shares (a short of {v.qty - 1})"


def test_r6_8_a_sale_of_nothing_held_is_refused():
    v = evaluate(Proposal("X", Side.SELL, 100.0, 101.0), _snap(symbol_exposure=0.0), POL)
    assert not v.approved and v.qty == 0


def test_r6_8_a_buy_is_sized_as_before():
    v = evaluate(Proposal("KTOS", Side.BUY, 61.20, 58.40), _snap(open_positions=0, symbol_exposure=0), POL)
    assert v.approved and v.qty == 163 and v.binding == "position_cap"


# ---------------------------------------------------------------- R6-10: every adapter failure is a BrokerError
class _Clock:
    def __init__(self):
        self.t = 1000.0

    def monotonic(self):
        return self.t

    def sleep(self, s):
        self.t += s


class _Budget:
    def __init__(self):
        self.clock, self.waited = _Clock(), 0.0

    def reserve(self, latest=None):
        return self.clock.monotonic()

    def acquire(self):
        return self.clock.monotonic()

    def backoff(self, s):
        self.clock.sleep(s)


class _Answer:
    def __init__(self, raw: bytes):
        self.raw = raw

    def read(self):
        return self.raw

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return None


def _http(answers):
    """An adapter whose opener plays `answers` in turn (bytes: a 2xx body; an exception: raised); it records the
    method of each request it got."""
    b = _Budget()
    h = alpaca._Http("k", "s", source="alpaca_trading", budget=b, timeout_s=6.0, deadline_s=20.0)
    seen = []

    def opener(req, timeout=None):
        seen.append(req.get_method())
        a = answers[min(len(seen), len(answers)) - 1]
        b.clock.sleep(1.0)
        if isinstance(a, BaseException):
            raise a
        return _Answer(a)

    h._open = opener
    return h, seen


@pytest.mark.parametrize("answer", [b"<html>captive portal</html>", ConnectionResetError("reset by peer"),
                                    http.client.IncompleteRead(b"{\"id\":")],
                         ids=["non-json-2xx", "oserror", "incomplete-read"])
def test_r6_10_a_bad_answer_is_a_broker_error_with_status_0(answer):
    h, seen = _http([answer])
    with pytest.raises(BrokerError) as e:
        h.call("GET", "https://paper/v2/orders")
    assert isinstance(e.value, alpaca.AlpacaError) and e.value.status == 0
    assert len(seen) > 1, "the usual retry"


def test_r6_10_a_bad_answer_then_a_good_one_is_the_good_one():
    h, _ = _http([b"<html>", json.dumps([{"id": "o1"}]).encode()])
    assert h.call("GET", "https://paper/v2/orders") == [{"id": "o1"}]


# ---------------------------------------------------------------- R6-11: the close is not retried into a 404
class _Paper(alpaca.AlpacaPaper):
    def __init__(self, answers):
        self.http, self.seen = _http(answers)
        self.base = "https://paper"

    def open_orders(self):
        return []


def _404():
    return urllib.error.HTTPError("https://paper/v2/positions/X", 404, "not found", {},
                                  io.BytesIO(b'{"code":40410000,"message":"position does not exist"}'))


def test_r6_11_a_close_whose_answer_was_lost_is_not_read_as_nothing_held():
    p = _Paper([urllib.error.URLError("timed out"), _404()])
    with pytest.raises(BrokerError) as e:
        p.close_position("X")
    assert e.value.status == 0
    assert p.seen == ["DELETE"], "the DELETE is sent once: a retry after a lost answer reads 404"


def test_r6_11_a_close_with_nothing_held_is_still_none():
    p = _Paper([_404()])
    assert p.close_position("X") is None and p.seen == ["DELETE"]


# ---------------------------------------------------------------- R6-9: SimBroker shortcuts
def test_r6_9_close_position_fails_while_the_network_is_down():
    b, clock = venue()
    buy(b)
    run(b, clock, 30, 30)
    b.down = True
    with pytest.raises(BrokerError) as e:
        b.close_position("A")
    assert e.value.status == 0
    b.down = False
    calls = len(b.calls)
    sell = b.close_position("A")
    assert sell is not None and b.calls[calls:] == ["close_position A"]


def test_r6_9_close_position_takes_a_scripted_reject_and_timeout():
    b, clock = venue()
    buy(b)
    run(b, clock, 30, 30)
    b.script.reject("A", 403, "insufficient qty available for order")
    with pytest.raises(BrokerError) as e:
        b.close_position("A")
    assert e.value.status == 403 and not b.open_orders()
    b.script.timeout("A", accepted=True)
    with pytest.raises(BrokerError) as e:
        b.close_position("A")
    assert e.value.status == 0 and [o["side"] for o in b.open_orders()] == ["sell"], "taken, answer lost"


def test_r6_9_a_buy_that_cannot_be_priced_is_checked_against_the_cash_at_its_first_print():
    """No print of B before the order: the submission cannot price it, so the cash check is made at the first print
    (Alpaca prices it from its quote and refuses it). Before: 1,000,000 shares were bought with $1,000."""
    frames = {"A": pd.concat([flat(DAY), flat(NEXT)], ignore_index=True), "B": flat(NEXT)}
    b, clock = venue(frames, start=et(NEXT, "09:00"), cash=1_000.0)
    big = b.submit(OrderRequest("B", "buy", 1_000_000, "market", "day"))
    small = b.submit(OrderRequest("B", "buy", 5, "market", "day", client_order_id="small"))
    run(b, clock, 0, 2, day=NEXT)
    assert big["status"] == "rejected" and float(big["filled_qty"] or 0) == 0
    assert small["status"] == "filled" and float(b.positions()["B"]["qty"]) == 5
    assert b.cash >= 0


def test_r6_9_no_cash_book_still_takes_an_unpriced_buy():
    frames = {"A": pd.concat([flat(DAY), flat(NEXT)], ignore_index=True), "B": flat(NEXT)}
    b, _ = venue(frames, cash=None)
    assert b.submit(OrderRequest("B", "buy", 10, "market", "day"))["status"] == "new"


@pytest.mark.parametrize("flag", ["trading_blocked", "account_blocked"])
def test_r6_9_a_blocked_account_takes_no_order(flag):
    b, _ = venue()
    setattr(b, flag, True)
    with pytest.raises(BrokerError) as e:
        buy(b)
    assert e.value.status == 403 and b.open_orders() == []


# ---------------------------------------------------------------- R6-12: strict book settings
def _cfg_with(tmp_path, edit):
    from kaibot.risk.profiles import DEFAULT_PATH

    cfg = yaml.safe_load(DEFAULT_PATH.read_text())
    edit(cfg)
    p = tmp_path / "profiles.yaml"
    p.write_text(yaml.safe_dump(cfg))
    return p


@pytest.mark.parametrize("value", ["false", "no", 1, None])
def test_r6_12_allow_overnight_must_be_a_real_boolean(tmp_path, value):
    from kaibot.risk.profiles import load_book_limits

    p = _cfg_with(tmp_path, lambda c: c["all_levels"].__setitem__("allow_overnight", value))
    with pytest.raises(ValueError, match="allow_overnight"):
        load_book_limits(p)


def test_r6_12_allow_overnight_absent_is_false(tmp_path):
    from kaibot.risk.profiles import load_book_limits

    p = _cfg_with(tmp_path, lambda c: c["all_levels"].pop("allow_overnight"))
    assert all(v.max_overnight_pct == 0.0 for v in load_book_limits(p).values())


@pytest.mark.parametrize("value", [True, "40", None])
def test_r6_12_a_book_value_must_be_a_real_number(tmp_path, value):
    from kaibot.risk.profiles import load_book_limits

    p = _cfg_with(tmp_path, lambda c: c["multi_day"]["levels"]["balanced"].__setitem__("max_sector_pct", value))
    with pytest.raises(ValueError, match="max_sector_pct"):
        load_book_limits(p, research=True)


def test_r6_12_a_book_key_missing_from_a_level_is_refused(tmp_path):
    from kaibot.risk.profiles import load_book_limits

    def drop(c):
        md = c["multi_day"]["levels"]
        md["balanced"] = {k: v for k, v in md["balanced"].items() if k != "max_gross_pct"}

    p = _cfg_with(tmp_path, drop)
    with pytest.raises(ValueError, match="max_gross_pct"):
        load_book_limits(p, research=True)


def test_r6_12_the_committed_profiles_still_load():
    from kaibot.risk.profiles import load_book_limits

    assert set(load_book_limits()) == set(load_book_limits(research=True))
