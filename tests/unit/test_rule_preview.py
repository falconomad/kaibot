"""#1619 (audit 7 B7-2): the rule preview's daily snapshot, written before the publisher.

What is proved, on the committed daily fixture:
- the ranking rebuilt from the snapshot's PLACES (the way migration 0086's kb_rule_preview rebuilds it, mirrored by
  `sql_ranking` below) is exactly the compiled rule's own ranking (`UserRule.signals` + `momentum.ranking`) for every
  signal and every pair of signals, on the S&P 500 view and on a hand-picked list taken out of it;
- the snapshot carries places only: no value, return, price or score (every row has exactly 0086's keys);
- nothing after the session is read: a view that goes past the session is refused, and the snapshot of a session
  is the same whether or not later rows exist;
- the publisher sends one call through the helper, never logs a trial, and a dry run sends nothing.
"""

from __future__ import annotations

import itertools
from datetime import date

import numpy as np
import pytest

from kaibot.engine import daily_report as dr
from kaibot.engine.daily import DailyData
from kaibot.engine.live_daily import as_of
from kaibot.evaluation import rule_preview as rp
from kaibot.strategies.momentum import ranking
from kaibot.strategies.user_rule import SIGNALS, UserRule


@pytest.fixture(scope="module")
def data():
    m, _ = dr.load_fixture(dr.FIXTURE)
    return DailyData.from_market(m)


def last_day(d: DailyData) -> date:
    return d.day(len(d.dates) - 1)


def rule(keys) -> UserRule:
    return UserRule(name="user_rule_1", signal_keys=tuple(keys), hold_top=5, keep_rank=10, cadence="monthly",
                    weekday=None, market_filter=False, universe_kind="sp500", symbols=(), prereg_sha256="0" * 64)


def sql_ranking(rows, keys, universe) -> list[str]:
    """kb_rule_preview's ranking in Python: each signal's place inside the universe as a share of the stocks that
    have it (worst = 1/n), the mean of two, a stock needs both; ties by pos."""
    u = [r for r in rows if universe(r)]
    share = []
    for key in keys:
        have = sorted((r for r in u if r[f"o_{key}"]), key=lambda r: -r[f"o_{key}"])
        share.append({r["symbol"]: (i + 1) / len(have) for i, r in enumerate(have)})
    both = [r for r in u if all(r["symbol"] in s for s in share)]
    score = {r["symbol"]: sum(s[r["symbol"]] for s in share) / len(share) for r in both}
    return [r["symbol"] for r in sorted(both, key=lambda r: (-score[r["symbol"]], r["pos"]))]


COMBOS = [(k,) for k in SIGNALS] + list(itertools.combinations(SIGNALS, 2))


@pytest.mark.parametrize("keys", COMBOS, ids=["+".join(c) for c in COMBOS])
def test_the_snapshot_rebuilds_the_rules_own_ranking_on_the_index(data, keys):
    rows, _ = rp.snapshot(data, None, last_day(data))
    view = data.view(len(data.dates) - 1)
    score, ok, _ = rule(keys).signals(view)
    want = [data.symbols[j] for j in ranking(score, ok)]
    assert want, "the fixture ranks some stocks"
    assert sql_ranking(rows, keys, lambda r: r["in_index"]) == want


@pytest.mark.parametrize("keys", [("mom_12_1",), ("calm", "near_high")])
def test_a_hand_picked_list_ranks_as_the_rule_would_inside_the_list(data, keys):
    rows, _ = rp.snapshot(data, None, last_day(data))
    view = data.view(len(data.dates) - 1)
    ok = np.asarray(view.ok(), dtype=bool)
    picked = {data.symbols[j] for j in np.flatnonzero(ok)[::3]}  # a list of every third stock
    sub = ok & np.array([s in picked for s in data.symbols])
    score, _, _ = rule(keys).signals(view)
    # the rule on the list alone: its own percentile ranks among the list (strategies/user_rule._pct_rank)
    r = rule(keys)
    ranks = [_pct(r._raw(k, view, sub), sub) for k in keys]
    s = ranks[0] if len(ranks) == 1 else (ranks[0] + ranks[1]) / 2.0
    want = [data.symbols[j] for j in ranking(s, sub)]
    assert sql_ranking(rows, keys, lambda x: x["list_ok"] and x["symbol"] in picked) == want


def _pct(x, among):
    from kaibot.strategies.user_rule import _pct_rank

    return _pct_rank(x, among)


def test_the_snapshot_holds_places_only(data):
    rows, on = rp.snapshot(data, None, last_day(data), names={data.symbols[0]: "Some Company"})
    assert isinstance(on, bool) and rows
    for r in rows:
        assert tuple(r) == rp.ROW_KEYS
        for k in SIGNALS:
            v = r[f"o_{k}"]
            assert v is None or (isinstance(v, int) and 1 <= v <= len(rows))
    for k in SIGNALS:  # each signal's places are 1..n, once each
        got = sorted(r[f"o_{k}"] for r in rows if r[f"o_{k}"])
        assert got == list(range(1, len(got) + 1))
    assert not any(any(w in key for w in ("price", "close", "ret", "score", "value")) for key in rp.ROW_KEYS)


def test_nothing_after_the_session_is_read(data):
    k = len(data.dates) - 40
    day = data.day(k)
    with pytest.raises(ValueError, match="nothing after the session"):
        rp.snapshot(data, None, day)
    a, _ = rp.snapshot(as_of(data, k), None, day)
    b, _ = rp.snapshot(as_of(data, k), as_of(data, k), day)  # the same stocks again as a "list": no duplicate
    assert [r["symbol"] for r in a] == [r["symbol"] for r in b]
    assert a == [r for r in b]


class FakeHelper:
    def __init__(self):
        self.calls = []

    def rpc(self, fn, args):
        self.calls.append((fn, args))
        if fn == "kb_helper_rule_preview_symbols":
            return []
        if fn == "kb_helper_rule_preview_publish":
            assert set(args) == {"p_as_of", "p_meta", "p_rows"} and set(args["p_meta"]) == {"market_on", "code_sha"}
            return {"published": True, "already": False, "stocks": len(args["p_rows"])}
        raise AssertionError(fn)


def test_publish_sends_one_snapshot_and_logs_no_trial(data, tmp_path, monkeypatch):
    from kaibot.evaluation import trials as trials_mod

    monkeypatch.setattr(trials_mod, "append", lambda *a, **k: pytest.fail("a preview never logs a trial"))
    s = FakeHelper()
    day = last_day(data)
    out = rp.publish(s, root=tmp_path, day=day, views=lambda d, syms: (data, None, {}, []), log=lambda *a: None)
    assert out["status"] == "published" and out["as_of"] == day.isoformat()
    assert [c[0] for c in s.calls] == ["kb_helper_rule_preview_symbols", "kb_helper_rule_preview_publish"]
    dry = FakeHelper()
    out = rp.publish(dry, root=tmp_path, day=day, views=lambda d, syms: (data, None, {}, []), dry_run=True,
                     log=lambda *a: None)
    assert out["status"] == "dry_run" and [c[0] for c in dry.calls] == ["kb_helper_rule_preview_symbols"]


def test_no_session_no_publish(tmp_path):
    s = FakeHelper()
    assert rp.publish(s, root=tmp_path, log=lambda *a: None) == {"status": "no_session"}
    assert s.calls == []


def test_the_engine_never_imports_the_preview():
    from pathlib import Path

    eng = Path(rp.ROOT) / "src" / "kaibot" / "engine"
    assert not [p.name for p in eng.rglob("*.py") if "rule_preview" in p.read_text()]
