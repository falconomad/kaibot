"""The only door to Claude (story S32). Every call:

1. estimates its worst case (input tokens over-estimated from the text, plus max_tokens of output),
2. reserves that amount in Postgres (kaibot.llm_reserve, under a row lock: no process can overspend),
3. calls the API with a hard timeout and one answer tool (structured output only), asked for the way the model
   accepts (`tool_mode` in config/llm.yaml, A6-1 #1511: forced where the model allows it, otherwise `auto` with the
   tool marked strict and a line asking for the tool),
4. settles the actual cost from the response's usage (kaibot.llm_settle), even when the call fails. A call that
   failed before any usage was read (a timeout, a dropped connection, an API error) is settled at its reserved
   worst case (A6-5 #1515): the ledger never books $0 for a request it cannot prove cost nothing.

If the reservation is refused, the key is missing, or anything goes wrong, the caller gets None and must fall back
to the rules-only path (fail closed). This module is the only place in Kaibot that imports `anthropic`.

Provider (A6-1 follow-up, owner 17 Dec 2026: the AI helpers move to another provider on 7 Jan): `provider` in
config/llm.yaml picks the client (`PROVIDERS`), Claude (`anthropic`) by default. A new provider is one adapter class
with `create(**kwargs)` that takes the request this module builds (Anthropic Messages shape: model, max_tokens,
system, messages, tools, tool_choice, timeout, optional output_config) and returns an object shaped like the
Anthropic response (`content` with a `tool_use` block named after the tool, `usage` with input/output tokens,
`model`, `id`). Everything else (ledger, caps, settle, validation of the answer by the callers) stays as it is.
An unknown or unbuilt provider gives no client: every call answers None (fail closed).

Caps (#309, sized to the stakeholder's $200 of API credit): $1 a day, $20 a month alert, $25 a month hard, and $150
in all (lifetime). `CEILINGS` are the most config/llm.yaml may set: a larger value there is cut to the ceiling
(tighten-only). The lifetime total is the sum of `kaibot.budget_day`, which keeps one row per ET day and is never
pruned. Before each reservation the gateway reads the spend of the days BEFORE this month (fixed for the whole month)
and hands `llm_reserve` the monthly cap min(monthly hard, lifetime cap - spend before this month). The reservation's
row lock then holds both caps at once, so no new table, column or function is needed. A ledger that cannot be read
refuses the call (fail closed).

#319: the lifetime cap is one cap across every AI dollar: the engine's LLM ledger and the dashboard's stock summaries
(`kaibot.summary_call`, #312). With migration 0026 the gateway reads both with `kaibot.ai_spend` and reserves with
`kaibot.llm_reserve_lifetime`, which checks the combined total again inside the same row lock that
`kb_summary_reserve` takes, so the two sides cannot overspend it together. Without 0026 it reads the two tables and
cuts the monthly cap by the summaries' spend (checked at the read, not under the lock).
"""

from __future__ import annotations

import json
import logging
import math
import time
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Protocol

import yaml

from kaibot.common import switches  # M10 1.23 (#448)

log = logging.getLogger("kaibot.llm")
# #309: the most config/llm.yaml may set (tighten-only). Sized to $200 of credit: $150 lifetime leaves $50 spare.
CEILINGS = {"daily_soft_usd": 1.0, "monthly_alert_usd": 20.0, "monthly_hard_usd": 25.0, "lifetime_hard_usd": 150.0}
LEDGER_MAX_ROWS = 1000  # PostgREST's default max-rows: a ledger read that comes back this long may be cut, so refuse
ROOT = Path(__file__).resolve().parents[3]
CHARS_PER_TOKEN = 3.0  # deliberately low (real English is ~4): over-estimating input keeps reservations safe

