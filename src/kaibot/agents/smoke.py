"""Can each pinned model answer its tool? One tiny call per model through the real budget gateway (A6-2, #1512).

Run by hand after any change to `agents/gateway.py` or `config/llm.yaml` (and before the shadow review or the
daily note is switched on), outside market hours:

    python -m kaibot.agents.smoke --env <env file with the provider's API key and SUPABASE_SERVICE_KEY>
    python -m kaibot.agents.smoke --offline     # no network: checks each request against the API's documented refusals

Live, each call costs well under a cent and goes through the same ledger and caps as every other call
(purpose `smoke`). It prints one line per model: the tool mode sent, ok or the API's reason, and the cost. Exit code
1 when any model fails. `--offline` builds the same requests and runs them against `evalset.stub.answer_tool` (the
documented 400s: a forced tool on a model that refuses it, a strict schema with unsupported keywords).
"""

from __future__ import annotations

import argparse
import sys

from kaibot.agents.gateway import LLMConfig, build_request

PURPOSE = "smoke"
TOOL = {"name": "smoke_answer", "description": "Say that you can answer.",
        "input_schema": {"type": "object", "properties": {"ok": {"type": "boolean"},
                                                           "word": {"type": "string", "maxLength": 20}},
                         "required": ["ok", "word"], "additionalProperties": False}}
SYSTEM = "You are a connectivity check. Answer with the tool: ok true and one word."
USER = "Are you there?"


def models(cfg: LLMConfig) -> list[str]:
    return sorted(set(cfg.models.values()))


def offline(cfg: LLMConfig) -> list[tuple[str, str, str | None]]:
    """(model, tool mode, None or the 400 the API would give) for every pinned model, with no network."""
    from kaibot.agents.evalset.stub import FakeAPIError, answer_tool

    out = []
    for m in models(cfg):
        req, st = build_request(cfg, m, [{"type": "text", "text": SYSTEM}], USER, TOOL, 50, 10)
        try:
            answer_tool(req)
            out.append((m, st["tool_mode"], None))
        except FakeAPIError as e:
            out.append((m, st["tool_mode"], str(e)))
    return out


def live(gw) -> list[tuple[str, str, str | None, float]]:
    out = []
    for m in models(gw.cfg):
        rep: dict = {}
        r = gw.call(PURPOSE, m, SYSTEM, USER, TOOL, 300, 30, cache_system=False, report=rep)
        mode = (rep.get("request") or {}).get("tool_mode") or gw.cfg.mode_of(m)
        ok = r is not None and isinstance(r.data.get("ok"), bool)
        out.append((m, mode, None if ok else (rep.get("detail") or rep.get("reason") or "bad answer"),
                    float(rep.get("cost_usd") or 0.0)))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--env", default=None, help="env file with the provider's key and SUPABASE_SERVICE_KEY")
    ap.add_argument("--offline", action="store_true", help="no network: the documented refusals only")
    a = ap.parse_args(argv)
    cfg = LLMConfig.load()
    if a.offline:
        rows = [(m, mode, err, 0.0) for m, mode, err in offline(cfg)]
    else:
        from kaibot.agents.evalset.golden import _live_gateway

        rows = live(_live_gateway(a.env))
    for m, mode, err, cost in rows:
        print(f"{m:24s} {mode:12s} {'ok' if err is None else 'FAILED: ' + err}  ${cost:.5f}")
    return 1 if any(err is not None for _m, _mode, err, _c in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
