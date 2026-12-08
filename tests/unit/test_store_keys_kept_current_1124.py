"""#1124: a full night fetch keeps every live SYMBOL@ASOF key of the store current, whatever the fetching checkout's
membership knows. On 8 Dec 2026 the Mac booted on the release before #1079 (no SN, no RKT in its change log) and its
fetch asked 742 keys, not 744: SN@2026-12-02 and RKT@2026-12-04, written on 7 Dec by the runner's --key jobs, kept
their bars of 4 Dec while the "fetch complete" marker said 7 Dec. Offline (`FakeAlpaca`)."""

from __future__ import annotations

import argparse
from datetime import UTC, date, datetime

import pytest
import yaml
from daily_helpers import NOW, THROUGH, FakeAlpaca, bars, load_script, run, sessions

from kaibot.ingest import daily_bars as db
from kaibot.ingest import sp500_pit as pit

EARLIER = datetime(2026, 11, 5, 3, 0, tzinfo=UTC)  # 22:00 ET on Wed 4 Nov: that session is complete
DAYS = sessions("2026-09-01")
DEAD_DAYS = sessions("2026-09-01", last=date(2026, 9, 15))  # a company that left (delisted in September)


@pytest.fixture
def alpaca(monkeypatch):
    fake = FakeAlpaca()
    monkeypatch.setattr("urllib.request.urlopen", fake)
    for s in ("SPY", "XLK", "AAA"):
        fake.add(s, bars(DAYS, [100.0] * len(DAYS)))
    fake.add("NEWCO", bars(DAYS, [20.0 + i * 0.01 for i in range(len(DAYS))]), asof="2026-10-01")
    fake.add("GONE", bars(DEAD_DAYS, [5.0] * len(DEAD_DAYS)), asof="2026-09-10")
    fake.add("HAND", bars(DAYS, [7.0] * len(DAYS)))
    return fake


def store(tmp_path):
    return tmp_path / "data" / "daily"


def files(tmp_path):
    uni = tmp_path / "universe.yaml"
    uni.write_text(yaml.safe_dump({"market": "SPY", "sectors": {"XLK": ["AAA"]}}))
    old = tmp_path / "old.csv"  # what an older checkout's membership asks: neither NEWCO nor GONE
    old.write_text("symbol,asof_date\n")
    first = tmp_path / "first.csv"  # how the keys were first written (the --key jobs of a newer checkout)
    first.write_text("symbol,asof_date\nNEWCO,2026-10-01\nGONE,2026-09-10\n")
    return uni, old, first


def asked(fake) -> set[str]:
    return {sym + (f"@{q['asof']}" if q.get("asof") else "") for sym, q in fake.bar_requests()}


def test_a_full_run_extends_a_live_dated_key_its_membership_does_not_name(tmp_path, alpaca):
    uni, old, first = files(tmp_path)
    assert run(tmp_path, "--universe", str(uni), "--symbols-file", str(first), now=EARLIER) == 0
    assert run(tmp_path, "--symbols", "HAND", "--no-actions", now=EARLIER) == 0  # a plain hand-picked key
    p = db.bars_path(store(tmp_path), "NEWCO@2026-10-01")
    assert db.read_meta(p)["last"] == "2026-11-04"
    alpaca.requests.clear()

    assert run(tmp_path, "--universe", str(uni), "--symbols-file", str(old)) == 0  # the night, on the older checkout
    assert db.read_meta(p)["last"] == THROUGH.isoformat()  # kept current up to the last complete session
    assert db.read_meta(p)["asof"] == "2026-10-01"  # under its own key: the company of its as-of date
    got = asked(alpaca)
    assert "NEWCO@2026-10-01" in got
    assert "GONE@2026-09-10" not in got  # an ended series is never asked again (no dead key revived, #845)
    assert "HAND" not in got  # a plain key is never added: asked today, a ticker may be another company
    assert db.read_complete(store(tmp_path))["through"] == THROUGH.isoformat()


def test_only_full_runs_add_the_stores_keys(tmp_path, alpaca):
    uni, old, first = files(tmp_path)
    assert run(tmp_path, "--universe", str(uni), "--symbols-file", str(first), now=EARLIER) == 0
    alpaca.requests.clear()
    assert run(tmp_path, "--symbols", "AAA", "--no-actions") == 0  # a subset run asks exactly what it names
    assert asked(alpaca) == {"SPY", "AAA"}
    alpaca.requests.clear()
    with pytest.raises(SystemExit, match="nothing to download"):  # --no-universe: the store's keys are not added
        run(tmp_path, "--no-universe", "--symbols-file", str(old), "--no-actions")
    assert asked(alpaca) == set()


def test_store_live_requests_keeps_live_dated_keys_only(tmp_path, alpaca):
    uni, _, first = files(tmp_path)
    assert run(tmp_path, "--universe", str(uni), "--symbols-file", str(first), now=EARLIER) == 0
    db._hole(store(tmp_path), db.Request("NOPE", date(2026, 10, 1)), "no_bars", db.START, THROUGH, NOW)
    reqs = load_script().store_live_requests(store(tmp_path), date(2026, 9, 1), THROUGH)
    assert [r.key for r in reqs] == ["NEWCO@2026-10-01"]
    # an as-of date outside the run's range is not asked (as a --symbols-file line would be refused)
    assert load_script().store_live_requests(store(tmp_path), date(2026, 10, 2), THROUGH) == []


def test_the_dec_8_night_on_the_release_before_1079_asks_sn_and_rkt(tmp_path, monkeypatch):
    """The 8 Dec case through build_requests: a membership without the December rows (as on the earlier pin) plus a
    store holding SN@2026-12-02 and RKT@2026-12-04, both alive: both are asked under their own keys."""
    mod = load_script()
    real = pit.Membership.load

    def before_1079(cls, *a, today=None, store=None, **k):
        m = real(today=today)
        keep = [ch for ch in m.changes if ch.date < date(2026, 12, 2)]
        old = pit.Membership(keep, m.aliases, m.universe, today)
        return old.attach(db.named_keys(store)) if store is not None else old

    monkeypatch.setattr(pit.Membership, "load", classmethod(before_1079))
    root = store(tmp_path)
    for key, asof, last in (("SN@2026-12-02", "2026-12-02", "2026-12-04"),
                            ("RKT@2026-12-04", "2026-12-04", "2026-12-04")):
        days = sessions("2026-11-20", last=date.fromisoformat(last))
        table = db.bars_table(bars(days, [50.0] * len(days)), date(2026, 12, 6))
        db.write_table(table, db.bars_path(root, key),
                       {"schema": db.SCHEMA_VERSION, "key": key, "symbol": key.split("@")[0], "asof": asof,
                        "start": db.START.isoformat(), "through": "2026-12-06", "first": days[0].isoformat(),
                        "last": last, "rows": table.num_rows, "adjustment": "raw"})
    a = argparse.Namespace(start=db.START.isoformat(), key=None, symbols="", symbols_file=None, no_universe=False,
                           pit_universe=True, data=str(tmp_path / "data"),
                           universe=str(mod.ROOT / "config" / "universe_history.yaml"))
    keys = {r.key for r in mod.build_requests(a, date(2026, 12, 8))}
    assert {"SN@2026-12-02", "RKT@2026-12-04"} <= keys
    a.data = ""  # without a store attached the older membership alone names neither (the 742 of 8 Dec)
    keys = {r.key for r in mod.build_requests(a, date(2026, 12, 8))}
    assert not {"SN@2026-12-02", "RKT@2026-12-04"} & keys and len(keys) == 742