# A6-1 (#1511): how the one answer tool is asked for. Anthropic's tool-use page ("Implement tool use", read 17 Dec
# 2026): "Claude Fable 5.2, Claude Mythos 5.2, Claude Opus 5.5, Claude Sonnet 5.5, Claude Fable 5.1, and Claude
# Mythos 5.1: `any` and `tool` return a 400 error"; the replacement it gives is "`auto` with strict tool use to
# guarantee schema-valid tool inputs ... Prompting still influences which tool `auto` picks." Haiku 5.5 accepts a
# forced tool ("a forced call skips thinking").
#   forced       tool_choice {"type": "tool"}: only for models that accept it
#   auto_strict  tool_choice {"type": "auto"}, the tool sent with `strict: true` (schema cut to the subset strict
#                mode supports; the caller's pydantic contract still checks every bound) and AUTO_LINE in the user
#                message. Falls back to `auto` when the schema is too complex for strict mode.
#   auto         tool_choice {"type": "auto"} and AUTO_LINE, tool not strict
TOOL_MODES = ("forced", "auto_strict", "auto")
DEFAULT_TOOL_MODE = "auto_strict"
AUTO_LINE = "\n\nAnswer only by calling the {name} tool, once, with your whole answer. Write no other text."
# Structured outputs, "JSON Schema limitations" (read 17 Dec 2026): not supported in strict schemas are numerical
# constraints (minimum, maximum, multipleOf), string constraints (minLength, maxLength), array constraints beyond
# minItems 0 or 1, additionalProperties other than false (it "must be set to false for objects"), oneOf, not and
# recursive schemas; "If you use an unsupported feature, you'll receive a 400 error". Patterns are dropped too (only
# simple ones compile). Limits: 24 optional parameters and 16 union-typed parameters across the strict schemas.
_STRICT_DROP = frozenset({"minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf", "minLength",
                          "maxLength", "maxItems", "pattern", "uniqueItems", "minProperties", "maxProperties",
                          "patternProperties", "propertyNames", "contains"})
_STRICT_LITERAL = frozenset({"default", "enum", "const", "examples", "description", "title"})
_STRICT_FORMATS = frozenset({"date-time", "time", "date", "duration", "email", "hostname", "uri", "ipv4", "ipv6",
                             "uuid"})
STRICT_MAX_OPTIONAL, STRICT_MAX_UNIONS = 24, 16
_HINTS = {"maxLength": "at most {v} characters", "minLength": "at least {v} characters",
          "maxItems": "at most {v} items", "minItems": "at least {v} items", "minimum": "at least {v}",
          "maximum": "at most {v}",
          "exclusiveMinimum": "above {v}", "exclusiveMaximum": "below {v}", "pattern": "must match {v}"}


@dataclass(frozen=True)
class Price:
    input: float
    output: float
    cache_read: float
    cache_write: float
    max_prompt_tokens: int | None = None


MIN_TTL_S, TTL_MARGIN_S = 120, 30


def _price_ok(p: Price) -> bool:
    try:
        vals = [float(p.input), float(p.output), float(p.cache_read), float(p.cache_write)]
    except (TypeError, ValueError):
        return False
    return all(math.isfinite(v) for v in vals) and vals[0] > 0 and vals[1] > 0 and min(vals) >= 0


