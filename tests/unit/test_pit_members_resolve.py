"""#844 (audit 3, finding D-2): every current index member's last ticker resolves at the vendor.

PSKY became SKYD on 6 Oct 2026 and the membership did not know: one of 500 members had no bars at all and
`./scripts/check_pit_store.sh` was red from its first day. The membership cannot check itself (it would only agree
with itself), so the vendor's answers are recorded: tests/fixtures/pit_members/alpaca_asof_2026-11-05.csv holds, per
(ticker, as-of date), a session for which Alpaca returned a daily bar (or the last one of a series that stopped).
The same rule as the fetch (`daily_bars.fetch_key`: a bar within ASOF_WINDOW_DAYS of the as-of date, or the answer is
"the wrong company" and the key is a hole)."""

from __future__ import annotations

import csv
from datetime import date

import pytest
from daily_helpers import FIXTURES

from kaibot.ingest import daily_bars as db
from kaibot.ingest import sp500_pit as pit

RECORDED = FIXTURES / "pit_members" / "alpaca_asof_2026-11-05.csv"


def recorded() -> dict[tuple[str, date], date]:
    with RECORDED.open(newline="") as fh:
        rows = list(csv.DictReader(ln for ln in fh if ln.strip() and not ln.startswith("#")))
    out = {(r["symbol"], date.fromisoformat(r["asof"])): date.fromisoformat(r["bar_date"]) for r in rows}
    assert len(out) == len(rows), "one row per (symbol, asof)"
    return out


def unresolved(m: pit.Membership, rec: dict[tuple[str, date], date]) -> list[str]:
    """The current members whose (last ticker, as-of date) has no recorded bar inside the fetch's as-of window."""
    bad = []
    for c in sorted(m.current()):
        sym, asof = m.request(c)
        got = rec.get((sym, asof))
        if got is None:
            bad.append(f"{c}: {sym} as of {asof} is not in the recorded answers ({RECORDED.name}): ask the vendor "
                       "and add its row")
        elif abs((got - asof).days) > db.ASOF_WINDOW_DAYS:
            bad.append(f"{c}: {sym} as of {asof}: the vendor's series ends {got} (a renamed or delisted ticker? "
                       "add its rename to ticker_map.csv and the change log)")
    return bad


def test_every_current_members_last_ticker_resolves_in_the_recorded_vendor_answers():
    m = pit.Membership.load(today=pit.STORE_DAY)
    assert len(m.current()) == 500
    assert unresolved(m, recorded()) == []


def test_the_members_added_on_2_and_4_dec_2026_resolve_in_the_recorded_vendor_answers():
    """SharkNinja (SN, for AES on 2 Dec 2026) and Rocket Companies (RKT, for TECH on 4 Dec 2026): the view of 7 Dec
    holds both, and each one's key (as of its first session) has its recorded bar. The 21 Dec additions (LNG, ROIV)
    are not in force on that day; their rows are recorded once their first session has a bar."""
    m = pit.Membership.load(today=date(2026, 12, 7))
    assert len(m.current()) == 500 and {"SN", "RKT"} <= m.current() and not {"AES", "TECH"} & m.current()
    assert m.request("SN") == ("SN", date(2026, 12, 2)) and m.request("RKT") == ("RKT", date(2026, 12, 4))
    assert unresolved(m, recorded()) == []
    later = pit.Membership.load(today=date(2026, 12, 21))
    assert {"LNG", "ROIV"} <= later.current() and not {"ARE", "MOS"} & later.current() and len(later.current()) == 500


def test_the_member_that_did_not_resolve_is_the_rename_this_ticket_records():
    """The recorded answer for PSKY ends on 5 Oct 2026; the membership now names the company SKYD from PSKY's own
    listing on, one spell, one key."""
    rec = recorded()
    asof = date(2026, 11, 5)
    assert rec[("PSKY", asof)] == date(2026, 10, 5) and rec[("SKYD", asof)] == asof
    m = pit.Membership.load(today=pit.STORE_DAY)
    assert "PSKY" not in m.spells and "SKYD" in m.current()
    assert [(str(s.start), s.end, s.tickers) for s in m.spells["SKYD"]] == [("2025-08-08", None, ("PSKY", "SKYD"))]
    assert m.request("SKYD") == ("SKYD", date(2026, 11, 5)) and m.keys("SKYD") == ["SKYD@2026-11-05"]
    assert m.company_of("PSKY", date(2026, 10, 5)) == "SKYD" and m.company_of("PSKY", date(2025, 8, 8)) == "SKYD"
    assert "PSKY" in m.members_on(date(2026, 10, 5)) and "SKYD" in m.members_on(date(2026, 10, 6))
    assert "PSKY" not in m.members_on(date(2026, 10, 6))
    assert len(m.spells) == 714 and len(m.former_members()) == 442  # the rename adds no company and no key


