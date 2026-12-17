"""Audit 6 S6-35 (#1597): the proposer's weekly cap rested on the caller's own label and date, and the proposal id
was the ledger's row count, so a ledger put back to an earlier state handed out an id used before.

- the cap's week is the clock's (the day the proposal is logged), never the caller's `--date`;
- a `human:` proposal is uncapped only when a person types it (a terminal on stdin); from a script it counts
  against the same three a week;
- the id's counter is read from the registry too, so a ledger reset cannot hand out an id the registry already holds."""

from __future__ import annotations

import io
import sys
from datetime import date

import pytest

from kaibot.engine.config import ROOT
from kaibot.evaluation import proposals as pr
from kaibot.evaluation import trials

FAM = "cross_sectional_momentum"
TODAY = date(2026, 12, 14)


def test_s6_35_the_cap_counts_the_clocks_week_not_the_callers_date(tmp_path):
    led = tmp_path / "p.jsonl"
    for k in range(3):
        pr.intake(led, f"ret({100 + k}, 21)", proposer="model:x", family=FAM, on=TODAY, today=TODAY)
    with pytest.raises(pr.FormulaError, match="3 machine proposals already"):
        pr.intake(led, "ret(200, 21)", proposer="model:x", family=FAM, on=date(2026, 1, 5), today=TODAY)
    # a new week by the clock opens three more
    assert pr.intake(led, "ret(200, 21)", proposer="model:x", family=FAM, on=TODAY, today=date(2026, 12, 21))


def test_s6_35_a_human_label_from_a_script_is_capped(tmp_path):
    led = tmp_path / "p.jsonl"
    for k in range(3):
        pr.intake(led, f"ret({100 + k}, 21)", proposer="model:x", family=FAM, on=TODAY, today=TODAY)
    with pytest.raises(pr.FormulaError, match="not typed by a person"):
        pr.intake(led, "ret(201, 21)", proposer="human:agent", family=FAM, on=TODAY, today=TODAY, capped=True)
    row = pr.intake(led, "ret(201, 21)", proposer="human:owner", family=FAM, on=TODAY, today=TODAY, capped=False)
    assert row["capped"] is False and row["logged"] == TODAY.isoformat()
    # the script decides: no terminal on stdin (an agent, a pipe) means capped
    sys.path.insert(0, str(ROOT / "scripts"))
    import propose

    assert propose.capped_proposer("model:x", io.StringIO()) is True
    assert propose.capped_proposer("human:x", io.StringIO()) is True

    class Tty(io.StringIO):
        def isatty(self):
            return True

    assert propose.capped_proposer("human:x", Tty()) is False and propose.capped_proposer("model:x", Tty()) is True


def test_s6_35_an_id_is_never_handed_out_twice_after_the_ledger_goes_back(tmp_path):
    led, reg = tmp_path / "p.jsonl", tmp_path / "t.jsonl"
    for k in range(4):
        row = pr.intake(led, f"ret({100 + k}, 21)", proposer="human:o", family=FAM, on=TODAY, today=TODAY,
                        capped=False, registry=reg)
        trials.append(reg, {"trial_id": f"proposal_{row['id']}", "strategy": f"proposal_{row['id']}",
                            "variant": "proposal", "proposal_id": row["id"], "n_trials": 1,
                            "params": {"formula": row["canonical"]}})
    assert row["id"] == "p0004"
    led.write_text("".join(led.read_text().splitlines(True)[:3]))  # the ledger put back to main
    nxt = pr.intake(led, "vol(63)", proposer="human:o", family=FAM, on=TODAY, today=TODAY, capped=False, registry=reg)
    assert nxt["id"] == "p0005"
