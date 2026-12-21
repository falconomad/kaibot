"""#1591 E26-8 (audit 6). Written before the fix.

The dashboard's `accept_reconcile` bound only the differences with an offset (`shown`: quantity, cash, unbooked).
Every `foreign_fill` (a fill on an order the engine does not know) of the engine's last check was accepted with it,
also one that arrived after the owner's screen was drawn: buys in that stock were allowed again without anyone
having seen the fill. Now the dashboard's command names each foreign fill it showed by its activity id
(`{"kind": "foreign_fill", "symbol": ..., "activity": ...}`, migration 0099) and only those are accepted. The command
line (`python -m kaibot.engine.reconcile --accept`) accepts what it printed, as before.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from test_live_daily_engine import DailyAccount
from test_recon_fill_checks import _kinds, _manual_round_trip

from kaibot.broker.protocol import OrderRequest

ROOT = Path(__file__).resolve().parents[1]


def _screen(eng, fills=True):
    """What the dashboard sends: every row it shows that can be accepted, the foreign fills by activity id."""
    out = []
    for d in eng._recon_status()["diffs"]:
        if d["offset"] is not None:
            out.append({"kind": d["kind"], "symbol": d["symbol"], "offset": d["offset"]})
        elif d["kind"] == "foreign_fill" and fills:
            out.append({"kind": "foreign_fill", "symbol": d["symbol"], "activity": str(d["activity"])})
    return out


def _kept_buy(a, k=30, coid="by-hand-kept", qty=2):
    a.ticks(a.open1, 0, k) if k == 30 else None
    a.broker.submit(OrderRequest("A", "buy", qty, client_order_id=coid))
    a.ticks(a.open1, k, k + 2)
    a.eng._startup_reconcile("recheck")


def test_e26_8_a_foreign_fill_the_command_does_not_name_is_not_accepted(tmp_path, monkeypatch):
    a = DailyAccount(tmp_path, monkeypatch)
    _kept_buy(a)
    assert {"quantity", "foreign_fill"} <= _kinds(a.eng)
    a.eng._accept_reconcile({"reason": "my own test buy", "shown": _screen(a.eng, fills=False)})
    assert [d.kind for d in a.eng.recon.last.diffs] == ["foreign_fill"], "the unseen fill stays a difference"
    assert a.eng.recon.allows("A", "buy") == "unresolved foreign_fill difference in A"
    (res,) = [b for *_, b in a.eng.journal.entries(kinds=("reconcile_resolved",))]
    assert res["foreign"] == [] and res["offsets"]


def test_e26_8_the_foreign_fills_the_command_names_are_accepted(tmp_path, monkeypatch):
    a = DailyAccount(tmp_path, monkeypatch)
    _kept_buy(a)
    shown = _screen(a.eng)
    assert any(x["kind"] == "foreign_fill" for x in shown)
    a.eng._accept_reconcile({"reason": "my own test buy", "shown": shown})
    assert a.eng.recon.last.ok, a.eng.recon.last.summary()
    (res,) = [b for *_, b in a.eng.journal.entries(kinds=("reconcile_resolved",))]
    assert res["foreign"] == [x["activity"] for x in shown if x["kind"] == "foreign_fill"]


def test_e26_8_a_fill_that_arrived_after_the_screen_was_drawn_is_not_accepted(tmp_path, monkeypatch):
    a = DailyAccount(tmp_path, monkeypatch)
    _kept_buy(a)
    shown = _screen(a.eng)  # the owner's screen
    _kept_buy(a, k=32, coid="by-hand-again", qty=1)  # the engine's recheck sees a second fill before the command
    assert sum(d.kind == "foreign_fill" for d in a.eng.recon.last.diffs) == 2
    with pytest.raises(ValueError, match="changed since it was shown"):  # the quantity moved by the second buy
        a.eng._accept_reconcile({"reason": "my own test buy", "shown": shown})
    shown2 = [x for x in _screen(a.eng) if x["kind"] != "foreign_fill"] + \
        [x for x in shown if x["kind"] == "foreign_fill"]  # new quantity, the first fill only
    a.eng._accept_reconcile({"reason": "my own test buys", "shown": shown2})
    left = [d for d in a.eng.recon.last.diffs if d.kind == "foreign_fill"]
    assert [float(d.detail["qty"]) for d in left] == [1.0], "only the fill the owner saw is accepted"


def test_e26_8_foreign_fills_alone_are_accepted_from_the_dashboard(tmp_path, monkeypatch):
    a = DailyAccount(tmp_path, monkeypatch)
    a.ticks(a.open1, 0, 30)
    _manual_round_trip(a, 30)
    a.eng._startup_reconcile("recheck")
    assert _kinds(a.eng) == {"foreign_fill"}
    shown = _screen(a.eng)
    assert len(shown) == 2 and {x["kind"] for x in shown} == {"foreign_fill"}
    a.eng._accept_reconcile({"reason": "my own round trip in A", "shown": shown})
    assert a.eng.recon.last.ok and a.eng.recon.allows("A", "buy") is None
    eng = a.restart()
    assert eng.recon.last.ok, "the acceptance holds after a restart"


def test_e26_8_a_named_fill_that_is_not_open_refuses_the_whole_command(tmp_path, monkeypatch):
    a = DailyAccount(tmp_path, monkeypatch)
    _kept_buy(a)
    shown = _screen(a.eng) + [{"kind": "foreign_fill", "symbol": "A", "activity": "not-a-fill-we-showed"}]
    with pytest.raises(ValueError, match="nothing accepted"):
        a.eng._accept_reconcile({"reason": "my own test buy", "shown": shown})
    assert {"quantity", "foreign_fill"} <= _kinds(a.eng)
    assert not a.eng.journal.entries(kinds=("reconcile_resolved",))


# ---------------------------------------------------------------- the migration (static; the SQL run is below)
MIG = sorted((ROOT / "migrations").glob("0099_*.sql"))


def test_e26_8_migration_0099_lets_kb_command_carry_foreign_fill_rows():
    assert len(MIG) == 1
    text = MIG[0].read_text()
    sql = re.sub(r"--[^\n]*", "", text).lower()
    assert "if lvl > 99 then" in sql, "the level guard (#1519)"
    assert sql.index("$kb_level$") < sql.index("create or replace function"), "the guard comes first"
    assert re.findall(r"create or replace function ([\w.]+)", sql) == ["public.kb_command"]
    assert "'foreign_fill'" in sql and "'activity'" in sql
    for word in ("create table", "drop ", "truncate", "delete ", "update ", "alter table", "service_role"):
        assert word not in sql, word
    assert "security definer set search_path = ''" in sql and "kaibot.is_owner()" in sql
    assert "from public, anon;" in sql and "to authenticated;" in sql
    assert "on conflict (idempotency_key) do nothing" in sql


# ---------------------------------------------------------------- the migration on a scratch Postgres
from test_accept_reconcile_command import REASON, SHOWN, call, commands, db, needs_pg  # noqa: E402, F401

FILL = {"kind": "foreign_fill", "symbol": "A", "activity": "20261217150102345::8f1c-01", "qty": 2, "side": "buy"}


@needs_pg
@pytest.mark.usefixtures("db")
def test_e26_8_sql_foreign_fill_rows_are_stored_with_their_activity_only():
    assert call("accept_reconcile", {"reason": REASON, "shown": [*SHOWN, FILL]}) == {"queued": True}
    (got,) = commands()
    assert got["payload"]["shown"][-1] == {"kind": "foreign_fill", "symbol": "A", "activity": FILL["activity"]}


@needs_pg
@pytest.mark.usefixtures("db")
def test_e26_8_sql_foreign_fill_rows_alone_and_without_a_symbol():
    assert call("accept_reconcile", {"reason": REASON, "shown": [{**FILL, "symbol": None}]}) == {"queued": True}
    assert commands()[0]["payload"]["shown"] == [{"kind": "foreign_fill", "symbol": None,
                                                  "activity": FILL["activity"]}]


@needs_pg
@pytest.mark.usefixtures("db")
@pytest.mark.parametrize("row", [{"kind": "foreign_fill", "symbol": "A"},
                                 {"kind": "foreign_fill", "symbol": "A", "activity": ""},
                                 {"kind": "foreign_fill", "symbol": "A", "activity": "x'; drop table y"},
                                 {"kind": "foreign_fill", "symbol": "a; drop", "activity": "ok-1"}])
def test_e26_8_sql_a_malformed_foreign_fill_row_queues_nothing(row):
    assert "can be accepted" in call("accept_reconcile", {"reason": REASON, "shown": [row]})
    assert commands() == []
