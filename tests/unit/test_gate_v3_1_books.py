"""Gate v3.1, ticket 6.1 (#701, decision 18): book configurations are counted per book idea, B2 needs a deflated
test of the book's Sharpe over SPY's with N = those configurations, and a verdict says "hindsight" when an
amendment of the pre-registration came after the first logged run."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from kaibot.engine.config import ROOT
from kaibot.evaluation import gate_v3 as g3
from kaibot.evaluation import prereg as pr
from kaibot.evaluation.prereg import Prereg
from kaibot.evaluation.trials import Registry

GATE = g3.GateV3.load(ROOT)
IDX = pd.bdate_range("2017-05-01", "2024-12-31")
FINAL = {"engine": "simbroker", "cost_model": "v2", "data_repairs": True, "benchmark": "spy_total_return",
         "fill": "at_1550"}  # #876: decision 19 option B
RECORD = ROOT / "docs" / "decisions" / "18_gate_v3_1.md"


def spy(seed=16) -> pd.Series:
    return pd.Series(np.random.default_rng(seed).normal(0.0005, 0.011, len(IDX)), index=IDX)


def reg(counts: dict[str, int]) -> Registry:
    return Registry(tuple({"trial_id": f"{k}{i}", "strategy": k, "n_trials": 1, "ts": "2026-11-24T10:00:00+00:00"}
                          for k, n in counts.items() for i in range(n)), ("t",), 0)


def gate_with(books: dict) -> g3.GateV3:
    cfg = yaml.safe_load((ROOT / "config" / "gate_v3.yaml").read_text())
    cfg["books"] = books
    return g3.GateV3.from_bytes(yaml.safe_dump(cfg).encode())


def entry(idea=None) -> dict:
    out = {"components": ["index_core"], "sleeves": {}, "v3_declared": True}
    return {**out, "idea": idea} if idea else out


def b2(net, s, n):
    return g3.b2(GATE, net, s, intervals=False, configurations=n)


# ---------------------------------------------------------------- the record and the config


def test_the_record_pins_the_config_hash_and_cites_the_permission_and_the_audit():
    text = RECORD.read_text()
    sha = hashlib.sha256((ROOT / "config" / "gate_v3.yaml").read_bytes()).hexdigest()
    pinned = re.findall(r"config/gate_v3\.yaml sha256: `([0-9a-f]{64})`", text)
    assert pinned == [sha], "config/gate_v3.yaml changed: update the hash line of decision 18 with its reason"
    assert GATE.sha == sha and GATE.version == "3.1"
    assert "docs/decisions/18_gate_v3_1.md" in GATE.cfg["amended_by"]
    for phrase in ("#600", "25 Nov 2026, 17:11 CET", "full permission for Product to keep working without asking",
                   "Stage 6", "#701", "does not take it"):
        assert phrase in text, phrase


def test_b2_is_the_owners_goal_metric_and_the_chance_test_is_pre_declared():
    """Decision 24 (the owner, 8 Dec 2026) replaced gate v2 mark 2's branches with "beat SPY outright"."""
    assert GATE.cfg["book"]["b2_spy"] == {"statistic": "total_return_over_spy", "above_points": 0.0,
                                          "max_drawdown_vs_spy_max": 1.1}  # #1247: decision 24 s.8.3
    assert GATE.cfg["book"]["b2_chance"] == {"statistic": "sharpe_over_spy", "trials": "book_idea",
                                             "variance": "paired_bootstrap", "dsr_min": 0.90}


def test_a_bad_idea_name_fails_loudly():
    with pytest.raises(ValueError, match="idea must be a name"):
        gate_with({"b": entry("Not A Name")})


# ---------------------------------------------------------------- N per book idea


PUBLISHED = ROOT / "docs" / "research" / "results" / "gate_v3_rescore.json"
# A frozen example: the registry counts of the re-score of 25 Nov 2026. Decision 18 section 3 records the 12 of each
# book; the sleeve's rule and component stood beside them. The published file moves on with every book run (each
# adds its configurations), so its numbers are written nowhere in this file.
COUNTS_25_NOV_2026 = {"index_core": 12, "index_core_trend_momentum": 12, "trend_momentum": 26,
                      "trend_momentum_sleeve": 0}


def counted(counts: dict[str, int]) -> Registry:
    """A registry holding exactly these configurations per strategy (the `registry.by_strategy` of a re-score)."""
    return Registry(tuple({"trial_id": k, "strategy": k, "n_trials": v} for k, v in counts.items()), ("t",), 0)