@dataclass(frozen=True)
class LLMConfig:
    daily_soft_usd: float
    monthly_alert_usd: float
    monthly_hard_usd: float
    reservation_ttl_s: int
    models: dict[str, str]
    prices: dict[str, Price]
    limits: dict[str, dict]
    lifetime_hard_usd: float = CEILINGS["lifetime_hard_usd"]
    provider: str = "anthropic"  # PROVIDERS key; Claude by default
    tool_mode: dict = field(default_factory=dict)  # model -> forced | auto_strict | auto (A6-1); default auto_strict
    request: dict = field(default_factory=dict)  # model -> extra request settings (A6-1): {effort: low|medium|high}

    def __post_init__(self):  # tighten-only, however the config was built
        for k, top in CEILINGS.items():
            v = float(getattr(self, k))
            if math.isnan(v) or v < 0:  # NaN or negative: no spend at all
                v = 0.0
            object.__setattr__(self, k, min(v, top))
        # A6-13 (#1587): an open reservation must count for at least as long as the longest call can run, or a short
        # TTL lets the caps forget calls still in flight; never below MIN_TTL_S either
        longest = max([float(v.get("timeout_s") or 0) for v in (self.limits or {}).values() if isinstance(v, dict)]
                      + [0.0])
        try:
            ttl = float(self.reservation_ttl_s)
        except (TypeError, ValueError):
            ttl = 0.0
        floor = max(MIN_TTL_S, math.ceil(longest) + TTL_MARGIN_S)
        object.__setattr__(self, "reservation_ttl_s", int(max(ttl, floor)) if math.isfinite(ttl) else floor)
        # A6-13: a price of zero (or below, or not a number) would make every reservation nearly free and switch
        # the caps off; such a model has no price, and the gateway refuses to call it (fails closed)
        object.__setattr__(self, "prices", {m: pr for m, pr in (self.prices or {}).items() if _price_ok(pr)})

    @classmethod
    def load(cls, path: Path = ROOT / "config" / "llm.yaml") -> LLMConfig:
        raw = yaml.safe_load(Path(path).read_text())
        b = raw["budget"]
        return cls(float(b["daily_soft_usd"]), float(b["monthly_alert_usd"]), float(b["monthly_hard_usd"]),
                   int(b["reservation_ttl_s"]), dict(raw["models"]),
                   {m: Price(**p) for m, p in raw["prices"].items()}, dict(raw["limits"]),
                   float(b.get("lifetime_hard_usd", CEILINGS["lifetime_hard_usd"])),
                   str(raw.get("provider") or "anthropic"), dict(raw.get("tool_mode") or {}),
                   {m: dict(v or {}) for m, v in (raw.get("request") or {}).items()})

    def mode_of(self, model: str) -> str:
        """How the answer tool is asked for with `model` (A6-1). Unknown or unlisted: `auto_strict`, the mode every
        model accepts (Anthropic tool-use docs, read 17 Dec 2026)."""
        m = self.tool_mode.get(model, DEFAULT_TOOL_MODE)
        return m if m in TOOL_MODES else DEFAULT_TOOL_MODE


@dataclass
class LLMResult:
    data: dict  # the answer tool's input (validated by the caller against its pydantic contract)
    cost_usd: float
    latency_ms: int
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    model: str
    served_model: str | None = None  # M12 3.9 (#471): the model the API says answered (resp.model), as recorded
    response_id: str | None = None


class Client(Protocol):  # the subset of anthropic.Anthropic used here (a fake implements it in tests)
    def create(self, **kwargs) -> Any: ...


def estimate_tokens(*texts: str) -> int:
    return int(sum(len(t) for t in texts) / CHARS_PER_TOKEN) + 50


def cost_of(price: Price, inp: int, out: int, cache_read: int = 0, cache_write: int = 0) -> float:
    """Anthropic bills uncached input, cache reads and cache writes separately."""
    return (inp * price.input + out * price.output + cache_read * price.cache_read
            + cache_write * price.cache_write) / 1e6


def _strictify(s: Any) -> Any:
    if isinstance(s, list):
        return [_strictify(x) for x in s]
    if not isinstance(s, dict):
        return s
    out: dict = {}
    hints = []
    for k, v in s.items():
        if k in _STRICT_DROP or (k == "minItems" and v not in (0, 1)) or (k == "format" and v not in _STRICT_FORMATS):
            if k in _HINTS:
                hints.append(_HINTS[k].format(v=v))
            continue
        if k in _STRICT_LITERAL:
            out[k] = v
        elif k in ("properties", "$defs", "definitions") and isinstance(v, dict):
            out[k] = {n: _strictify(x) for n, x in v.items()}
        else:
            out[k] = _strictify(v)
    if out.get("type") == "object" or "properties" in out:
        out["additionalProperties"] = False
    if hints:  # the bound the API no longer enforces is still asked for in words (and checked by the caller)
        out["description"] = (str(out.get("description") or "") + f" ({'; '.join(hints)})").strip()
    return out


