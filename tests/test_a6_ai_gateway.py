"""Audit 6, area A (agents-ai): A6-1 forced tools on models that refuse them (#1511), A6-2 fakes that accepted
them (#1512), A6-3 the fingerprint without the request settings (#1513), A6-4 a failing shadow with no alarm and no
reason (#1514), A6-5 failed calls booked at $0 (#1515)."""

from datetime import date

import pytest
from fakes import FakeLLM, FakeStore

from kaibot.agents import preopen, preopen_shadow, smoke
from kaibot.agents import veto_prereg as vp
from kaibot.agents.evalset.stub import REFUSES_FORCED_TOOL, FakeAPIError, StubModel, answer_tool
from kaibot.agents.gateway import (
    PROVIDERS,
    Gateway,
    LLMConfig,
    api_reason,
    build_request,
    cost_of,
    from_env,
    make_client,
    strict_tool,
)
from kaibot.agents.preopen import ReviewOutcome

CFG = LLMConfig.load()
TOOL = {"name": "score", "description": "x",
        "input_schema": {"type": "object", "properties": {"s": {"type": "number", "minimum": 0, "maximum": 1},
                                                           "why": {"type": "string", "maxLength": 50}},
                         "required": ["s", "why"], "additionalProperties": False}}
SONNET, HAIKU = "claude-sonnet-5-5", "claude-haiku-5-5"


def gw(client, store=None, cfg=CFG):
    return Gateway(store or FakeStore(), client, cfg)


# ---------------------------------------------------------------- A6-1
def test_a6_1_sonnet_is_asked_with_auto_and_a_strict_tool_and_answers():
    llm = FakeLLM({"score": {"s": 0.5, "why": "ok"}})
    rep: dict = {}
    r = gw(llm).call("room", SONNET, "sys", "u", TOOL, 300, 10, report=rep)
    assert r is not None and r.data == {"s": 0.5, "why": "ok"}
    kw = llm.calls[0]
    assert kw["tool_choice"] == {"type": "auto"}
    t = kw["tools"][0]
    assert t["strict"] is True and t["name"] == "score"
    props = t["input_schema"]["properties"]
    assert "minimum" not in props["s"] and "maxLength" not in props["why"]  # strict mode refuses them (400)
    assert "at most 50 characters" in props["why"]["description"]  # still asked for in words
    assert kw["messages"][0]["content"].endswith("Answer only by calling the score tool, once, with your whole "
                                                 "answer. Write no other text.")
    assert kw["output_config"] == {"effort": "low"}
    assert rep["request"]["tool_mode"] == "auto_strict" and rep["request"]["strict"] is True


def test_a6_1_haiku_keeps_the_forced_tool():
    llm = FakeLLM({"score": {"s": 1, "why": "x"}})
    assert gw(llm).call("triage", HAIKU, "sys", "u", TOOL, 300, 10) is not None
    kw = llm.calls[0]
    assert kw["tool_choice"] == {"type": "tool", "name": "score"} and "strict" not in kw["tools"][0]
    assert kw["messages"][0]["content"] == "u" and "output_config" not in kw


def test_a6_1_every_pinned_model_sends_a_request_its_model_accepts():
    for model in set(CFG.models.values()):
        req, _ = build_request(CFG, model, [{"type": "text", "text": "s"}], "u", preopen.PREOPEN_TOOL, 100, 5)
        assert answer_tool(req) == preopen.PREOPEN_TOOL["name"], model
    assert all(err is None for _m, _mode, err in smoke.offline(CFG))


def test_a6_1_an_unlisted_model_defaults_to_the_mode_every_model_accepts():
    assert CFG.mode_of("claude-opus-5-5") == "auto_strict"
    assert CFG.mode_of(SONNET) == "auto_strict" and CFG.mode_of(HAIKU) == "forced"


def test_a6_1_every_agent_tool_can_go_strict():
    from kaibot.agents import daily_note, room
    from kaibot.agents.testwriter import core
    from kaibot.news import triage

    for t in [preopen.PREOPEN_TOOL, daily_note.NOTE_TOOL, triage.TOOL, core.TOOL, *room.TOOLS.values()]:
        st = strict_tool(t)
        assert st is not None, t["name"]
        answer_tool({"model": SONNET, "tools": [st], "tool_choice": {"type": "auto"}})  # no 400


