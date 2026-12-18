"""Migration 0084 (16 Dec 2026): kb_health lists the six health events that waited in the registry's PENDING, among
them #1201's trade-halt events (`buy_skipped_halted`, `sale_held_halted`).

0055's kb_health, byte for byte, with only those types added at the end of the list; additive (no drop, delete or
truncate); the registry's PENDING is empty again and HEALTH ends with them."""

from __future__ import annotations

import re
from pathlib import Path

from test_kb_health_news_events_sql import _sql, _types

from kaibot.engine import event_names as en

ROOT = Path(__file__).resolve().parents[1]
M55 = ROOT / "migrations" / "0055_kb_health_unregistered_event_alert.sql"
M84 = ROOT / "migrations" / "0084_kb_health_halt_events.sql"
NEW = ("multi_day_not_tradable", "multi_day_not_a_ticker", "account_restricted", "daily_bars_off_session",
       "buy_skipped_halted", "sale_held_halted")


def _kb_health(path: Path) -> str:
    s = _sql(path)
    i = s.index("create or replace function public.kb_health()")
    end = "grant execute on function public.kb_health() to authenticated;"
    return s[i:s.index(end) + len(end)]


def test_0084_is_0055s_kb_health_with_only_the_new_types_added():
    old, new = _kb_health(M55), _kb_health(M84)
    assert _types(new) == _types(old) + list(NEW)
    head_old, tail_old = old.split("where type in (", 1)[0], old.split("order by ts desc limit 80", 1)[1]
    head_new, tail_new = new.split("where type in (", 1)[0], new.split("order by ts desc limit 80", 1)[1]
    assert (head_new, tail_new) == (head_old, tail_old)
    assert "revoke all on function public.kb_health() from public, anon;" in tail_new


def test_0084_lists_exactly_the_registry_with_the_halt_events():
    listed = _types(_kb_health(M84))
    assert listed == list(en.HEALTH_NAMES)[:len(listed)]  # later kb_health migrations (0088) only add at the end
    assert listed[-2:] == ["buy_skipped_halted", "sale_held_halted"]
    assert {en.severity(n) for n in ("buy_skipped_halted", "sale_held_halted")} == {"warn"}


def test_0084_is_additive_and_touches_only_kb_health():
    s = _sql(M84).lower()
    assert not re.search(r"\b(drop|truncate|delete from|update kaibot|alter table|insert into)\b", s)
    assert re.findall(r"create or replace function ([\w.]+)", s) == ["public.kb_health"]
