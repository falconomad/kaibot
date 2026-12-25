"""R2-QUANT-4: the weekly tracking page is of one run, and only of a run the replayed rule describes.

The newest run was always replayed as the standard rule at its present level: a Custom run, a run without the market
filter and a run whose level changed would have read as "live trading is not tracking the test" and spent one of the 13
hold-out reads. And the decisions and orders of an earlier run stood on the new run's page."""

from __future__ import annotations

import pytest
from test_tracking_record_1104 import RULE, engine_journal, no_supabase, run_job, tracking_report  # noqa: F401

from kaibot.engine.journal import Journal, live_store
from kaibot.engine.orders import client_order_id, run_tag

DAYS = ("2026-12-28", "2026-12-29", "2026-12-30")


def second_run(data, *, profile=None, filters=(), levels=(("2026-12-28", "balanced"),), level="balanced", book=False,
               days=DAYS):
    """The journal of test_tracking_record_1104 (run 1: 16-18 Nov) with orders of run 1, then a newer run."""
    path = engine_journal(data)
    j = Journal(path)
    s = live_store(j, None)
    old = s.select("run", {"order": "id.desc", "limit": "1"})[0]["id"]

    def order(rid, sym, day):
        coid = client_order_id(rid, RULE, sym, day, "enter")
        j.append("om_intent", {"strategy": RULE, "coid": coid, "symbol": sym, "side": "buy", "qty": 10.0,
                               "session": day, "created": f"{day}T20:50:00+00:00", "purpose": "enter"})
        return coid

    if book:
        j.append("run", {"run_id": old, "amount": 95_000})  # the engine's ledger entry, when a run begins
    filled, late = order(old, "AAA", "2026-11-17"), order(old, "BBB", "2026-11-18")
    j.append("fill", {"run_id": old, "strategy": RULE, "coid": filled, "qty": 10.0, "px": 5.0,
                      "ts": "2026-11-17T21:00Z"})
    s.update("run", {"id": old}, {"status": "ended", "ended_on": "2026-11-18"})
    r = s.insert("run", {"amount_usd": 50_000, "status": "running", "kind": "paper", "level": level, "label": "Paper",
                         "started_on": days[0], "peak_equity": 50_000,
                         **({"profile_id": 7, "profile_version": 2} if profile else {})})
    new = r["id"]
    assert run_tag(new) == run_tag(old)  # an order's client id does not tell the runs of one journal apart
    if book:
        j.append("run", {"run_id": new, "amount": 50_000})
    j.append("md_unfilled", {"run_id": new, "strategy": RULE, "coid": late, "session": "2026-11-18"})  # found late
    for frm, lv in levels:
        s.insert("segment", {"run_id": new, "level": lv, "from_session": frm})
    for i, d in enumerate(days):
        s.upsert("ledger_day", {"run_id": new, "session": d, "start_equity": 50_000, "close_equity": 50_000, "cash": 0,
                                "invested": 0}, on_conflict="run_id,session")
        if profile and i < len(filters):
            s.event("session_start", {"day": d, "profile": {"id": 7, "kind": profile, "version": 2},
                                      "market_filter": filters[i]}, new)
    j.append("md_decision", {"run_id": new, "strategy": RULE, "session": days[0], "target": {"CCC": 1.0}})
    mine = order(new, "CCC", days[1])
    j.db.close()
    return path, old, new, mine, (filled, late)


@pytest.mark.parametrize("book", [True, False])
def test_the_page_holds_only_its_own_runs_decisions_and_orders(tmp_path, book):
    path, old, new, mine, (filled, late) = second_run(tmp_path / "data", book=book)
    rec = tracking_report.journal_record(path, RULE)
    assert rec["problem"] is None and rec["run"]["id"] == new
    assert sorted(rec["decisions"]) == [DAYS[0]]
    assert [o["coid"] for o in rec["orders"]] == [mine] and rec["fills"] == []
    assert rec["unfilled"] == [] and rec["unfilled_orders"] == []
    assert rec["execution"]["orders"] == 1
    first = tracking_report.journal_record(path, RULE, old)
    assert sorted(first["decisions"]) == ["2026-11-16", "2026-11-17", "2026-11-18"]
    assert [o["coid"] for o in first["orders"]] == [filled, late] and [f["coid"] for f in first["fills"]] == [filled]
    assert first["unfilled"] == ["2026-11-18"]


@pytest.mark.parametrize(("kw", "why"), [
    ({"profile": "custom", "filters": ("on",) * 3}, "it follows its own rules \\(custom profile 7\\)"),
    ({"profile": "flexible", "filters": ("on", "off", "on")}, "trades without the market filter"),
    ({"profile": "custom"}, "does not say what its profile 7 is"),
    ({"levels": (("2026-12-28", "balanced"), ("2026-12-30", "aggressive")), "level": "aggressive"},
     "its level changed \\(balanced to aggressive\\)"),
    ({"level": "aggressive"}, "at the level balanced and it is now at aggressive"),
])
def test_a_run_the_replay_does_not_describe_stops_before_the_holdout_read(tmp_path, no_supabase, kw, why):  # noqa: F811
    env, reads = no_supabase
    data = tmp_path / "engine" / "data"
    second_run(data, **kw)
    with pytest.raises(SystemExit, match=why) as e:
        run_job(data, env, out=tmp_path / "out")
    assert "No hold-out read was spent" in str(e.value) and reads == [] and not (tmp_path / "out").exists()


@pytest.mark.parametrize("kw", [
    {"profile": "default", "filters": ("on",) * 3}, {"profile": "guided", "filters": ("on",) * 3},
    {"profile": "flexible", "filters": ("on",) * 3},
    {"levels": (("2026-12-28", "aggressive"), ("2026-12-28", "balanced"))},  # changed again before the first session
    {"levels": (("2026-12-28", "balanced"), ("2026-12-31", "aggressive"))},  # from a session not closed yet
    {"levels": ()}])
def test_a_run_on_the_standard_rule_is_still_tracked(tmp_path, kw):
    path, *_ = second_run(tmp_path / "data", **kw)
    assert tracking_report.journal_record(path, RULE)["problem"] is None