def test_a6_1_an_answer_in_words_only_is_no_answer():
    llm = FakeLLM({"score": {"s": 1, "why": "x"}})
    real = llm.create

    def words(**kw):
        r = real(**kw)
        r.content, r.stop_reason = [type("T", (), {"type": "text", "text": "hello"})()], "end_turn"
        return r

    llm.create = words
    st, rep = FakeStore(), {}
    assert gw(llm, st).call("room", SONNET, "s", "u", TOOL, 300, 10, report=rep) is None
    assert rep["reason"] == "error" and "end_turn" in rep["detail"]
    row = st.tables["llm_call"][0]
    assert row["actual_usd"] == pytest.approx(cost_of(CFG.prices[SONNET], 800, 150))  # usage known: billed as read


def test_a6_1_the_shadow_review_answers_with_sonnet():
    llm = FakeLLM({preopen.PREOPEN_TOOL["name"]: lambda kw: {"session": "2026-12-18", "verdicts": []}})
    rev = preopen.GatewayReviewer(gw(llm))
    ch = rev(date(2026, 12, 18), [])
    assert ch.refused is None and ch.call["request"]["tool_mode"] == "auto_strict"


# ---------------------------------------------------------------- A6-2
def test_a6_2_the_fakes_refuse_a_forced_tool_for_sonnet():
    forced = {"model": SONNET, "tools": [TOOL], "tool_choice": {"type": "tool", "name": "score"},
              "messages": [{"role": "user", "content": "x"}], "system": [{"text": "s"}]}
    assert SONNET in REFUSES_FORCED_TOOL and HAIKU not in REFUSES_FORCED_TOOL
    with pytest.raises(FakeAPIError) as e:
        FakeLLM({"score": {"s": 1}}).create(**forced)
    assert e.value.status_code == 400
    with pytest.raises(FakeAPIError):
        StubModel().create(**forced)


def test_a6_2_a_sonnet_config_that_forces_the_tool_fails_in_the_tests():
    bad = LLMConfig(**{**CFG.__dict__, "tool_mode": {SONNET: "forced"}})
    st, rep = FakeStore(), {}
    assert gw(FakeLLM({"score": {"s": 1, "why": "x"}}), st, bad).call("room", SONNET, "s", "u", TOOL, 300, 10,
                                                                    report=rep) is None
    assert "HTTP 400" in rep["detail"] and "not supported for this model" in rep["detail"]
    assert smoke.offline(bad)[[m for m, *_ in smoke.offline(bad)].index(SONNET)][2] is not None


def test_a6_2_the_fakes_refuse_a_strict_schema_with_unsupported_keywords():
    with pytest.raises(FakeAPIError, match="maxLength|minimum|maximum"):
        answer_tool({"model": SONNET, "tools": [{**TOOL, "strict": True}], "tool_choice": {"type": "auto"}})


# ---------------------------------------------------------------- A6-3
def test_a6_3_the_fingerprint_covers_the_request_settings():
    fp = preopen.fingerprint(SONNET)
    assert fp == vp.FROZEN_FINGERPRINT and preopen.PROMPT_VERSION == "preopen-v2"
    for change in ({"tool_mode": {**CFG.tool_mode, SONNET: "auto"}},
                   {"request": {**CFG.request, SONNET: {"effort": "high"}}},
                   {"limits": {**CFG.limits, "preopen": {**CFG.limits["preopen"], "max_tokens": 5000}}},
                   {"provider": "other"}):
        assert preopen.fingerprint(SONNET, LLMConfig(**{**CFG.__dict__, **change})) != fp, change


def test_a6_3_the_amendment_is_written():
    from pathlib import Path

    text = (Path(__file__).resolve().parents[1] / "docs" / "prereg" / "preopen_negative_news_veto.md").read_text()
    assert "## Amendment 1" in text and vp.FROZEN_FINGERPRINT in text and "preopen-v2" in text


# ---------------------------------------------------------------- A6-4
def test_a6_4_the_record_holds_the_api_reason():
    llm = FakeLLM({preopen.PREOPEN_TOOL["name"]: {}})
    bad = LLMConfig(**{**CFG.__dict__, "tool_mode": {SONNET: "forced"}})
    ch = preopen.GatewayReviewer(gw(llm, cfg=bad))(date(2026, 12, 18), [])
    assert ch.refused == "error" and "HTTP 400" in ch.detail and ch.call["error"] == ch.detail