def test_every_published_book_shows_the_n_its_idea_has_in_the_published_registry_counts():
    """The verification of #701 on whichever re-score is published: the N printed with each book, and the N its
    chance test was deflated by, is the registry's count for the book's idea. The count is derived, not written
    here: every results PR after a book run raises it (12 for each idea on 25 Nov 2026; on 27 Nov 18 for
    index_core after its 97% run, and 24 for index_core_trend_momentum after its 80% control and 97% runs). The
    registry is append-only, so no count falls below that of 25 Nov 2026."""
    pub = json.loads(PUBLISHED.read_text())
    counts = pub["registry"]["by_strategy"]
    assert pub["books"], "the published re-score lists no book, so no N was checked"
    for b in pub["books"]:
        where = f"{b['book']} at {b['index_cap']} ({b['report']})"
        derived = g3.book_configurations(GATE, b["book"], counted(counts))
        n = sum(counts.get(name, 0) for name in derived["books"])  # the registry's count, by plain addition
        assert derived["configurations"] == n, where
        assert b["gate_v3"]["book_configurations"] == derived, f"{where}: the published N is not the registry's"
        assert b["gate_v3"]["marks"]["b2"]["numbers"]["chance"]["configurations"] == n, \
            f"{where}: the chance test's N is not the registry's"
        least = max(1, sum(COUNTS_25_NOV_2026.get(name, 0) for name in derived["books"]))  # or the run itself
        assert n >= least, f"{where}: N = {n}, fewer than the {least} the registry held on 25 Nov 2026"


def test_the_registry_counts_of_25_nov_2026_give_both_book_ideas_n_12():
    """The pinned example of #701 (decision 18 sections 3 and 5): index_core had 12 configurations in two days, the
    27% and 80% caps, each the judged run and 5 neighbours. The sleeve's own trials are not the book's."""
    r = counted(COUNTS_25_NOV_2026)
    assert g3.book_configurations(GATE, "index_core", r) == {"idea": "index_core", "books": ["index_core"],
                                                              "configurations": 12}
    assert g3.book_configurations(GATE, "index_core_trend_momentum", r) == {
        "idea": "index_core_trend_momentum", "books": ["index_core_trend_momentum"], "configurations": 12}


def test_books_of_one_idea_share_n_and_an_unlogged_run_counts():
    gate = gate_with({"core_27": entry("core"), "core_97": entry("core"), "other": entry()})
    r = reg({"core_27": 6, "core_97": 6, "other": 3})
    assert g3.book_configurations(gate, "core_97", r)["configurations"] == 12
    assert g3.book_configurations(gate, "core_27", r, unlogged=6)["configurations"] == 18
    assert g3.book_configurations(gate, "other", r)["configurations"] == 3
    assert g3.book_configurations(gate, "core_27", None)["configurations"] is None


# ---------------------------------------------------------------- the chance test


def test_a_book_that_beats_spy_with_no_sharpe_gain_fails_the_chance_test():
    """1.2 x SPY on a rising draw: a higher total return than SPY's, so B2's mark holds, but its Sharpe is no
    higher than SPY's, so the chance test (gate v3.1) still fails B2."""
    s = pd.Series(np.random.default_rng(4).normal(0.0006, 0.011, len(IDX)), index=IDX)
    m = b2(1.2 * s, s, 1)
    assert m["numbers"]["beats_spy"] is True
    assert m["met"] is False and "deflated Sharpe over SPY's" in m["why"]


def test_more_configurations_raise_the_hurdle_and_can_turn_the_chance_test_off():
    s = spy(5)
    rng = np.random.default_rng(7)
    book = 0.6 * s + rng.normal(0.00012, 0.0015, len(IDX))  # a modest Sharpe gain over SPY
    one, many = b2(book, s, 1)["numbers"]["chance"], b2(book, s, 1000)["numbers"]["chance"]
    assert one["hurdle"] == 0.0 < many["hurdle"] and many["dsr"] < one["dsr"]
    assert one["sharpe_over_spy"] == pytest.approx(many["sharpe_over_spy"])


def test_without_n_b2_is_unknown_never_a_pass():
    s = spy(9)
    m = b2(0.6 * s + 0.0003, s, None)
    assert m["met"] is None and "cannot count N" in m["why"]


@pytest.mark.parametrize("seed", range(8))
def test_b2_never_holds_when_the_book_does_not_beat_spy(seed):
    """B2 holds only where its mark (decision 24: total return above SPY's) holds, chance test or not."""
    s = spy(100 + seed)
    rng = np.random.default_rng(seed)
    book = rng.uniform(0.3, 1.2) * s + rng.normal(rng.uniform(-0.0003, 0.0006), 0.002, len(IDX))
    for n in (1, 6, 12):
        m = b2(book, s, n)
        if m["met"] is True:
            assert m["numbers"]["beats_spy"] is True
        if not m["numbers"]["beats_spy"]:
            assert m["met"] is False


