"""DEV ONLY: the profiles' answers (migrations 0103-0109) on top of the web checks' mock, for shoot.py
("mock": "tools/shots/profiles_mock.py:Profiles"; `Before` is a server without them)."""
import json
import pathlib

import mock_data

CAPS = json.loads((pathlib.Path(__file__).parent / "profile_caps.json").read_text())
T = "2026-11-20T20:00:00Z"


def side(id_, name, kind, **kw):
    return {"id": id_, "role": "side", "simulated": True, "label": "simulated, not sent to Alpaca",
            "status": "active", "end_reason": None, "amount_usd": 10000, "created_at": T, "finished_at": None,
            "profile": {"id": id_ + 10, "kind": kind, "name": name, "started_version": 1, "current_version": 1},
            "level": "aggressive", "nets_off": [],
            "market_filter_off": False, "not_tested": kind == "custom", "last_session": "2026-11-20",
            "equity": 10182.4, "day_change_pct": 0.42,
            "total_change_pct": 1.82, "positions": 3, "note": None, "note_at": None, **kw}


SIDES = [side(1, "Guided · Hunter", "guided"),
         side(2, "My tech mix", "custom", nets_off=["trend_exit", "max_sector_pct"],
              day_change_pct=-0.31, equity=9871.1, total_change_pct=-1.29)]


def profile(id_, kind, name, **kw):
    return {"id": id_, "kind": kind, "name": name, "version": 3, "settings": {}, "effective": {},
            "nets_off": [], "market_filter_off": False,
            "active_run_id": None, "created_at": T, "updated_at": T, "versions": [], **kw}


CUSTOM = profile(12, "custom", "My tech mix", nets_off=["trend_exit", "max_sector_pct"],
                 settings={"level": "balanced", "universe": "sectors", "universe_sectors": ["XLK", "XLC"],
                           "max_names": 12, "trend_exit": False, "max_sector_pct": None})


class Before(mock_data.Mock):
    pass


class Profiles(mock_data.Mock):
    def rpc(self, fn, a=None):
        a = a or {}
        out = {
            "kb_profile_capabilities": lambda: CAPS,
            "kb_profile_list": lambda: [CUSTOM,
                                        profile(11, "guided", "Guided · Hunter", settings={"level": "aggressive"})],
            "kb_profile_get": lambda: CUSTOM,
            "kb_profile_events": lambda: [{"id": 1, "at": T, "type": "safety_net_off",
                                           "detail": {"key": "trend_exit"}}],
            "kb_profile_trials": lambda: [],
            "kb_side_run_list": lambda: SIDES,
            "kb_side_run_results": lambda: {
                "label": SIDES[int(a.get("p_id", 1)) - 1]["label"],
                "run": SIDES[int(a.get("p_id", 1)) - 1], "ledger": [],
                "days": [{"session": "2026-11-20", "profile_version": 1, "start_equity": 10140, "close_equity": 10182.4,
                          "cash": 2100, "exposure": 0.79, "costs": 1.2, "positions": 3}],
                "positions": [{"symbol": s, "qty": 10, "avg_cost": 100, "mark": 110, "value": v, "since": "2026-11-12"}
                              for s, v in (("NVDA", 2810.5), ("AVGO", 2702.2), ("META", 2569.7))]},
        }.get(fn)
        return out() if out else super().rpc(fn, a)
