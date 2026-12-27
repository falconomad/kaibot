"""Migration 0088 (17 Dec 2026): kb_health lists the trade-halt feed's health events (#1525 audit 6 D6-4:
`halt_feed_unknown`, `halt_feed_ok`, written by engine/__main__.halt_feed_step) and the shadow pre-open review's
alarm (A6-4 #1704: `preopen_shadow_failing`, written by live_daily._shadow_collect).

0084's kb_health, byte for byte, with only those types added at the end of the list; additive (no drop, delete or
truncate); it lists exactly the registry's HEALTH and the registry's PENDING is empty."""

from __future__ import annotations

import re
from pathlib import Path

from test_kb_health_0084_halt_events_sql import _kb_health
from test_kb_health_news_events_sql import _sql, _types

from kaibot.engine import event_names as en

ROOT = Path(__file__).resolve().parents[1]
M84 = ROOT / "migrations" / "0084_kb_health_halt_events.sql"
M88 = ROOT / "migrations" / "0088_kb_health_new_events.sql"
NEW = ("halt_feed_unknown", "halt_feed_ok", "preopen_shadow_failing")


def test_d6_4_0088_is_0084s_kb_health_with_only_the_new_types_added():
    old, new = _kb_health(M84), _kb_health(M88)
    assert _types(new) == _types(old) + list(NEW)
    head_old, tail_old = old.split("where type in (", 1)[0], old.split("order by ts desc limit 80", 1)[1]
    head_new, tail_new = new.split("where type in (", 1)[0], new.split("order by ts desc limit 80", 1)[1]
    assert (head_new, tail_new) == (head_old, tail_old)
    assert "revoke all on function public.kb_health() from public, anon;" in tail_new


def test_d6_4_0088_lists_exactly_the_registry():
    assert _types(_kb_health(M88)) == list(en.HEALTH_NAMES)[:-6]  # 0112 added the Mac's two at the end, 0128 four
    assert not set(NEW) & {e.name for e in en.PENDING}  # later events wait there for the next kb_health migration
    assert en.severity("halt_feed_unknown") == "warn" and en.severity("halt_feed_ok") == "info"


def test_d6_4_0088_is_additive_and_touches_only_kb_health():
    s = _sql(M88).lower()
    assert not re.search(r"\b(drop|truncate|delete from|update kaibot|alter table|insert into)\b", s)
    assert re.findall(r"create or replace function ([\w.]+)", s) == ["public.kb_health"]


def test_0088_starts_with_its_schema_level_guard():
    """#1519 (PR #1736): the level guard, with this file's number, is the first statement."""
    s = M88.read_text()
    g = s.index("do $kb_level$")
    assert s.index("create or replace function public.kb_health()") > g
    assert "if lvl > 88 then" in s and "'0088 is older than this database" in s
    assert not [ln for ln in s[:g].splitlines() if ln.strip() and not ln.startswith("--")]