def test_the_book_report_lists_n_and_the_chance_test():
    s = spy(11)
    acc = g3.Account(0.6 * s + 0.0003, s, costs=pd.Series(0.00001, index=IDX), universe="point_in_time")
    gate = gate_with({"core_book": entry("core")})
    rep = g3.evaluate_book(gate, book="core_book", account=acc, sleeves={}, source=FINAL,
                           registry=reg({"core_book": 6}), first_run_at=datetime(2026, 11, 25, tzinfo=UTC),
                           as_of=datetime(2026, 12, 1, tzinfo=UTC), unlogged_configurations=6)
    assert rep["book_configurations"] == {"idea": "core", "books": ["core_book"], "configurations": 12}
    assert rep["marks"]["b2"]["numbers"]["chance"]["configurations"] == 12
    assert rep["gate_version"] == "3.1"
    text = g3.render_book(rep)
    assert "Chance test (gate v3.1)" in text and "N = 12 configurations of the idea `core`" in text


# ---------------------------------------------------------------- hindsight


def amended(log) -> Prereg:
    heads = tuple(h for h, _ in log)
    return Prereg("core_book", Path("docs/prereg/core_book.md"), "ab" * 32, "pre-registered", date(2026, 11, 20),
                  ("n1",), {}, datetime(2026, 11, 20, tzinfo=UTC), datetime(2026, 11, 20, tzinfo=UTC), (), heads,
                  tuple(log))


def test_an_amendment_committed_after_the_first_run_is_hindsight_in_the_verdict():
    p = amended([("## Amendment 1 (before)", datetime(2026, 11, 21, tzinfo=UTC)),
                 ("## Amendment 2 (after the 27% run)", datetime(2026, 11, 25, 17, tzinfo=UTC))])
    late = g3.hindsight(p, datetime(2026, 11, 24, tzinfo=UTC))
    assert [a["amendment"] for a in late] == ["## Amendment 2 (after the 27% run)"]
    assert g3.verdict_text("fail", late) == "fail, hindsight (Amendment 2 written after the first run)"
    assert g3.verdict_text("fail", []) == "fail"
    assert g3.hindsight(p, datetime(2026, 11, 26, tzinfo=UTC)) == []
    unknown = amended([("## Amendment 1 (no git)", None)])
    assert g3.hindsight(unknown, datetime(2026, 11, 26, tzinfo=UTC))[0]["committed_at"] is None


def test_the_first_logged_run_decides_not_the_time_of_the_run_being_judged():
    """A book script passes its own run time as `first_run_at`; an earlier logged run of the idea wins."""
    s = spy(12)
    acc = g3.Account(0.6 * s + 0.0003, s, costs=pd.Series(0.00001, index=IDX), universe="point_in_time")
    p = amended([("## Amendment 1 (a later cap)", datetime(2026, 11, 25, 17, tzinfo=UTC))])
    rep = g3.evaluate_book(gate_with({"core_book": entry()}), book="core_book", account=acc, sleeves={},
                           prereg=p, source=FINAL, registry=reg({"core_book": 6}),  # logged 24 Nov
                           first_run_at=datetime(2026, 11, 25, 18, tzinfo=UTC), as_of=datetime(2026, 12, 1, tzinfo=UTC))
    assert rep["verdict_text"].startswith(rep["verdict"] + ", hindsight (Amendment 1")
    assert "**Verdict: " + rep["verdict_text"] in g3.render_book(rep)


def test_index_core_amendment_4_is_hindsight_from_its_git_history():
    p = pr.load("index_core", ROOT)
    log = dict(p.amendment_log)
    head = next(h for h in p.amendments if h.startswith("## Amendment 4"))
    assert log[head] is not None and log[head].date() == date(2026, 11, 25)
    late = g3.hindsight(p, datetime(2026, 11, 24, 12, tzinfo=UTC))  # the first 27% run, #458
    names = [a["amendment"] for a in late]
    assert names[0] == head and all(n.startswith("## Amendment") for n in names)
    assert not any(n.startswith(("## Amendment 1 ", "## Amendment 2 ", "## Amendment 3 ")) for n in names)
    # 5: #705 (design_saw_holdout); 6: #710 (the 97% core, a consistency check decided after the 27% and 80% runs);
    # 7: decision 24 (B2 is "beat SPY outright", the owner on 8 Dec 2026)
    assert "hindsight (Amendments 4, 5, 6, 7 written after the first run)" in g3.verdict_text("fail", late)
    assert p.summary()["amendment_log"][3]["amendment"] == head


def test_without_git_a_pre_registration_has_no_amendment_times(tmp_path):
    d = tmp_path / "docs" / "prereg"
    d.mkdir(parents=True)
    src = (ROOT / "docs" / "prereg" / "index_core.md").read_text()
    (d / "index_core.md").write_text(src)
    p = pr.load("index_core", tmp_path, committed=False)
    assert p.amendments and all(t is None for _, t in p.amendment_log)
    assert len(g3.hindsight(p, datetime(2026, 11, 24, tzinfo=UTC))) == len(p.amendments)
    assert replace(p, amendment_log=()).amendment_log == ()