def _strict_problem(schema: dict) -> str | None:
    """Why `schema` (already cut by `_strictify`) cannot be sent strict, or None."""
    optional = unions = 0
    stack: list = [schema]
    while stack:
        s = stack.pop()
        if isinstance(s, list):
            stack.extend(s)
            continue
        if not isinstance(s, dict):
            continue
        if "oneOf" in s or "not" in s:
            return "oneOf/not"
        if "anyOf" in s and ("type" in s or "properties" in s):
            return "anyOf beside type/properties"
        props = s.get("properties")
        if isinstance(props, dict):
            req = set(s.get("required") or [])
            optional += sum(1 for n in props if n not in req)
            unions += sum(1 for p in props.values() if isinstance(p, dict)
                          and ("anyOf" in p or isinstance(p.get("type"), list)))
        for k, v in s.items():
            if k in ("properties", "$defs", "definitions") and isinstance(v, dict):
                stack.extend(v.values())
            elif k not in _STRICT_LITERAL:
                stack.append(v)
    if optional > STRICT_MAX_OPTIONAL:
        return f"{optional} optional parameters (limit {STRICT_MAX_OPTIONAL})"
    if unions > STRICT_MAX_UNIONS:
        return f"{unions} union-typed parameters (limit {STRICT_MAX_UNIONS})"
    return None


def strict_tool(tool: dict) -> dict | None:
    """`tool` as a strict tool (A6-1): its schema cut to the subset strict mode accepts, `additionalProperties:
    false` on every object, `strict: true`. None when the schema cannot be strict (sent as a plain `auto` tool)."""
    schema = _strictify(tool.get("input_schema") or {})
    if _strict_problem(schema):
        return None
    return {**tool, "input_schema": schema, "strict": True}


def request_settings(cfg: LLMConfig, model: str, tool: dict, max_tokens: int) -> dict:
    """Everything about HOW a call is sent apart from its text (A6-3 #1513): provider, tool mode, whether the tool
    went strict, max_tokens and the per-model extra settings. The pre-open review's fingerprint hashes it, and the
    review records it in `Charged.call`."""
    mode = cfg.mode_of(model)
    strict = mode == "auto_strict" and strict_tool(tool) is not None
    if mode == "auto_strict" and not strict:
        mode = "auto"
    extra = dict(cfg.request.get(model) or {})
    return {"provider": cfg.provider, "tool_mode": mode, "strict": strict, "max_tokens": int(max_tokens),
            "effort": extra.get("effort"), "auto_line": AUTO_LINE if mode != "forced" else None}


def build_request(cfg: LLMConfig, model: str, system_blocks: list, user: str, tool: dict, max_tokens: int,
                  timeout_s: float) -> tuple[dict, dict]:
    """(the request for `Client.create`, its `request_settings`)."""
    st = request_settings(cfg, model, tool, max_tokens)
    if st["tool_mode"] == "forced":
        t, choice = tool, {"type": "tool", "name": tool["name"]}
    else:
        t = strict_tool(tool) if st["strict"] else tool
        choice, user = {"type": "auto"}, user + AUTO_LINE.format(name=tool["name"])
    req = {"model": model, "max_tokens": max_tokens, "system": system_blocks,
           "messages": [{"role": "user", "content": user}], "tools": [t], "tool_choice": choice, "timeout": timeout_s}
    if st["effort"]:
        req["output_config"] = {"effort": st["effort"]}
    return req, st


def api_reason(e: BaseException) -> str:
    """The API's own reason for a failed call, short (A6-4 #1514): exception type, HTTP status, the error's type and
    message. Never the prompt."""
    status = getattr(e, "status_code", None)
    body = getattr(e, "body", None)
    err = body.get("error") if isinstance(body, dict) else None
    if isinstance(err, dict) and err.get("message"):
        msg = f"{err.get('type') or 'error'}: {err.get('message')}"
    else:
        msg = str(e)
    head = type(e).__name__ + (f" HTTP {status}" if isinstance(status, int) else "")
    return f"{head}: {msg}"[:200]


class AnthropicClient:
    """Thin adapter so tests never need the SDK or a key."""

    def __init__(self, api_key: str):
        import anthropic  # the only anthropic import in the codebase

        self._c = anthropic.Anthropic(api_key=api_key, max_retries=0)

    def create(self, **kwargs):
        return self._c.messages.create(**kwargs)


