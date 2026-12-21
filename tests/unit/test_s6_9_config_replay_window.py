"""S6-9 (#1596; Product, 21 Dec 2026): the config panel's what-if replay never reads the hold-out.

Its window is clamped to end before `config/holdout.yaml`'s `holdout_from` (2025-01-01), and every read is logged
with the window asked and the window read (`<data>/config_replay_reads.jsonl`). If the line cannot be written,
nothing is read. A window that starts inside the hold-out is refused, never shortened to nothing."""

from __future__ import annotations

import json
import sys
from datetime import date

import pytest

from kaibot.engine.config import ROOT
from kaibot.engine.userconfig import defaults
from kaibot.evaluation import holdout as ho
from kaibot.replay import config_replay as cr
from kaibot.risk.profiles import load_profiles

sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import run_config_replays  # noqa: E402

HOLDOUT_FROM = ho.load().start
CFG = {"market": "SPY", "sectors": {"XLK": ["AAA"]}}


class Stop(Exception):
    pass


def test_the_design_window_ends_before_the_hold_out_and_keeps_its_length():
    start, end = (date.fromisoformat(d) for d in cr.DESIGN)
    assert end < HOLDOUT_FROM == date(2025, 1, 1)
    assert (end - start).days >= 500  # about 17 months, as before (2025-02-01..2026-06-30)
    assert not ho.load().holds(end)


@pytest.mark.parametrize("asked,read", [
    (("2024-06-01", "2026-06-30"), ("2024-06-01", "2024-12-31")),
    (("2023-01-01", "2025-01-01"), ("2023-01-01", "2024-12-31")),
    (("2023-01-01", "2024-12-31"), ("2023-01-01", "2024-12-31")),
])
def test_a_window_reaching_the_hold_out_is_clamped_to_end_before_it(asked, read):
    assert cr.research_window(asked) == read


@pytest.mark.parametrize("asked", [("2025-01-01", "2026-06-30"), ("2025-02-01", "2026-06-30")])
def test_a_window_that_starts_inside_the_hold_out_is_refused(asked):
    with pytest.raises(cr.HoldoutWindow, match="hold-out"):
        cr.research_window(asked)


def _stub(monkeypatch, seen):
    def load_symbol(data_dir, sym, lo, end):
        seen.append(str(end))
        raise Stop

    monkeypatch.setattr(cr, "have_data", lambda *a: True)
    monkeypatch.setattr(cr, "load_symbol", load_symbol)


def test_every_read_is_logged_with_its_window_and_never_reaches_the_hold_out(tmp_path, monkeypatch):
    seen: list[str] = []
    _stub(monkeypatch, seen)
    rules = defaults(load_profiles()["balanced"], ["dip_reversal"])
    with pytest.raises(Stop):
        cr.replay_config(rules, CFG, tmp_path, set(), window=("2024-06-01", "2026-06-30"))
    assert seen and all(date.fromisoformat(d) < HOLDOUT_FROM for d in seen)
    (row,) = [json.loads(x) for x in (tmp_path / cr.READ_LOG).read_text().splitlines()]
    assert row["window_asked"] == ["2024-06-01", "2026-06-30"] and row["window_read"] == ["2024-06-01", "2024-12-31"]
    assert row["clamped"] is True and row["holdout_from"] == "2025-01-01" and row["holdout_read"] is False
    assert row["config_sha"] == rules.config_sha and row["ts"]
    with pytest.raises(Stop):
        cr.replay_config(rules, CFG, tmp_path, set())  # the default window: logged, not clamped
    rows = [json.loads(x) for x in (tmp_path / cr.READ_LOG).read_text().splitlines()]
    assert len(rows) == 2 and rows[1]["window_read"] == list(cr.DESIGN) and rows[1]["clamped"] is False


def test_no_log_line_no_read(tmp_path, monkeypatch):
    seen: list[str] = []
    _stub(monkeypatch, seen)
    (tmp_path / cr.READ_LOG).mkdir()  # the log cannot be appended
    with pytest.raises(cr.HoldoutWindow, match="could not be logged"):
        cr.replay_config(defaults(load_profiles()["balanced"], ["dip_reversal"]), CFG, tmp_path, set())
    assert seen == []


def test_the_trial_row_carries_the_window_read_and_no_hold_out_label(tmp_path):
    from fakes import FakeStore

    st = FakeStore()
    st.insert("run", {"id": 2, "level": "balanced", "status": "running"})
    st.insert("config", {"run_id": 2, "version": 1, "body": {}, "status": "applied"})
    st.insert("replay_job", {"run_id": 2, "config_version": 1, "status": "queued"})

    def fake_replay(rules, cfg, data_dir, fomc):
        return {"window": ["2023-08-01", "2024-12-31"], "trades": 1, "net_return_pct": 0.0, "t_stat_per_trade": 0.0,
                "daily_sharpe_ann": 0.0}

    run_config_replays.process(st, tmp_path, replay=fake_replay)
    (trial,) = st.tables["trial"]
    assert (trial["window_start"], trial["window_end"]) == ("2023-08-01", "2024-12-31")
    (row,) = [json.loads(x) for x in (tmp_path / "trials.jsonl").read_text().splitlines()]
    assert "holdout_read" not in row and row["window_end"] == "2024-12-31"
    assert run_config_replays.holdout_label(cr.DESIGN) == {}
