"""A trade with a news check, for the trade page's transcript. Invented words and numbers."""

import mock_data


class RoomMock(mock_data.Mock):
    def rpc(self, fn, a):
        r = super().rpc(fn, a)
        if fn == "kb_trade" and r:
            iso = mock_data.iso(self.now)
            r["trade"]["features"] = {
                "z": -2.4131,
                "resid_z": -1.92,
                "turnover": 1.8,
                "news_24h": 3,
                "vix": 17.2,
                "atr5": 0.42,
            }
            r["room"] = {
                "status": "done",
                "verdict": "downgrade",
                "error": None,
                "rules_only": None,
                "latency_ms": 8230,
                "cost_usd": 0.0312,
                "evidence": {
                    "items": [
                        {
                            "id": "n1",
                            "headline": "Company beats estimates and raises its outlook for the year",
                            "url": "https://example.com/a",
                            "source": "Newswire",
                            "published_at": iso,
                            "n_outlets": 3,
                            "triage": {
                                "cause": "earnings",
                                "materiality": "high",
                                "summary": "A strong quarter; the fall is profit taking.",
                            },
                        },
                        {"id": "n2", "headline": "Sector slips with rates", "source": "Desk", "published_at": iso},
                    ]
                },
                "proposer": {
                    "thesis": "The fall looks like profit taking after a strong quarter.",
                    "cause": "earnings",
                    "evidence": [{"id": "n1"}],
                },
                "critic": {
                    "strongest_counter": "Guidance rests on one customer.",
                    "cause": "earnings",
                    "red_flags": ["One customer is a third of sales"],
                    "evidence": [{"id": "zz", "source": "unknown", "published_at": iso}],
                },
                "judge": {
                    "verdict": "downgrade",
                    "cause": "earnings",
                    "confidence": "medium",
                    "invalidation": "A close under the low of the day",
                    "horizon_minutes": 120,
                    "evidence_ids": ["n1"],
                },
                "counterfactual": {"pnl_usd": 101.4, "r_multiple": 2.0, "exit_reason": "target"},
            }
        if fn == "kb_stock_summary":
            return None
        return r
