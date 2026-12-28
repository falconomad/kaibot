import pytest
from pydantic import BaseModel, ValidationError

from kaibot.agents import contracts
from kaibot.agents.contracts import Confidence, DropCause, JudgeVerdict, admissible
from kaibot.agents.room import MODELS


def v(**kw):
    base = dict(candidate_id="c1", verdict="allow", cause=DropCause.MACRO, confidence=Confidence.MEDIUM,
                invalidation="SPY loses VWAP", horizon_minutes=60)
    base.update(kw)
    return JudgeVerdict(**base)


def test_company_news_dip_is_never_admissible():
    assert not admissible(v(cause=DropCause.COMPANY_NEWS), "dip_reversal")
    assert admissible(v(), "dip_reversal")


def test_bad_verdict_rejected():
    with pytest.raises(ValidationError):
        v(verdict="buy_everything")


CASES = {
    "proposer": {"candidate_id": "c1", "thesis": "t", "cause": "macro",
                 "evidence": [{"id": "e1", "source": "s", "published_at": "2026-12-01"}]},
    "critic": {"candidate_id": "c1", "strongest_counter": "t", "cause": "macro"},
    "judge": {"candidate_id": "c1", "verdict": "allow", "cause": "macro", "confidence": "low", "invalidation": "x",
              "horizon_minutes": 60},
}


@pytest.mark.parametrize("role", CASES)
@pytest.mark.parametrize("extra", ["qty", "stop", "note"])
def test_an_answer_with_a_field_nobody_asked_for_is_refused_not_trimmed(role, extra):
    MODELS[role].model_validate(CASES[role])
    with pytest.raises(ValidationError):
        MODELS[role].model_validate({**CASES[role], extra: 1})


def test_the_evidence_inside_a_case_is_as_strict():
    case = CASES["proposer"]
    with pytest.raises(ValidationError):
        MODELS["proposer"].model_validate({**case, "evidence": [{**case["evidence"][0], "qty": 1}]})


def test_every_contract_of_the_agents_refuses_extra_fields():
    models = [m for m in vars(contracts).values()
              if isinstance(m, type) and issubclass(m, BaseModel) and m is not BaseModel]
    assert len(models) >= 8 and all(m.model_config.get("extra") == "forbid" for m in models)
