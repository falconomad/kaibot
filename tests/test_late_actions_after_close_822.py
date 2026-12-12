"""#822 (soak, seed 797355336; Product's decision of 12 Dec 2026): a corporate action the venue credits late is also
booked after the close, so the books converge in the evening without waiting for the next open. In the seed a
spin-off's parent fill was booked late and the venue's positions read was kept down for the whole last session;
the late retry ran only from the open-market tick, so the new shares were never booked. The action is applied as of
its ex-date: the session's `ledger_position` rows are written again with the parent marked at the
corporate-action-adjusted close (its close less the distribution the new shares carry), the value kept."""

from __future__ import annotations

from datetime import timedelta

from test_corporate_actions_engine import SPIN, Feed, Held
from test_failsafe_drills import DAY2, MD, QTY


def _spins(a):
    return [x for *_, x in a.eng.journal.entries(kinds=("spinoff",))]


def test_a_spin_off_credited_after_the_close_is_booked_that_evening_once_and_as_of_its_ex_date(tmp_path,
                                                                                            monkeypatch):
    a = Held(tmp_path, monkeypatch, Feed(SPIN))
    a.hold()  # 40 shares of B since DAY1
    a.ticks(a.open2, 0, 390)  # DAY2's session: the venue has credited nothing yet
    a.after_close(a.open2)
    assert _spins(a) == []  # point in time: nothing is booked before the venue shows it
    b = a.eng.ledger.book(a.rid)
    (close,) = [c for c in b.closes if c.session == DAY2]
    (pb,) = [p for p in close.positions if p["symbol"] == "B"]

    a.broker.spin_off("B", "BN", ratio=0.5, basis_share=0.25, day=DAY2)  # credited after the close
    a.clock.t += timedelta(minutes=10)  # the next closed-market pass, past LATE_RETRY_MIN
    a.eng.tick()
    (sp,) = _spins(a)
    assert sp["new_symbol"] == "BN" and sp["ex_date"] == DAY2 and sp["qty"] == 20
    assert b.sleeves[(MD, "BN")].qty == 20 and b.sleeves[(MD, "B")].qty == QTY
    assert a.eng.recon.check("t").diffs == []  # the books converged in the evening

    rows = {r["symbol"]: r for r in a.store.tables["ledger_position"]
            if r["session"] == DAY2 and r["run_id"] == a.rid}
    # the parent at the adjusted close: lower, and its value plus the new shares' is the close's value
    assert float(rows["B"]["mark"]) < float(pb["mark"])
    kept = float(rows["B"]["qty"]) * float(rows["B"]["mark"]) + float(rows["BN"]["qty"]) * float(rows["BN"]["mark"])
    assert abs(kept - QTY * float(pb["mark"])) < 0.01

    for _ in range(3):  # later passes never book it twice (the action's ref)
        a.clock.t += timedelta(minutes=10)
        a.eng.tick()
    assert len(_spins(a)) == 1 and b.sleeves[(MD, "BN")].qty == 20


def test_the_closed_market_retry_reads_the_venue_at_most_every_late_retry_minutes(tmp_path, monkeypatch):
    a = Held(tmp_path, monkeypatch, Feed(SPIN))
    a.hold()
    a.ticks(a.open2, 0, 390)
    a.after_close(a.open2)
    calls = []
    real = a.eng._late_actions
    monkeypatch.setattr(a.eng, "_late_actions", lambda m: (calls.append(m), real(m)))
    for _ in range(4):  # four passes a minute apart: within LATE_RETRY_MIN of the last read
        a.clock.t += timedelta(minutes=1)
        a.eng.tick()
    assert len(calls) == 0
    a.clock.t += timedelta(minutes=a.eng.LATE_RETRY_MIN)
    a.eng.tick()
    assert len(calls) == 1
