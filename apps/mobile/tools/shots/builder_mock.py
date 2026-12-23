"""DEV ONLY: the one rule builder's answers for shoot.py ("mock": "tools/shots/builder_mock.py:Builder").

The server with the builder's settings (builder_caps.json: some live, some still to come), one saved rule of three
signals, one card of the old library, a result that did not pass. `Now` is the server as it is without them, `All` one
where everything is live. Drafts are on the device: a route's "store"."""
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE))
import rules_mock  # noqa: E402

CAPS = json.loads((HERE / "builder_caps.json").read_text())
MADE, CHANGED = "2026-11-18T18:40:00Z", "2026-11-19T14:05:00Z"
SET = {"rule": "own_rule", "own_signal": "trend_90", "own_signal_2": "near_high", "own_signal_3": "calm",
       "own_weight": 50, "own_weight_2": 30, "own_weight_3": 20, "universe": "sectors",
       "universe_sectors": ["XLK", "XLV", "XLF", "XLI", "XLP", "XLU", "XLB", "XLRE", "XLC", "XLY"],
       "universe_exclude": ["TSLA", "NFLX"], "check_price_min": 10, "check_traded_min": 100, "check_jump_max": 15,
       "check_average": "200", "check_near_high": 25, "check_rsi_max": 80, "market_wait_days": 3, "enter_top_pct": 10,
       "exit_top_pct": 30, "new_names_max": 5, "max_names": 20, "stop_loss_pct": 8, "trailing_stop_pct": 12,
       "take_profit_pct": 25, "min_hold_days": 5, "week_loss_pct": 4}
RULE = {"id": 3, "kind": "custom", "name": "Calm risers", "version": 2, "settings": SET, "effective": {},
        "nets_off": [], "market_filter_off": False, "active_run_id": None, "created_at": MADE, "updated_at": CHANGED}
VERSIONS = [{"version": 2, "created_at": CHANGED, "settings": SET, "nets_off": []},
            {"version": 1, "created_at": MADE, "settings": {**SET, "stop_loss_pct": 10}, "nets_off": []}]
TRIAL = {"version": 2, "state": "did_not_pass", "queued_at": CHANGED, "finished_at": CHANGED, "trial_id": "t",
         "result": {"outcome": "did_not_pass", "label": "", "tested_on": "2026-11-19", "not_simulated": [],
                    "window": {"from": "2016-01-01", "to": "2026-11-01"},
                    "cagr_pct": 11.2, "spy_same_amount_cagr_pct": 13.8}}


class Builder(rules_mock.Rules):
    def rpc(self, fn, a):
        out = {"kb_profile_capabilities": CAPS, "kb_profile_list": [RULE],
               "kb_profile_get": {**RULE, "versions": VERSIONS},
               "kb_profile_trials": [TRIAL], "kb_side_run_list": []}
        return out[fn] if fn in out else super().rpc(fn, a or {})


class Now(Builder):
    def rpc(self, fn, a):
        import profiles_mock
        return profiles_mock.CAPS if fn == "kb_profile_capabilities" else super().rpc(fn, a)


class All(Builder):
    def rpc(self, fn, a):
        if fn == "kb_profile_capabilities":
            return {**CAPS, "fields": [{**f, "live": True} for f in CAPS["fields"]]}
        return super().rpc(fn, a)