def test_the_check_has_teeth_without_the_rename_row_psky_does_not_resolve(tmp_path):
    """The planted bug is main before #844: the same change log without the 6 Oct ticker change and without the
    rename row. The membership then names PSKY, whose recorded series stopped a month before its as-of date."""
    log = pit.read_changes()
    old = [pit.Change(ch.date, tuple(t for t in ch.added if t != "SKYD"), tuple(t for t in ch.removed if t != "PSKY"),
                      ch.source) for ch in log]
    assert old != log
    aliases = {t: v for t, v in pit.read_ticker_map().items() if t != "PSKY"}
    m = pit.Membership(old, aliases, pit.read_universe(), pit.STORE_DAY)
    (bad,) = unresolved(m, recorded())
    assert bad.startswith("PSKY: PSKY as of 2026-11-05: the vendor's series ends 2026-10-05")


def test_a_member_nobody_recorded_fails_by_name():
    """An index addition entered without asking the vendor is refused: the fixture is the proof, not the list."""
    log = [*pit.read_changes(), pit.Change(date(2026, 11, 10), ("NEWCO",), ())]
    m = pit.Membership(log, pit.read_ticker_map(), pit.read_universe(), pit.STORE_DAY)
    (bad,) = unresolved(m, recorded())
    assert bad.startswith("NEWCO: NEWCO as of 2026-11-10 is not in the recorded answers")


def test_the_change_log_is_the_upstream_log_plus_the_supplement():
    """changes.csv is generated (scripts/fetch_sp500_history.py --update): its rows after the upstream file's last
    date are the supplement's rows, so a supplement edit that was not followed by --update fails here."""
    log, sup = pit.read_changes(), pit.read_supplement()
    tail = [ch for ch in log if ch.source != pit.SOURCE_NAME]
    assert tail == sorted(sup, key=lambda c: c.date) and len(sup) == 7
    merged, skipped = pit.merge_supplement([ch for ch in log if ch.source == pit.SOURCE_NAME], sup)
    assert merged == log and skipped == []


@pytest.mark.parametrize("ticker, until, company", [("PSKY", date(2026, 10, 5), "SKYD")])
def test_the_rename_row(ticker, until, company):
    (a,) = pit.read_ticker_map()[ticker]
    assert (a.until, a.company, a.kind) == (until, company, "rename")


# ---------------------------------------------------------------- the store check's key count (#844's "done when")


def _fetched_keys(m: pit.Membership) -> set[str]:
    """What `./scripts/fetch_daily.sh` asks for with membership `m`: the universe file's stocks, its sector ETFs,
    SPY, and one SYMBOL@ASOF key per line of former_members.csv."""
    import yaml

    cfg = yaml.safe_load(pit.UNIVERSE.read_text())
    return {*m.universe, *cfg["sectors"], cfg["market"], *(f"{s}@{d.isoformat()}" for s, d in m.former_members())}


def test_the_store_check_counts_726_of_726_keys_once_the_skyd_key_is_fetched():
    """The Mac's store as the 12 Nov fetch left it holds every key but the one of this company (PSKY@2026-11-05 came
    back as a hole on 27 Nov). `check_pit_store` then names SKYD as the one current member without a key, and with
    SKYD@2026-11-05 in the store it matches 714 companies and 726 keys with nobody missing."""
    import yaml

    from kaibot.ingest import pit_store_check as psc

    cfg = yaml.safe_load(pit.UNIVERSE.read_text())
    m = pit.Membership.load(today=date(2026, 11, 30))
    on_the_mac = _fetched_keys(m) - {"SKYD@2026-11-05"}  # 741 keys with bars, 1 hole
    assert len(on_the_mac) == 741
    rep = psc.key_report(m, on_the_mac, cfg)
    assert [r["company"] for r in rep["missing_current"]] == ["SKYD"] and rep["keys_matched"] == 725
    assert rep["missing_current"][0]["expects"] == ["SKYD@2026-11-05"] and rep["mismatch"] is None
    rep = psc.key_report(m, on_the_mac | {"SKYD@2026-11-05"}, cfg)
    assert (rep["companies_expected"], rep["companies_matched"]) == (714, 714)
    assert (rep["keys_expected"], rep["keys_matched"]) == (726, 726)
    assert rep["missing_current"] == [] and rep["missing_former"] == [] and rep["mismatch"] is None
    # a leftover hole marker or file of the old key changes nothing: it is no key of any company
    assert psc.key_report(m, on_the_mac | {"SKYD@2026-11-05", "PSKY@2026-11-05"}, cfg)["mismatch"] is None
