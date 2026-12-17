"""#1308 (follow-up of #1294, trend_momentum Amendment 12 item 6): on a forward split of a name whose plan buy is
still short, the carry-over sends nothing (Amendment 11 item 2), and must say why in `md_send.carry.skipped`. Before
the fix `LiveDaily._carry` returned before its split check: the post-split holding (20 x 3 = 60) is above the plan's
old-basis target (40). Seed 2797083314 (thanksgiving, book loop): C's 40 fills 20, then a 3-for-1 split before the
next session. Written before the fix."""

from __future__ import annotations

import world
from world import THANKSGIVING, run_seed

from kaibot.engine import live_daily as ld

SPLIT_WHY = ("split today", "split since the decision")


def test_a_forward_split_of_a_short_buy_journals_the_carry_skip(monkeypatch):
    notes: list[dict] = []
    real = ld.LiveDaily._carry

    def seen(self, *a, **kw):
        out, note = real(self, *a, **kw)
        notes.append(dict(note or {}))
        return out, note

    monkeypatch.setattr(ld.LiveDaily, "_carry", seen)
    monkeypatch.setattr(world, "SEED_EVENTS_SHARE", 0.0)  # audit 6 T-3 (#1684): this seed's case, without its events
    res = run_seed(2797083314, week=THANKSGIVING, book_loop=True)
    assert res.ok, res.report()
    skips = [n["skipped"].get("C") for n in notes if n.get("skipped")]
    assert any(w in SPLIT_WHY for w in skips), notes
