"""The owner's case: 20 stocks, 81% invested. Invented prices."""

import mobile_check

RAW = [
    ("PG", "XLP", 5000),
    ("CAT", "XLI", 4400),
    ("JPM", "XLF", 4300),
    ("V", "XLF", 4000),
    ("LLY", "XLV", 3900),
    ("BBY", "XLY", 3850),
    ("TJX", "XLY", 3750),
    ("AXP", "XLF", 3700),
    ("KO", "XLP", 3650),
    ("GOOGL", "XLC", 3500),
    ("PFE", "XLV", 3500),
    ("ABBV", "XLV", 3500),
    ("BIIB", "XLV", 3350),
    ("TMO", "XLV", 3250),
    ("A", "XLV", 2950),
    ("WMT", "XLP", 3000),
    ("MRK", "XLV", 2850),
    ("UNH", "XLV", 2750),
    ("CVS", "XLV", 2550),
    ("HD", "XLY", 1926.89),
]
K = 75676.89 / sum(v for *_, v in RAW)
HELD = [(s, c, round(v * K, 2)) for s, c, v in RAW]


class Owner(mobile_check.HonestMock):
    held = HELD
    cash = 17751.31

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.run = {**self.run, "label": "Paper · Hunter · $95k", "amount_usd": "95000"}

    def rpc(self, fn, a):
        r = super().rpc(fn, a)
        if fn == "kb_book":
            inv = sum(v for *_, v in self.held)
            eq = inv + self.cash
            p0 = r["positions"][0]
            r["positions"] = [
                {
                    **p0,
                    "symbol": s,
                    "qty": 10,
                    "avg_cost": round(v / 10 * 0.97, 2),
                    "last": v / 10,
                    "mark": v / 10,
                    "sector": sec,
                }
                for s, sec, v in self.held
            ]
            r["mtm"] = {**r["mtm"], "cash": self.cash, "invested": inv, "equity": eq, "equity_reported": eq}
        return r


class Cash(Owner):
    held = []
    cash = 95000.0


class One(Owner):
    held = [("NVDA", "XLK", 95000.0)]
    cash = 0.0


class NoCodes(Owner):
    held = [(s, None, v) for s, _, v in HELD]


class Thin(Owner):
    held = [*HELD[:12], ("XOM", "XLE", 600.0)]
    cash = 30000.0
