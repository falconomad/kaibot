"""Nightly soak of 24 Dec 2026 (run 51494891696 on main 46a86c5): 2 of 1,752 seeds failed.

1. 16091833: the journal's disk failed in the pass that read "Flatten and stop";
   the command was closed with the error and the book was kept. Now it stays pending (`commands.NEVER_GIVEN_UP`; the
   cases one by one, without chance: tests/test_a8_r9_protective_command_error.py).
2. 16091797: the simulation's own: the prices of the last evening were held until the owner's word, which came after the
   last send. The buy that session would carry waits by design; the end-state check now excuses it, and only it."""

from __future__ import annotations

import nightstore
import world


def test_a_flatten_pressed_while_the_disk_fails_still_sells_everything():
    res = world.run_seed(16091833, book_loop=True)
    assert res.ok, res.report()


def _held():
    return world.run_seed(16091797, week=world.THANKSGIVING_NO_CALENDAR, book_loop=True, store=True)


def test_a_buy_that_waits_for_held_prices_is_no_violation():
    res = _held()
    assert res.ok, res.report()


def test_without_the_excuse_the_missing_buy_is_seen(monkeypatch):
    monkeypatch.setattr(nightstore.Nights, "unread_through", lambda self, day: False)
    res = _held()
    assert any("the latest decision wanted ('C',)" in v for v in res.violations), res.report()
