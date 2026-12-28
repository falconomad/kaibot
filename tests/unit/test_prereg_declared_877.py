"""#877 (M26 12.8, audit 3 S-10): a pre-registration that config/gate_v3.yaml marks `v3_declared: true` must
declare its role, kind, family and candidate pool, and a control its S3 (or a book's B7) can score."""
from __future__ import annotations

import pytest
import yaml

from kaibot.engine.config import ROOT
from kaibot.evaluation import prereg

GATE = yaml.safe_load((ROOT / "config" / "gate_v3.yaml").read_text())
# A rule that is declared but waits for an amendment goes here: until that amendment is committed it must keep failing,
# so it cannot run as if declared. Decision 20's rule left the list with its Amendment 1 (24 Dec 2026).
AWAITING_AMENDMENT: set[str] = set()

FULL = """# Pre-registration: `r`

- **Rule:** r
- **Role:** sleeve
- **Kind:** selection
- **Family:** `fam`
- **Candidate pool:** every liquid index member of the day
- **Control** (S3): the exposure-matched random control drawn from the candidate pool, 2,000 runs
"""


def _declared():
    for body in GATE["families"].values():
        for rule, entry in body["rules"].items():
            if entry.get("v3_declared"):
                yield rule, entry, None
    for book, entry in GATE["books"].items():
        if entry.get("v3_declared"):
            yield book, entry, entry.get("sleeves") or {}


def test_a_full_declaration_has_no_problem():
    assert prereg.declaration_problems(FULL, {"v3_declared": True, "existing_control": "candidate_pool"}) == []


@pytest.mark.parametrize("drop", ["- **Role:**", "- **Candidate pool:**", "- **Control**"])
def test_a_declared_prereg_without_its_role_pool_or_control_fails(drop):
    text = "\n".join(ln for ln in FULL.splitlines() if not ln.startswith(drop))
    probs = prereg.declaration_problems(text, {"v3_declared": True, "existing_control": "candidate_pool"})
    assert probs, drop


def test_a_control_from_the_whole_universe_cannot_score_s3():
    probs = prereg.declaration_problems(FULL, {"v3_declared": True, "existing_control": "universe"})
    assert any("S3 cannot be scored" in p for p in probs)


def test_an_undeclared_rule_is_not_checked():
    assert prereg.declaration_problems("", {"v3_declared": False, "existing_control": "none"}) == []


def test_a_book_with_sleeves_declares_its_control_book():
    book = FULL.replace("**Role:** sleeve", "**Role:** book").replace("- **Control** (S3): the", "- the")
    assert prereg.declaration_problems(book, {"v3_declared": True}, book_sleeves={"s": 10.0})
    assert prereg.declaration_problems(book + "\nThe control book holds the budget in SPY.\n", {"v3_declared": True},
                                       book_sleeves={"s": 10.0}) == []
    assert prereg.declaration_problems(book, {"v3_declared": True}, book_sleeves={}) == []


@pytest.mark.parametrize("name,entry,sleeves", list(_declared()), ids=lambda x: x if isinstance(x, str) else "")
def test_every_committed_declared_prereg_declares_role_pool_and_control(name, entry, sleeves):
    text = (ROOT / "docs" / "prereg" / f"{name}.md").read_text()
    probs = prereg.declaration_problems(text, entry, book_sleeves=sleeves)
    if name in AWAITING_AMENDMENT:
        assert probs, f"{name} now declares everything: take it out of AWAITING_AMENDMENT (#877)"
    else:
        assert probs == [], f"{name}: {probs}"
