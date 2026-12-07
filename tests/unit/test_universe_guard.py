"""#843 (audit 3, 10C.1; findings T-1 and D-4's strict half): the universe guard.

The live view matched the store's keys to the membership with a non-strict key map: a store missing every eighth
current member's key still loaded 651 of 714 companies, silently (T-1, planted bug B). Now the daily-data check
`universe_incomplete` (on by default) refuses every BUY by name when more than 1% of current members have no key,
while one or a few missing members (an addition before its first fetch) are only held back and named. A sale never
asks. And the committed universe loads to the same 714 companies and 726 keys at four run dates."""

from __future__ import annotations

from datetime import UTC, date, datetime, time

import pytest
import yaml

from kaibot.common import switches
from kaibot.ingest import entry_checks as ec
from kaibot.ingest import sp500_pit as pit
from kaibot.ingest import universe_guard as ug
from kaibot.ingest.alpaca_history import ET

CFG = yaml.safe_load(pit.UNIVERSE.read_text())
STORE_DAY = pit.STORE_DAY


def keys_as_fetched() -> list[str]:
    """The keys the Mac's store got on 12 Nov 2026: the universe file's stocks, its ETFs and SPY, plus one
    SYMBOL@ASOF key per line of former_members.csv."""
    m = pit.Membership.load(today=STORE_DAY)
    plain = [*(str(s) for syms in CFG["sectors"].values() for s in syms), *CFG["sectors"], CFG["market"]]
    return sorted({*plain, *(f"{s}@{d.isoformat()}" for s, d in m.former_members())})


@pytest.fixture(scope="module")
def keys() -> list[str]:
    return keys_as_fetched()


# The index additions after the store day (2 Dec, 4 Dec, 21 Dec 2026): the night fetch adds their keys to the store.
JOINED = ("SN@2026-12-02", "RKT@2026-12-04", "LNG@2026-12-21", "ROIV@2026-12-21")


@pytest.mark.parametrize(("today", "joined"), [(STORE_DAY, ()), (date(2026, 11, 26), ()), (date(2027, 1, 2), JOINED),
                                               (date(2027, 3, 2), JOINED)],
                         ids=["store_day", "plus_14", "2_jan_2027", "plus_110"])
def test_the_committed_universe_loads_to_714_companies_and_726_keys_at_four_dates(keys, today, joined):
    """T-1 proposal 1: the universe at two "today" dates was never tested, which is how #812 hid (green on the
    store's build day only). Golden counts at four dates: store day, +14 days, 2 Jan 2027, +110 days. From 21 Dec
    2026 the four December additions are four more companies, each with its one key once the night fetch ran."""
    m = pit.Membership.load(today=today)
    cov = ug.coverage([*keys, *joined], m, CFG)
    plain = len(CFG["sectors"]) + 1
    n = len(joined)
    assert (cov["companies"], cov["keys"], cov["keys"] + plain) == (714 + n, 714 + n, 726 + n)
    assert cov["current"] == 500 and cov["missing"] == [] and ug.refusal(cov) is None
    if not joined:  # without their keys the additions are held back and named, never refused (up to 5 of 500)
        late = ug.coverage(keys, pit.Membership.load(today=date(2026, 12, 21)), CFG)
        assert late["missing"] == ["LNG", "RKT", "ROIV", "SN"] and ug.refusal(late) is None


def test_the_planted_bug_every_eighth_current_members_key_removed_refuses_by_name(keys):
    """T-1's planted bug B: today 651 of 714 load in silence."""
    m = pit.Membership.load(today=date(2026, 11, 30))
    current = sorted(m.current())
    gone = current[::8]
    drop = {k for c in gone for k in m.keys(c)}
    cov = ug.coverage([k for k in keys if k not in drop], m, CFG)
    assert cov["missing"] == gone and len(gone) == 63 and cov["keys"] == 714 - 63
    why = ug.refusal(cov)
    assert why is not None and why.startswith("63 of 500 current S&P 500 members have no key in the daily store")
    assert all(c in why for c in gone[:20]) and "and 43 more" in why


@pytest.mark.parametrize("n, refused", [(1, False), (5, False), (6, True)])
def test_a_few_members_wait_for_their_first_fetch_named_but_not_refused(keys, n, refused):
    """An index addition before its first fetch, or a member the store has not caught up with (PSKY until SKYD's
    key: #844), must not stop an evening: up to 1% of members (5 of 500) are held back and named."""
    m = pit.Membership.load(today=date(2026, 11, 30))
    gone = sorted(m.current())[:n]
    cov = ug.coverage([k for k in keys if not any(k in m.keys(c) for c in gone)], m, CFG)
    assert cov["missing"] == gone and (ug.refusal(cov) is not None) is refused


def _write_store(root, keys) -> None:
    bars = root / "bars"
    bars.mkdir(parents=True)
    for k in keys:  # the guard reads key names only (store_keys); no bar is opened. SPY's file is left out:
        if k != "SPY":  # the market checks would read it (its own checks are tested in test_entry_checks.py)
            (bars / f"symbol={k}.parquet").write_bytes(b"")


def test_the_daily_check_blocks_buys_by_name_and_clears_when_the_keys_are_back(tmp_path, keys):
    m = pit.Membership.load(today=date(2026, 11, 30))
    gone = sorted(m.current())[::8]
    drop = {k for c in gone for k in m.keys(c)}
    root = tmp_path / "daily"
    _write_store(root, [k for k in keys if k not in drop])
    on = frozenset(switches.value("KAIBOT_DAILY_CHECKS_BLOCK", {}))
    assert "universe_incomplete" in on  # on by default
    chk = ec.DailyEntryChecks(root, frozenset({"universe_incomplete"}))
    now = datetime.combine(date(2026, 11, 30), time(15, 0), ET).astimezone(UTC)
    (b,) = chk.market_blocks(now, date(2026, 11, 27))
    assert b.code == "universe_incomplete" and b.text().startswith("data check universe_incomplete: 63 of 500")
    assert ec.parse(b.text()) == "universe_incomplete" and gone[0] in b.text()
    st = chk.status()["universe"]
    assert st == {"companies": 714, "current": 500, "with_key": 437, "missing": gone[:20], "missing_count": 63}
    for k in sorted(drop):  # the next fetch writes the keys back: the block lets go by itself
        (root / "bars" / f"symbol={k}.parquet").write_bytes(b"")
    assert chk.market_blocks(now, date(2026, 11, 27)) == []
    assert chk.status()["universe"]["with_key"] == 500


def test_the_check_reads_nothing_when_it_is_switched_off(tmp_path):
    root = tmp_path / "daily"
    _write_store(root, ["SPY"])
    chk = ec.DailyEntryChecks(root, frozenset({"universe_stale"}))
    now = datetime.combine(date(2026, 11, 30), time(15, 0), ET).astimezone(UTC)
    assert [b.code for b in chk.market_findings(now, date(2026, 11, 27))
            if b.code == "universe_incomplete"] == [] and "universe" not in chk.status()
