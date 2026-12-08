"""23/5 overnight trading (hardening loop, 7 Dec 2026, item 2): every order the engine sends works in the regular
session only, so nothing it sends can fill in the overnight session (21:00-04:00 ET on the SIP's exchanges since Sun
6 Dec 2026, 20:00-04:00 at Alpaca's overnight venues) or in the pre-market and after-hours.

What Alpaca documents (docs.alpaca.markets, "Placing Orders" and "24/5 Trading", read 7 Dec 2026):
- an order is eligible for extended hours (overnight included) only with `extended_hours: true`, and only a `limit`
  order with `day` or `gtc` is accepted as such;
- a `day` order "is only valid during Regular Trading Hours (9:30am - 4:00pm ET)" unless marked eligible;
- "Orders not designated for extended hours execution will be queued for the next trading session";
- "Trailing stop will not trigger outside of the regular market hours"; a stop is a market order once elected, and
  a market order is never extended-hours eligible.

So the guarantee is one field: no request body the engine builds carries `extended_hours`. These tests pin it on
the one place bodies are made (`OrderRequest.body`), on every execution style and helper that builds one, and on
the source tree (no other code path may add the field).
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path

import pytest

from kaibot.broker.protocol import BrokerBase, OrderRequest
from kaibot.engine.execution import ExecutionPolicy

ROOT = Path(__file__).resolve().parents[2]
ALLOWED_KEYS = {"symbol", "qty", "side", "type", "time_in_force", "limit_price", "stop_price", "order_class",
                "client_order_id", "take_profit", "stop_loss"}


class _Capture(BrokerBase):
    def __init__(self):
        self.sent: list[OrderRequest] = []

    def submit(self, order: OrderRequest) -> dict:
        self.sent.append(order)
        return {}


def _policy_orders() -> list[OrderRequest]:
    ny_1552 = datetime(2026, 12, 7, 20, 52, tzinfo=UTC)  # 15:52 ET: inside every window that has one
    ny_1000 = datetime(2026, 12, 7, 15, 0, tzinfo=UTC)  # 10:00 ET
    out = [
        ExecutionPolicy("close").request("AAPL", "buy", 3, ny_1000, "c1"),
        ExecutionPolicy("near_close").request("AAPL", "sell", 3, ny_1552, "c2"),
        ExecutionPolicy("marketable_limit").request("AAPL", "buy", 3, ny_1000, "c3", bid=99.0, ask=100.0),
        ExecutionPolicy("limit").request("AAPL", "buy", 3, ny_1000, "c4", limit=99.5),
        ExecutionPolicy("limit").request("AAPL", "sell", 3, ny_1000, "c5", limit=101.0, tif="gtc"),
        ExecutionPolicy("bracket").request("AAPL", "buy", 3, ny_1000, "c6", stop=95.0, target=110.0),
        ExecutionPolicy("open", research_open=True).request("AAPL", "buy", 3, ny_1000, "c7"),
    ]
    cap = _Capture()
    cap.submit_bracket("c8", "AAPL", 3, 95.0, 110.0)
    cap.submit_oto_stop("c9", "AAPL", 3, 95.0)
    cap.submit_moc_sell("c10", "AAPL", 3)
    # the broker-held protective and fail-safe stops (engine/protect.py, engine/watchdog.py) and the watchdog's
    # and flatten's market sales (engine/watchdog.py, engine/flatten.py), as those modules build them
    out += [*cap.sent, OrderRequest("AAPL", "sell", 3, "stop", "gtc", "c11", stop_price=95.0),
            OrderRequest("AAPL", "sell", 3, "market", "day", "c12")]
    return out


@pytest.mark.parametrize("req", _policy_orders(), ids=lambda r: f"{r.type}-{r.time_in_force}-{r.order_class}")
def test_no_order_body_is_extended_hours_eligible(req):
    body = req.body()
    assert "extended_hours" not in body
    assert set(body) <= ALLOWED_KEYS
    assert body["time_in_force"] in ("day", "gtc", "opg", "cls")
    if body["type"] in ("market", "stop"):  # Alpaca: only limit orders can be extended-hours eligible at all
        assert body["time_in_force"] != "ioc"


def test_no_code_path_sends_extended_hours():
    """The field may appear in no Python code of the engine, the adapters or the scripts (strings in a docstring or
    comment are fine): an order made anywhere else than `OrderRequest.body` would bypass the guarantee."""
    hits = []
    for base in ("src", "scripts"):
        for p in (ROOT / base).rglob("*.py"):
            for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                code = line.split("#", 1)[0]
                if re.search(r"""["']extended_hours["']|extended_hours\s*=""", code):
                    hits.append(f"{p.relative_to(ROOT)}:{n}: {line.strip()}")
    assert not hits, "an order field that lets an order trade outside the regular session:\n" + "\n".join(hits)