def test_a6_4_api_reason_reads_the_error_body():
    e = FakeAPIError(400, "invalid_request_error", "tool_choice: type tool and any are not supported for this model")
    assert api_reason(e) == ("FakeAPIError HTTP 400: invalid_request_error: tool_choice: type tool and any are not "
                             "supported for this model")
    assert api_reason(TimeoutError("read timed out")) == "TimeoutError: read timed out"


def _failed(session, error="no answer from the gateway (error: HTTP 400)"):
    rec = preopen_shadow.record(ReviewOutcome("invalid", date.fromisoformat(session), error=error), {}, {}, [], None)
    return {"strategy": "r1", "session": session, **rec}


def test_a6_4_the_alarm_rings_after_three_failures_in_a_row():
    desk = preopen_shadow.ShadowDesk(None, None, inline=True)
    outs = []
    for d in ["2026-12-14", "2026-12-15", "2026-12-16"]:
        desk._jobs[("r1", d)] = preopen_shadow._Job(0.0, result=_failed(d))
        outs.append(desk.collect("r1", date.fromisoformat(d)))
    assert [o["failures_in_a_row"] for o in outs] == [1, 2, 3]
    assert "alarm" not in outs[1] and "failed 3 sessions in a row" in outs[2]["alarm"]
    assert "HTTP 400" in outs[2]["alarm"]
    ev = preopen_shadow.alarm_event(outs[2])
    assert ev["failures_in_a_row"] == 3 and preopen_shadow.alarm_event(outs[1]) is None
    assert preopen_shadow.event_body(outs[2])["alarm"] == outs[2]["alarm"]
    assert preopen_shadow.status_block(outs[2], date(2026, 12, 16))["note"].startswith("ALARM:")


def test_a6_4_the_count_survives_a_restart_and_resets_on_done():
    hist = [{"payload": {"status": "failed"}}, {"payload": {"status": "skipped_budget"}},
            {"payload": {"status": "failed"}}, {"payload": {"status": "done"}}, {"payload": {"status": "failed"}}]
    assert preopen_shadow.streak(hist) == 2
    desk = preopen_shadow.ShadowDesk(None, None, inline=True, history=lambda rule: hist)
    desk._jobs[("r1", "2026-12-17")] = preopen_shadow._Job(0.0, result=_failed("2026-12-17"))
    out = desk.collect("r1", date(2026, 12, 17))
    assert out["failures_in_a_row"] == 3 and out["alarm"]
    assert preopen_shadow.next_streak(3, {"status": "done"}) == 0
    assert preopen_shadow.next_streak(3, {"status": "skipped_no_key"}) == 3


def test_a6_4_m3glue_reads_the_shadow_history_from_the_events():
    from kaibot.engine import m3glue

    seen = {}

    class S:
        def select(self, table, params):
            seen.update(table=table, **params)
            return []

    assert m3glue.make_shadow_history(S())("trend_momentum") == []
    assert seen["table"] == "event" and seen["type"] == "eq.multi_day_review_shadow"
    assert seen["payload->>strategy"] == "eq.trend_momentum" and seen["order"] == "ts.desc"


# ---------------------------------------------------------------- A6-5
def test_a6_5_a_timeout_is_booked_at_the_reservation_not_zero():
    st, rep = FakeStore(), {}
    llm = FakeLLM({"score": {"s": 1}}, fail={"score"})
    assert gw(llm, st).call("room", SONNET, "s", "u", TOOL, 700, 15, report=rep) is None
    row = st.tables["llm_call"][0]
    assert row["actual_usd"] > 0 and row["actual_usd"] == pytest.approx(rep["cost_usd"])
    assert "reserved worst case" in row["error"] and st.llm["open"] == {}
    assert st.llm["day"] == pytest.approx(rep["cost_usd"])


def test_a6_5_a_failed_preopen_charge_carries_the_settled_cost():
    llm = FakeLLM({preopen.PREOPEN_TOOL["name"]: {}}, fail={preopen.PREOPEN_TOOL["name"]})
    ch = preopen.GatewayReviewer(gw(llm))(date(2026, 12, 18), [])
    assert ch.refused == "error" and ch.cost_usd > 0


# ---------------------------------------------------------------- provider seam
def test_provider_is_selectable_and_claude_is_the_default():
    assert CFG.provider == "anthropic" and set(PROVIDERS) == {"anthropic"}
    other = LLMConfig(**{**CFG.__dict__, "provider": "gemini"})
    assert make_client({"ANTHROPIC_API_KEY": "k"}, other) is None  # not built: no client, every call None
    assert make_client({}, CFG) is None
    assert from_env(FakeStore(), {}).client is None
