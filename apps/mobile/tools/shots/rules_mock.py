"""Made-up rules and lists for the pictures of the Rules screens (the web's own nightly checks' answers)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3] / "web" / "scripts" / "states"))
import s_liststhemes  # noqa: E402

PICKS = ["NVDA", "AVGO", "AMD", "MU", "ANET", "PLTR", "ORCL", "CRM", "NOW", "PANW", "LLY", "GE"]


class Rules(s_liststhemes.ListsMock):
    def __init__(self, _state, now):
        super().__init__(now)

    def rpc(self, fn, a):
        if fn == "kb_rule_preview":
            return {"as_of": "2026-12-11", "universe_size": 503,
                    "picks": [{"rank": i + 1, "symbol": s, "name": None} for i, s in enumerate(PICKS)]}
        return super().rpc(fn, a)


class NoStorage(Rules):
    """No rules, no budget: the answer of a database that has no rule storage yet."""

    def rpc(self, fn, a):
        return None if fn.startswith("kb_rule") else super().rpc(fn, a)
