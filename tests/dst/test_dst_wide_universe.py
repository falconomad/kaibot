"""#849 (audit 3, 10C.7): the big book on the full S&P 500, as the daily store holds it.

The big-book world of #862 (the cash binds, invariant 15's independent size check) with the engine's daily view
built the way the live loader builds it: one column per company of the committed membership (714 companies, 500
current members), named by its STORE key (the 288 universe names plain; 225 current members as SYMBOL@ASOF; BNY,
MRSH and VMRK under their dated keys because their plain files are dead; SKYD under PSKY's key from before its
rename; WBD under a key whose bars stop with its merger; former members under keys without a bar in the window), the
point-in-time membership mask, and the live loader's own boundary (`live_daily.wide_boundary`: store keys to the
week's tickers, a sector for every member). The venue knows only the tickers that trade that week.

Invariant 16 (`Checker.ticker_side`, `quote_side`, `view_side`):

    16a every order that reaches the venue names a ticker it knows (no key, no delisted name, no old ticker)
    16b every quote request names only such tickers (one bad name fails Alpaca's whole request)
    16c every evening's view can trade only such tickers, gives every current member a sector, and has a column
        for every name the run holds (the next session finds what the last one bought)

The other invariants (1-15, the end state) hold unchanged. The plants show 16 can fail.
"""

from __future__ import annotations

import os

import pytest
import reach
from scenarios import quiet_in
from world import BOOK_NAMES, THANKSGIVING, World, run_scenario, run_seed, wide_plan, wide_universe

from kaibot.broker.protocol import is_ticker
from kaibot.engine.execution import PreSendGate
from kaibot.ingest import sp500_pit as pit

WIDE_SEEDS = int(os.environ.get("KAIBOT_DST_WIDE_SEEDS", "1"))
FIRST = int(os.environ.get("KAIBOT_DST_FIRST", "1"))
PLAN = wide_plan(1, THANKSGIVING)
D1, D2, _ = THANKSGIVING.sessions
KEEP = {**PLAN, D2: PLAN[D1]}  # a second decision keeps the book: the next evening's view must find every held name


def quiet_wide(plan=PLAN):
    return quiet_in(THANKSGIVING, plan, book=BOOK_NAMES, wide=True)


def test_the_world_is_the_full_membership_with_renamed_and_delisted_names():
    wu = wide_universe(THANKSGIVING)
    m = pit.Membership.load(today=wu.today)
    assert len(wu.keys) == len(m.spells) == 714
    keyed = [k for k in wu.keys if "@" in k and wu.ticker[k]]
    assert len([k for k in keyed if k.split("@")[0] in m.current() or wu.ticker[k] in m.current()]) >= 225
    assert wu.ticker["PSKY@2026-09-28"] == "SKYD" and wu.ticker["BNY@2026-11-05"] == "BNY"
    assert "BK" not in wu.keys and "EQR" not in wu.keys and "MMC" not in wu.keys  # dead plain files: not read
    gone = [k for k in wu.keys if wu.ticker[k] is None]
    assert len(gone) > 150 and "WBD@2026-09-28" in gone and wu.ends["WBD@2026-09-28"] == "2026-10-05"
    assert len(wu.tickers) == 505 and all(is_ticker(t) for t in wu.tickers)  # 500 members, 5 removed still trading


def test_a_quiet_wide_book_buys_renamed_and_keyed_members_under_their_tickers():
    w = World(quiet_wide(KEEP))
    res = w.run()
    assert res.ok, res.report()
    d1 = w.week.sessions[0]
    bought = [o["symbol"] for o in sorted(w.sim.orders.values(), key=lambda o: int(str(o["id"])[1:]))
              if o["side"] == "buy" and str(o["created_at"]).startswith(d1)]
    wanted = list(PLAN[d1])
    assert bought[:3] == ["SKYD", "BNY", "ACGL"] and bought == wanted[:len(bought)] and len(bought) < len(wanted)
    assert w.check.sized and w.check.sized[0] == (d1, len(bought))  # invariant 15 judged the send
    assert w.check.wide_orders >= len(bought) and w.check.wide_quotes >= 1
    evening, tradable, members, mapped = w.check.wide_views[-1]
    assert members == 500 and tradable > 450 and mapped >= 228 and len(w.check.wide_views) >= 2
    held = {s for s, q in w.check.fills_qty.items() if q > 0}
    assert {"SKYD", "BNY", "ACGL"} <= held  # and every later view found them (16c)


def _plant_old_ticker(mp):
    """The key's own first ticker instead of the company's ticker of the session (PSKY for SKYD, BK for BNY)."""
    mp.setattr(pit.Membership, "ticker_on", lambda self, c, d: self.ticker_periods(c)[0].symbol)


def _plant_no_sectors(mp):
    """The 27 Nov code's D-10: the 225 without a sector (each its own sector), traded anyway."""
    from kaibot.engine import daily_view

    real = daily_view.widen
    mp.setattr(daily_view, "widen", lambda data, ms, sectors, uni: {**real(data, ms, {}, uni), "no_sector": []})


def _plant_unstable_map(mp):
    """A map that is not a function of the store: on later evenings the renamed members keep their keys."""
    from kaibot.engine import daily_view

    real, seen = daily_view.widen, []

    def widen(data, ms, sectors, uni):
        seen.append(1)
        if len(seen) > 1:
            keep = {"PSKY@2026-09-28", "BNY@2026-11-05"}
            data.symbols = [s if s not in keep else s.replace("@", "@x") for s in data.symbols]
        return real(data, ms, sectors, uni)

    mp.setattr(daily_view, "widen", widen)


@pytest.mark.parametrize(("plant", "word"), [(_plant_old_ticker, "invariant 16c: the view of 2026-11-24 can trade"),
                                              (_plant_no_sectors, "invariant 16c: members"),
                                              (_plant_unstable_map, "invariant 16c: the view of 2026-11-25 has no")],
                         ids=["old_ticker", "no_sector", "unstable_map"])
def test_a_planted_mapping_bug_breaks_invariant_16(plant, word, monkeypatch):
    plant(monkeypatch)
    res = run_scenario(quiet_wide(KEEP))
    assert any(v.startswith(word) for v in res.violations), res.report()


def test_an_order_for_a_name_the_venue_does_not_know_breaks_16a(monkeypatch):
    """The 27 Nov code: a rule that ranks the view's names buys what the view calls them. Here the old-ticker plant
    and a decision that wants the name the bad map gave SKYD's column (PSKY): the order reaches the venue. Since 24 Dec
    2026 a buy without a quote is held (engine audit, A3), which stops it first: that rule is off here."""
    _plant_old_ticker(monkeypatch)
    real = PreSendGate.check

    def check(self, *a, **k):
        why = real(self, *a, **k)
        return None if why and "no price quote" in why else why

    monkeypatch.setattr(PreSendGate, "check", check)
    plan = {D1: ("PSKY", *PLAN[D1][1:])}
    res = run_scenario(quiet_wide(plan))
    assert any(v.startswith("invariant 16a: a buy order for 'PSKY'") for v in res.violations), res.report()


@pytest.mark.parametrize("seed", range(FIRST, FIRST + WIDE_SEEDS))
def test_the_invariants_hold_on_the_wide_book(seed):
    res = run_seed(seed, wide=True)
    reach.note(f"wide-{seed}", res)
    assert res.ok, res.report()
    assert res.stats["wide"]["orders"] > 0