# Provider seam: name -> (the env var holding its key, the client class). Only Claude is built; a Gemini adapter
# (owner, 7 Jan 2027) is added here with prices and tool_mode for its models in config/llm.yaml.
PROVIDERS: dict[str, tuple[str, Any]] = {"anthropic": ("ANTHROPIC_API_KEY", AnthropicClient)}


def make_client(env: dict, cfg: LLMConfig | None = None) -> Client | None:
    """The configured provider's client, or None (no key, or a provider that is not built: fail closed)."""
    name = (cfg or LLMConfig.load()).provider
    spec = PROVIDERS.get(name)
    if spec is None:
        log.error("LLM provider %r is not built: no client, every call answers None", name)
        return None
    key = env.get(spec[0]) or ""
    return spec[1](key) if key else None


def _missing(e: Exception) -> bool:
    """A database function that does not exist yet (PostgREST PGRST202 / 404; KeyError in the fakes)."""
    return isinstance(e, KeyError) or "PGRST202" in str(e) or "-> 404" in str(e)


def _et_today() -> date:
    from zoneinfo import ZoneInfo

    return datetime.now(ZoneInfo("America/New_York")).date()


class Gateway:
    def __init__(self, store, client: Client | None, cfg: LLMConfig | None = None, clock=time.monotonic,
                 today=_et_today):
        self.store, self.client, self.cfg, self.clock = store, client, cfg or LLMConfig.load(), clock
        self.today = today  # the ET date (the ledger's day and month are ET, as in kaibot.llm_reserve)

    @property
    def enabled(self) -> bool:
        return self.client is not None

    def lifetime(self) -> dict:
        """#309 / #319: {'before_month', 'summaries', 'lifetime', 'monthly_cap', 'via'}: every AI dollar ever spent, the
        engine's LLM calls (`kaibot.budget_day`) and the dashboard's stock summaries (`kaibot.summary_call`, settled
        calls at their cost, open ones at their reservation). `monthly_cap` = min(monthly hard, lifetime cap - LLM
        spend before this month - summaries): handed to the reservation and llm_budget_state as their monthly cap.
        Read with `kaibot.ai_spend` (migration 0026); on a database without it, from the two tables. Raises when the
        ledgers cannot be read in full; callers fail closed."""
        try:
            sp = self.store.rpc("ai_spend", {})
            before, summ, llm = (float(sp["llm_before_month"]), float(sp["summaries"]), float(sp["llm"]))
            via = "ai_spend"
        except Exception as e:
            if not _missing(e):
                raise
            before, llm = self._llm_ledger()
            summ, via = self._summary_ledger(), "tables"
        cap = max(0.0, min(self.cfg.monthly_hard_usd, self.cfg.lifetime_hard_usd - before - summ))
        return {"before_month": round(before, 6), "summaries": round(summ, 6), "lifetime": round(llm + summ, 6),
                "monthly_cap": round(cap, 6), "via": via}

    def _llm_ledger(self) -> tuple[float, float]:
        rows = self.store.select("budget_day", {"select": "day,spent_usd", "spent_usd": "gt.0",
                                                "order": "day.asc", "limit": str(LEDGER_MAX_ROWS)})
        if not isinstance(rows, list) or len(rows) >= LEDGER_MAX_ROWS:
            raise ValueError("budget ledger unreadable or too long to read in one page")
        m0 = self.today().replace(day=1).isoformat()
        before = sum(float(r.get("spent_usd") or 0) for r in rows if str(r.get("day")) < m0)
        return before, sum(float(r.get("spent_usd") or 0) for r in rows)

    def _summary_ledger(self) -> float:
        rows = self.store.select("summary_call", {"select": "actual_usd,reserved_usd", "order": "id.asc",
                                                  "limit": str(LEDGER_MAX_ROWS)})
        if not isinstance(rows, list) or len(rows) >= LEDGER_MAX_ROWS:
            raise ValueError("summary ledger unreadable or too long to read in one page")
        return sum(float(r["actual_usd"] if r.get("actual_usd") is not None else (r.get("reserved_usd") or 0))
                   for r in rows)

    def state(self) -> dict:
        """{'day', 'month', 'state': ok|rules_only|no_entries, 'alert', 'lifetime', 'lifetime_cap'} from Postgres.
        The lifetime cap counts as the monthly hard cap (no_entries). Fails closed."""
        try:
            life = self.lifetime()
            st = self.store.rpc("llm_budget_state", {"p_daily_soft": self.cfg.daily_soft_usd,
                                                     "p_monthly_hard": life["monthly_cap"],
                                                     "p_monthly_alert": self.cfg.monthly_alert_usd})
            if isinstance(st, dict):
                st = {**st, "lifetime": life["lifetime"], "lifetime_summaries": life["summaries"],
                      "lifetime_cap": self.cfg.lifetime_hard_usd}
                if life["lifetime"] >= self.cfg.lifetime_hard_usd:
                    st["state"] = "no_entries"
            return st
        except Exception:
            log.exception("budget state unreadable")
            return {"state": "rules_only", "day": None, "month": None, "alert": False}

    def call(self, purpose: str, model: str, system: str, user: str, tool: dict, max_tokens: int,
             timeout_s: float, cache_system: bool = True, daily_soft_usd: float | None = None,
             report: dict | None = None) -> LLMResult | None:
        """`daily_soft_usd` is an optional tighter daily cap for this purpose (e.g. limits.preopen.daily_usd). It is
        checked against the whole day's spend, so it can only lower the configured cap, never raise it.
        `report`, if given, gets "reason" set when the answer is None: no_client | no_price | over_tier |
        reserve_failed | refused | error (the caller's own dict, so parallel calls never share it). After a call was
        made it also gets "detail" (the API's reason when it failed, A6-4), "cost_usd" (what was settled) and
        "request" (`request_settings`, A6-3)."""
        why = report if report is not None else {}
        if self.client is None:
            why["reason"] = "no_client"
            return None
        price = self.cfg.prices.get(model)
        if price is None:
            log.error("no price for %s: refusing the call", model)
            why["reason"] = "no_price"
            return None
        cache = {"cache_control": {"type": "ephemeral"}} if cache_system else {}
        sys_block: Any = [{"type": "text", "text": system, **cache}]
        req, settings = build_request(self.cfg, model, sys_block, user, tool, max_tokens, timeout_s)
        est_in = estimate_tokens(system, req["messages"][0]["content"], json.dumps(req["tools"][0]))
        if price.max_prompt_tokens and est_in > price.max_prompt_tokens:
            log.warning("%s prompt ~%d tokens is over the cheap tier: refused", purpose, est_in)
            why["reason"] = "over_tier"
            return None
        # worst case: every input token billed as a cache write (the dearest input rate), all output used
        worst = max(cost_of(price, 0, max_tokens, cache_write=est_in), cost_of(price, est_in, max_tokens))
        worst = round(worst * 1.1 + 1e-5, 5)
        cap = self.cfg.daily_soft_usd if daily_soft_usd is None else min(self.cfg.daily_soft_usd, float(daily_soft_usd))
        try:
            life = self.lifetime()  # #309 / #319: the lifetime cap (LLM + summaries) rides on the monthly one
            monthly = life["monthly_cap"]
        except Exception:
            log.exception("budget ledger unreadable: no call")
            why["reason"] = "reserve_failed"
            return None
        if worst > monthly:  # nothing left this month or in all: no reservation is even tried
            log.info("budget refused %s ($%.4f): monthly or lifetime cap reached", purpose, worst)
            why["reason"] = "refused"
            return None
        try:
            args = {"p_model": model, "p_purpose": purpose, "p_reserved": worst, "p_daily_soft": cap,
                    "p_monthly_hard": monthly, "p_ttl_s": self.cfg.reservation_ttl_s}
            if life["via"] == "ai_spend":  # 0026: the lifetime cap is checked again inside the reservation's lock
                call_id = self.store.rpc("llm_reserve_lifetime",
                                         {**args, "p_lifetime_hard": self.cfg.lifetime_hard_usd})
            else:
                call_id = self.store.rpc("llm_reserve", args)
        except Exception:
            log.exception("reservation failed: no call")
            why["reason"] = "reserve_failed"
            return None
        if not call_id:
            log.info("budget refused %s ($%.4f): rules-only", purpose, worst)
            why["reason"] = "refused"
            return None
        why["request"] = settings
        t0 = self.clock()
        usage, known = (0, 0, 0, 0), False
        try:
            resp = self.client.create(**req)
            u = resp.usage
            usage = (int(u.input_tokens or 0), int(u.output_tokens or 0),
                     int(getattr(u, "cache_read_input_tokens", 0) or 0),
                     int(getattr(u, "cache_creation_input_tokens", 0) or 0))
            known = True
            blocks = [b for b in resp.content if getattr(b, "type", None) == "tool_use" and b.name == tool["name"]]
            if not blocks:  # `auto` lets the model answer in words: no tool, no answer (fail closed)
                raise ValueError(f"no tool_use block in the response (stop_reason "
                                 f"{getattr(resp, 'stop_reason', None)})")
            data = blocks[0].input if isinstance(blocks[0].input, dict) else json.loads(blocks[0].input)
            cost = cost_of(price, usage[0], usage[1], usage[2], usage[3])
            self._settle(call_id, cost, usage, None)
            why["cost_usd"] = cost
            served = getattr(resp, "model", None)
            rid = getattr(resp, "id", None)
            return LLMResult(data, cost, int((self.clock() - t0) * 1000), usage[0], usage[1], usage[2], model,
                             served if isinstance(served, str) else None, rid if isinstance(rid, str) else None)
        except Exception as e:
            detail = api_reason(e)
            if known:
                cost, note = cost_of(price, usage[0], usage[1], usage[2], usage[3]), ""
            else:  # A6-5: no usage was read, so the call may have cost anything up to its reservation
                cost, note = worst, " [usage unknown: settled at the reserved worst case]"
            self._settle(call_id, cost, usage, (detail + note)[:250])
            log.warning("%s call failed: %s%s", purpose, detail, note)
            why.update(reason="error", detail=detail, cost_usd=cost)
            return None

    def _settle(self, call_id, cost, usage, error) -> None:
        try:
            self.store.rpc("llm_settle", {"p_id": call_id, "p_actual": round(cost, 6), "p_in": usage[0],
                                          "p_out": usage[1], "p_cache_read": usage[2], "p_cache_write": usage[3],
                                          "p_error": error})
        except Exception:
            log.exception("settle failed for call %s (the reservation expires after its TTL)", call_id)


