"""Audit 8, D9-2, QA on #2096: SPY's bars are the sessions every check counts by, and the sector funds' bars are
read with them. Without SPY's bar of a day every other bar of that day fails the hard check and no price can be used.
So a stored bar of theirs that Alpaca withdraws stays, the new ones are added, and no command that drops it is named.

The play is QA's: the real night job at its own times (03:15 and 07:45 Berlin), the real store and `StoreLoader`."""

from __future__ import annotations

import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pyarrow.parquet as pq
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dst"))
import nightstore as ns  # noqa: E402

from kaibot.engine import live_daily as ld  # noqa: E402
from kaibot.ingest import daily_bars as db  # noqa: E402
from kaibot.ingest import nyse_sessions as cal  # noqa: E402

MAC = ZoneInfo("Europe/Berlin")
MON = date(2026, 12, 21)
MORNINGS = [date(2026, 12, d) for d in (23, 24, 25, 26, 29, 30)]  # Berlin; the last is Tue 29 Dec's night


def berlin(d: date, h: int, m: int) -> datetime:
    return datetime(d.year, d.month, d.day, h, m, tzinfo=MAC).astimezone(UTC)


class Play:
    def __init__(self, root: Path):
        self.days = cal.sessions(date(2024, 1, 2), date(2027, 1, 8))
        self.root, self.store = root, root / db.STORE
        self.vendor, self.files = ns.Vendor(self.days), ns.Files(root, MON)
        self.files.write()
        for s in (*ns.INDEX, "QZZ", "XLK", "XLV", "XLF", "SPY"):
            ns.walk(self.vendor, s, len(self.days))
        assert self.job(berlin(MON + timedelta(days=1), 3, 15))[0] == 0
        self.loader = ld.StoreLoader(root, self.files.universe, wide=True, sectors=self.files.by_company)

    def job(self, now: datetime, *extra: str):
        if not extra:
            return ns.job(self.files, self.root, self.vendor, now, self.days[0])
        import contextlib
        import io

        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.files.patched():
            code = ns.fetch_script().main(["--data", str(self.root), "--universe", str(self.files.universe), "--start",
                                           str(self.days[0]), "--lock-held", *extra], api=self.vendor, now=now)
        return code, out.getvalue()

    def view(self, now: datetime):
        k = db.last_session(db.complete_through(now))
        with self.files.patched():
            return self.loader(k, now)

    def bars(self, key: str) -> dict:
        t = pq.read_table(db.bars_path(self.store, key)).to_pydict()
        return dict(zip(t["date"], zip(t["c"], t["v"], t["available_ts"], strict=True), strict=True))


@pytest.mark.parametrize("gone", ["SPY", "XLK"])
def test_a_withdrawn_bar_of_a_reference_costs_nothing_from_22_to_29_dec(tmp_path, gone):
    p = Play(tmp_path)
    stored = p.bars(gone)[MON]
    p.vendor.hidden = {gone: MON}
    for d in MORNINGS:  # Tue 29 Dec's morning run holds the weekly full download
        for hm in ((3, 15), (7, 45)):
            now = berlin(d, *hm)
            code, said = p.job(now)
            assert code == 0, said[-600:]
            assert "--allow-shorter" not in said
            assert db.read_complete(p.store)["missing"] == []
            assert p.view(now).dropped == {}
        assert p.bars(gone)[MON] == stored  # as stored, with its own time of availability
    full = db.read_meta(db.bars_path(p.store, gone))["full_at"]
    assert full > berlin(date(2026, 12, 28), 0, 0).isoformat()


def test_the_log_and_the_marker_name_it_and_say_nothing_is_to_be_done(tmp_path):
    p = Play(tmp_path)
    p.vendor.hidden = {"SPY": MON}
    code, said = p.job(berlin(MORNINGS[0], 3, 15))
    assert code == 0
    [line] = [x for x in said.splitlines() if "] SPY:" in x]
    assert "no longer serves the stored session(s) 2026-12-21" in line and "nothing to do" in line
    [m] = db.read_complete(p.store)["kept"]
    assert m["key"] == "SPY" and "2026-12-21" in m["reason"]


def test_a_repair_by_hand_does_not_take_it_either(tmp_path):
    """QA's step 2: the command the first version named."""
    p = Play(tmp_path)
    stored = p.bars("SPY")[MON]
    p.vendor.hidden = {"SPY": MON}
    now = berlin(MORNINGS[0], 7, 45)
    assert p.job(now)[0] == 0
    assert p.job(now, "--refresh", "--allow-shorter", "--symbols", "SPY")[0] == 0
    assert p.bars("SPY")[MON] == stored and p.view(now) is not None


def test_a_wrong_bar_that_alpaca_corrects_is_corrected_here_too(tmp_path):
    """D10-2 (round 3): kept is only what Alpaca no longer serves. A corrected bar replaces the stored one, at the next
    night's run and with the documented command (docs/ops/daily_bars.md)."""
    p = Play(tmp_path)
    wrong = p.bars("SPY")[MON][0]
    now = berlin(MORNINGS[0], 7, 45)
    assert p.job(now)[0] == 0 and p.bars("SPY")[MON][0] == wrong
    for f in ("o", "h", "l", "c", "vw"):
        p.vendor.rows["SPY"][f][p.days.index(MON)] *= 1.01
    assert p.job(now, "--refresh", "--symbols", "SPY")[0] == 0
    assert p.bars("SPY")[MON][0] == pytest.approx(wrong * 1.01)
    assert any(r["key"] == "SPY" and r["date"] == str(MON) and r["field"] == "c" for r in db.read_revisions(p.store))


def test_a_reference_that_only_lacks_the_new_bar_still_waits(tmp_path):
    """Kept is not made up: a session Alpaca never served stays missing and SPY's day is not decided."""
    p = Play(tmp_path)
    p.vendor.hidden = {"SPY": date(2026, 12, 22)}
    now = berlin(MORNINGS[0], 3, 15)
    assert p.job(now)[0] == 1 and date(2026, 12, 22) not in p.bars("SPY")
    assert "has no SPY bar" in p.loader.available(date(2026, 12, 22), now)
