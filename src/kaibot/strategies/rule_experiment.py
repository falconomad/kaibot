"""#1474 (decision 25 section 2 point 6 and section 4; the owner, 14 Dec 2026): only a rule that PASSED its own test
may run as a paper experiment.

`refusal(rule, request)` reads the stored rows the way migration 0083's `kaibot.rule_passed_refusal` does: the
rule (`kaibot.user_rule`: its `state`) and its test request (`kaibot.rule_test_request` of kind `test`: its `state`
and stored `result`). It answers None only when the rule is `tested`, its test is `done` and the stored result says
`"verdict": "passed"`; otherwise the reason (draft, queued, testing, could_not_run, did_not_pass, retired, no_result,
no_rule). A state written by hand (`experiment`, `passed`) or a flag carried with the rule is never enough.

#1565 (audit 6 S6-1; migration 0087's `rule_passed_refusal`): "passed" counts only when it was judged by verdict
rules 2 (S1 to S5 and gate v3's `final_requires`; the result says `"verdict_rules": 2`) and the rule's universe is
the point-in-time S&P 500. A "passed" written under the earlier rules (S1, S2 and S4 only) is refused as
`earlier_rules`, a hand-picked list as `hand_picked` (exploratory only: picked today, with hindsight).

No engine path starts a user rule today: the engine runs only registry rules, and `registry.may_run_on_paper` is
false for a name without an evidence row. When the engine side of the experiment is built, it calls `may_start`
before it starts one (and the guard on `kaibot.rule_experiment` refuses the row on the server as well). Paper only;
nothing here sets price, size, stop or exit.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

VERDICT_RULES = 2  # evaluation/rule_tests.VERDICT_RULES: the verdict rules a "passed" must have been judged by


def refusal(rule: Mapping[str, Any] | None, request: Mapping[str, Any] | None) -> str | None:
    """Why `rule` may not start as a paper experiment, or None when it passed its own test."""
    if not rule:
        return "no_rule"
    state = rule.get("state")
    if state == "retired":
        return "retired"
    if state == "draft":
        return "draft"
    if request is not None and request.get("kind", "test") != "test":
        request = None  # only the rule's own test counts (a final check is a later story)
    t_state = (request or {}).get("state")
    if state == "frozen" or request is None or t_state == "queued":
        return "queued"
    if state == "testing" or t_state == "running":
        return "testing"
    if t_state == "could_not_run":
        return "could_not_run"
    result = request.get("result")
    verdict = result.get("verdict") if isinstance(result, Mapping) else None
    if verdict is None:
        return "no_result"
    if verdict == "did_not_pass":
        return "did_not_pass"
    if verdict != "passed":
        return "no_result"
    if rule.get("universe_kind") != "sp500":
        return "hand_picked"
    if result.get("verdict_rules") != VERDICT_RULES or isinstance(result.get("verdict_rules"), bool):
        return "earlier_rules"
    if state == "tested" and t_state == "done":
        return None
    return "no_result"


def may_start(rule: Mapping[str, Any] | None, request: Mapping[str, Any] | None) -> bool:
    """True only for a rule that passed its own test (see `refusal`)."""
    return refusal(rule, request) is None