def from_env(store, env: dict) -> Gateway:
    """Gateway with a real client only if ANTHROPIC_API_KEY is set and KAIBOT_ROOM=on; otherwise disabled."""
    cfg = LLMConfig.load()
    client = make_client(env, cfg) if switches.get("KAIBOT_ROOM", env) else None
    return Gateway(store, client, cfg)


def shadow_from_env(store, env: dict) -> Gateway:
    """#310: the gateway of the SHADOW pre-open review. A real client only if ANTHROPIC_API_KEY is set and
    KAIBOT_PREOPEN=shadow; it never reads KAIBOT_ROOM (the room stays off). Same Postgres ledger and caps as every
    other call, so the shadow review is refused over the daily, monthly and lifetime caps like anything else."""
    cfg = LLMConfig.load()
    client = make_client(env, cfg) if switches.get("KAIBOT_PREOPEN", env) == "shadow" else None
    return Gateway(store, client, cfg)


def note_from_env(store, env: dict) -> Gateway:
    """#311: the gateway of the daily report in plain words. A real client only if ANTHROPIC_API_KEY is set and
    KAIBOT_DAILY_NOTE=on; it never reads KAIBOT_ROOM. Same ledger and caps as every other call."""
    cfg = LLMConfig.load()
    client = make_client(env, cfg) if switches.get("KAIBOT_DAILY_NOTE", env) else None
    return Gateway(store, client, cfg)
