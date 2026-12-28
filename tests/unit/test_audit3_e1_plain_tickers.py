"""Audit 3, finding E-1 (P0): since #817 the live daily view named 225 of the 500 index members by their daily-store
key (`APP@2026-11-05`) instead of their ticker, and that name went to the venue as the order's symbol, into the
pre-send quote read (Alpaca answers 400 for the WHOLE request when one symbol is bad, so every buy lost its
live-quote check) and into the corporate-action read (which finds nothing for it).

The auditor's three probes as tests. Each fails on main @ b580907:

1. on the point-in-time fixture store, read by the live loader (`StoreLoader`, mode "pit"), the member that ranks
   first is keyed SYMBOL@ASOF: it is not bought, and nothing with `@` reaches the venue, the quote read or the
   corporate-action read; the path says so at its start and at each decision (`multi_day_not_tradable`);
2. the guard refuses a buy target with `@` before the send (a view that names a column by its key, past the
   loader), and the venue's adapter refuses such an order without a request; a sale of a held ticker is never
   refused by it;
3. with one symbol the quote source does not know, the other names still get their live-quote check.
"""

from __future__ import annotations

import copy
import json
import shutil
from datetime import date, time, timedelta

import pytest
from test_live_daily import EQ0, I0, POL, RID, Harness, SimAccount, _at, _stamped_store
from test_presend_gate import Quoted, _first_plan, _orders_on

from kaibot.broker.alpaca import AlpacaError, AlpacaPaper
from kaibot.broker.protocol import BrokerError, OrderRequest
from kaibot.broker.sim import NY
from kaibot.engine import daily_report as dr
from kaibot.engine import live_daily as ld
from kaibot.engine.corp_guard import CorporateActionGuard, RecentActions
from kaibot.engine.daily import DailyData, momentum_limits
from kaibot.engine.orders import St
from kaibot.ingest import sp500_pit as pit
from kaibot.strategies import momentum as mom

ASOF = "2026-11-05"  # sp500_pit.STORE_DAY less 7 days: the as-of date of a current member's store key
SESSIONS = 12  # sessions each run plays (two or three weekly decisions)


@pytest.fixture(scope="module")
def data() -> DailyData:
    m, _ = dr.load_fixture(dr.FIXTURE)
    return DailyData.from_market(m)


# ---------------------------------------------------------------- the point-in-time store and its harness


def _pit_store(root, stocks, outside):
    """A copy of the stamped fixture store under `root`/daily with each stock of `outside` held as SYMBOL@ASOF (a
    current index member outside the universe file, as #124's fetch writes it). Returns (universe file, membership)."""
    for sym in outside:
        f = root / "daily" / "bars" / f"symbol={sym}.parquet"
        f.rename(f.with_name(f"symbol={sym}@{ASOF}.parquet"))
    listed = [s for s in stocks if s not in outside]
    uni = root / "universe.yaml"
    uni.write_text(json.dumps({"sectors": {"XLK": listed}, "market": "SPY"}))
    return uni, pit.Membership([pit.Change(date(2016, 1, 1), tuple(stocks))], {}, listed, date(2026, 11, 27))


class Pit(Harness):
    """The #206 harness with the LIVE loader: every evening's view is read from a point-in-time store by
    `StoreLoader` (mode "pit"), the venue knows plain tickers only (as Alpaca: an order for anything else is
    refused, a quote request with a bad symbol fails whole), and every symbol that reaches the venue, the quote
    read or the corporate-action read is recorded."""

    def __init__(self, venue: DailyData, strategy, builder, tmp_path, root, uni) -> None:
        self.root, self.uni = root, uni
        self.to_venue: list[tuple[str, str]] = []
        self.quoted: list[list[str]] = []
        self.ca_asked: list[str] = []
        super().__init__(venue, strategy, builder, tmp_path)
        inner = self.broker.submit

        def submit(req):
            self.to_venue.append((req.symbol, req.side))
            if "@" in req.symbol:  # Alpaca knows no such asset
                raise BrokerError(422, json.dumps({"code": 42210000, "message": f"asset {req.symbol} not found"}))
            return inner(req)

        self.broker.submit = submit

    def build(self) -> None:
        self.account = SimAccount(self.journal, self.broker)
        d = self.d
        self.live = ld.LiveDaily(
            self.broker, self.journal, self.clock, [ld.Rule(self.strategy, self.builder)],
            ld.StoreLoader(self.root, self.uni), self.account,
            next_session=lambda k: d.day(d.index_of(k) + 1), prev_session=lambda k: d.day(d.index_of(k) - 1),
            event=lambda kind, body: self.events.append((kind, body)),
            ca=CorporateActionGuard(get=self.ca_get), quotes=self.quotes)
        self.live.startup()
        self.account.recon.check("startup")

    def quotes(self, symbols):
        self.quoted.append(list(symbols))
        bad = [s for s in symbols if "@" in s]
        if bad:  # Alpaca: 400 for the whole request
            raise AlpacaError(400, json.dumps({"code": 40010001, "message": f"invalid symbol: {bad[0]}"}))
        now, d = self.clock(), self.d
        i = d.index_of(now.astimezone(NY).date())
        return {s: {"bp": round(float(d.raw_c[i - 1, d.col(s)]) - 0.01, 2),
                    "ap": round(float(d.raw_c[i - 1, d.col(s)]) + 0.01, 2),
                    "t": (now - timedelta(seconds=1)).isoformat().replace("+00:00", "Z")} for s in symbols}

    def ca_get(self, path, params):
        self.ca_asked += str(params["symbols"]).split(",")
        return {"corporate_actions": {}, "next_page_token": None}

    def run(self, sessions: int = SESSIONS) -> None:
        d = self.d
        self.clock.set(_at(d.day(I0 - 1), time(20, 30)))  # the bars of a session are available from 20:15 ET
        self.live.after_close(d.day(I0 - 1))
        for i in range(I0, I0 + sessions):
            day = d.day(i)
            self.account.recon.check("session_start")
            self.clock.set(_at(day, time(9, 30)))
            self.broker.advance(_at(day, time(9, 30)))
            for minute in (49, 50, 51, 52, 53):
                self.clock.set(_at(day, time(15, minute)))
                self.live.sync()
                self.live.send(day)
            self.clock.set(_at(day, time(15, 59)))
            self.broker.advance(_at(day, time(15, 59)))
            self.clock.set(_at(day, time(16, 30)))
            self.live.sync(force=True)
            self.account.ledger.apply("mark", self.mark(i))
            self.journal.append("mark", self.mark(i))
            self.clock.set(_at(day, time(20, 30)))
            self.live.after_close(day)

    def decisions(self) -> list[dict]:
        return [b for k, b in self.events if k == "multi_day_decision" and b["decides"]]

    def bought(self) -> list[str]:
        return sorted({s for s, side in self.to_venue if side == "buy"})


def _pit_run(tmp_path, monkeypatch, name: str, venue: DailyData, stocks, outside):
    root = tmp_path / name
    shutil.copytree(tmp_path / "venue" / "daily", root / "daily")
    uni, ms = _pit_store(root, stocks, outside)
    monkeypatch.setattr(pit.Membership, "load", classmethod(lambda cls, *a, **k: ms))
    s = mom.VERSIONS["trend_momentum"]
    h = Pit(venue, s, ld.live_builder(s, momentum_limits(s, POL, 100.0)), root, root, uni)
    h.run()
    return h


def test_the_at_keyed_member_that_ranks_first_is_not_bought_and_no_key_reaches_the_venue_or_its_reads(
        tmp_path, monkeypatch):
    """Probe 1 and the acceptance test of E-1, on the live loader. First the same store with every member under its
    plain ticker (what the engine traded until 27 Nov): the best-ranked buy of the first decision is the victim.
    Then the victim is a current member outside the universe file, held as VICTIM@2026-11-05, as 225 members are."""
    (tmp_path / "venue").mkdir()
    _, venue = _stamped_store(tmp_path / "venue")
    stocks = json.loads((dr.FIXTURE / "fixture.json").read_text())["stocks"]
    plain = _pit_run(tmp_path, monkeypatch, "plain", venue, stocks, outside=())
    first = plain.decisions()[0]
    victim = first["buy"][0]
    assert victim in plain.bought() and not [k for k, _ in plain.events if k == "multi_day_not_tradable"]
    key = f"{victim}@{ASOF}"

    h = _pit_run(tmp_path, monkeypatch, "pit", venue, stocks, outside=(victim,))
    # the store, the view and the membership are the #817 shape: the column is the key, a member of every session
    view = h.live.load(h.d.day(I0 - 1), h.clock())
    assert key in view.symbols and victim not in view.symbols
    # 1. it is not bought, under either name; the rest of the plan is
    assert victim not in h.bought() and key not in h.bought() and len(h.bought()) >= 3
    held = h.account.held(h.strategy.name)
    assert held and victim not in held and key not in held
    # 2. nothing with `@` reached the venue, the quote read or the corporate-action read (each of them was used)
    assert h.to_venue and not [s for s, _ in h.to_venue if "@" in s]
    assert h.quoted and not [s for call in h.quoted for s in call if "@" in s]
    assert h.ca_asked and not [s for s in h.ca_asked if "@" in s]
    # ... nor the journal: no decision, plan, order intent or fill names the key
    for kind in ("md_decision", "md_send", "om_intent", "fill"):
        assert key not in json.dumps([b for *_, b in h.journal.entries(kinds=(kind,))], default=str), kind
    # 3. so the quote read never failed: every buy had its live-quote check
    assert not [b for k, b in h.events if k == "multi_day_error"]
    # 4. the rule ranked one name fewer, and decided as often as before
    got = h.decisions()
    assert len(got) == len(plain.decisions()) >= 2
    assert got[0]["ranked"] == first["ranked"] - 1 and key not in got[0]["buy"] and victim not in got[0]["buy"]
    # 5. said loudly: once at the start, then at each decision, with the count and the name
    said = [b for k, b in h.events if k == "multi_day_not_tradable"]
    assert [b["at"] for b in said] == ["start", *["decision"] * len(got)]
    assert all(b["not_tradable"] == 1 and b["symbols"] == [key] and b["why"] == "store key not mapped"
               and b["text"] == "1 member not tradable yet: store key not mapped" for b in said)
    assert said[0]["members"] == 30 and "tradable" not in said[0]  # the start reads no prices: it claims no count
    assert said[1]["members"] == 30 and said[1]["tradable"] == got[0]["ranked"] and said[1]["session"]


def test_a_member_whose_plain_series_stopped_is_not_counted_as_tradable(tmp_path, monkeypatch):
    """The data audit's D-3 (BK, MMC, EQR: a plain key whose series is dead is still the key the view reads): such
    a member has no bar of the session, so it is never in the tradable count, and the view names it (`no_bar`)."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    (tmp_path / "venue").mkdir()
    _, venue = _stamped_store(tmp_path / "venue")
    stocks = json.loads((dr.FIXTURE / "fixture.json").read_text())["stocks"]
    root = tmp_path / "pit"
    shutil.copytree(tmp_path / "venue" / "daily", root / "daily")
    last = venue.day(len(venue.dates) - 1)
    f = root / "daily" / "bars" / "symbol=P03.parquet"  # its series stops 40 sessions before the store's last one
    t = pq.read_table(f)
    cut = venue.day(len(venue.dates) - 41)
    pq.write_table(t.filter(pa.array([d <= cut for d in t.column("date").to_pylist()])), f)
    uni, ms = _pit_store(root, stocks, outside=("P29",))
    monkeypatch.setattr(pit.Membership, "load", classmethod(lambda cls, *a, **k: ms))
    data = ld.StoreLoader(root, uni)(last, _at(last, time(20, 30)))
    info = data.notes["live_universe"]
    assert info["not_mapped"] == [f"P29@{ASOF}"] and "P03" in info["no_bar"]
    uni_counts = ld.universe_counts(data)
    names = {data.symbols[j] for j in data.stocks if data.ok[-1, j]}
    assert uni_counts["tradable"] == len(names) and not {"P03", f"P29@{ASOF}"} & names
    assert uni_counts["members"] == 30  # the member held back is still an index member


def test_the_live_loader_holds_keys_back_and_the_research_loader_does_not(tmp_path, monkeypatch):
    """Live only: the research loader (`daily_report.load_store`, the #820 re-runs on the 726-key universe) still
    ranks the keyed member; the live loader's view has it as a column that is never a member."""
    (tmp_path / "venue").mkdir()
    _, venue = _stamped_store(tmp_path / "venue")
    stocks = json.loads((dr.FIXTURE / "fixture.json").read_text())["stocks"]
    root = tmp_path / "pit"
    shutil.copytree(tmp_path / "venue" / "daily", root / "daily")
    uni, ms = _pit_store(root, stocks, outside=("P29",))
    monkeypatch.setattr(pit.Membership, "load", classmethod(lambda cls, *a, **k: ms))
    key, last = f"P29@{ASOF}", venue.day(len(venue.dates) - 1)
    m, info = dr.load_store(root, uni, "pit", "2022-01-01", str(last))
    research = DailyData.from_market(m)
    j = research.col(key)
    assert research.member[:, j].all() and research.ok[-1, j] and info["stocks"] == 30
    live = ld.StoreLoader(root, uni)(last, _at(last, time(20, 30)))
    j = live.col(key)
    assert not live.member[:, j].any() and not live.ok[:, j].any()
    assert live.notes["live_universe"] == {"not_mapped": [key], "no_bar": ["P28"]}
    others = [int(c) for c in live.stocks if int(c) != j]
    assert live.ok[-1, others].sum() == research.ok[-1, others].sum() > 20  # every other stock: as in research


# ---------------------------------------------------------------- 2. the guard


def _renamed(data: DailyData, old: str, new: str) -> DailyData:
    """`data` with one column named by a store key: a view that got past the loader (the auditor's probe 2)."""
    d = copy.copy(data)
    d.symbols = [new if s == old else s for s in data.symbols]
    d._col = {s: j for j, s in enumerate(d.symbols)}
    d.sector = {(new if s == old else s): x for s, x in data.sector.items()}
    return d


def test_the_guard_refuses_a_buy_target_that_is_not_a_ticker_before_the_send(data, tmp_path):
    """Past the loader (a view that names a column by its store key, as main's did): the rule wants the key, the
    builder sizes it, and the guard takes it out of the plan before `md_send` is journalled. No order, no quote
    read and no corporate-action read ever names it; the rest of the plan goes out with its live-quote check."""
    (tmp_path / "dry").mkdir()
    s, day, buys, _ = _first_plan(data, tmp_path)
    victim = buys[0]
    key = f"{victim}@{ASOF}"
    ca_asked: list[str] = []

    def ca_get(path, params):
        ca_asked.extend(str(params["symbols"]).split(","))
        return {"corporate_actions": {}, "next_page_token": None}

    class Keyed(Quoted):
        def build(self) -> None:
            super().build()
            self.live.ca = CorporateActionGuard(get=ca_get)

    h = Keyed(_renamed(data, victim, key), s, ld.live_builder(s, momentum_limits(s, POL, 100.0)), tmp_path)
    h.run()
    decided = [b for *_, b in h.journal.entries(kinds=("md_decision",)) if b["fill_session"] == str(day)][-1]
    assert key in dict(decided["target"]["weights"])  # the rule did want it: only the guard stands in the way
    assert not [o for o in h.broker.orders.values() if "@" in o["symbol"]]
    assert not [b for *_, b in h.journal.entries(kinds=("om_intent",)) if "@" in b["symbol"]]
    at_venue = sorted(o["symbol"] for o in _orders_on(h, day) if o["side"] == "buy")
    assert at_venue == sorted(x for x in buys if x != victim) and at_venue
    sends = {b["session"]: b for *_, b in h.journal.entries(kinds=("md_send",))}
    assert sends[str(day)]["not_sent"] == {key: "not_a_ticker"}
    assert key not in [t[0] for b in sends.values() for t in b["targets"]]
    assert h.asked and not [x for call in h.asked for x in call if "@" in x]
    assert ca_asked and not [x for x in ca_asked if "@" in x]
    assert not [b for k, b in h.events if k == "multi_day_error"]  # the quote read worked for the others
    (ev,) = [b for k, b in h.events if k == "multi_day_not_a_ticker" and b["session"] == str(day)]
    assert ev["symbols"] == [key] and ev["why"] == "not_a_ticker" and ev["strategy"] == s.name
    plan = [b for k, b in h.events if k == "multi_day_plan" and b["session"] == str(day)][-1]
    assert plan["not_sent"] == {key: "not_a_ticker"} and key not in [t[0] for t in plan["targets"]]
    assert key not in h.account.held(s.name) and EQ0 and RID


def test_a_plan_journalled_with_a_key_before_a_restart_is_not_sent_either(data, tmp_path):
    """The engine restarts inside the window on a plan an earlier process journalled with a key as a buy target
    (code without the guard): the guard reads the journalled plan the same way."""
    (tmp_path / "dry").mkdir()
    s, day, buys, _ = _first_plan(data, tmp_path)
    victim = buys[0]
    key = f"{victim}@{ASOF}"
    d2 = _renamed(data, victim, key)
    h = Harness(d2, s, ld.live_builder(s, momentum_limits(s, POL, 100.0)), tmp_path)
    (rule,) = h.live.active()
    prev = d2.day(d2.index_of(day) - 1)
    h.clock.set(_at(prev, time(16, 30)))
    h.live.after_close(prev)
    h.clock.set(_at(day, time(15, 50)))
    h.broker.advance(_at(day, time(9, 30)))
    planned = h.live._plan(rule, day, RID)  # as the old code journalled it: the key is a buy target
    assert key in [t[0] for t in planned["targets"]]
    h.journal.append("md_send", planned)
    h.restart()
    h.clock.set(_at(day, time(15, 51)))
    h.live.send(day)
    sent = sorted(o["symbol"] for o in h.broker.orders.values())
    assert sent and key not in sent and victim not in sent
    assert [b["symbols"] for k, b in h.events if k == "multi_day_not_a_ticker"] == [[key]]


def _paper(answers):
    """An AlpacaPaper whose HTTP layer is a recorder: (method, url, body) per call, answered from `answers`."""
    calls = []

    class Resp:
        def __init__(self, payload):
            self.payload = payload

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps(self.payload).encode()

    def opener(req, timeout):
        calls.append((req.get_method(), req.full_url, json.loads(req.data) if req.data else None))
        return Resp(answers(req))

    b = AlpacaPaper("k", "s")
    b.http._open = opener
    return b, calls


def test_the_venues_adapter_refuses_an_order_that_is_not_for_a_ticker_without_a_request():
    """The hard guard at the broker boundary: `AlpacaPaper.submit` refuses a buy whose symbol is not a ticker as
    Alpaca would (422), before any request. A sale is refused only for a name no venue can hold (`@`, `#`)."""
    b, calls = _paper(lambda req: {"id": "o1", "status": "accepted"})
    for sym in ("APP@2026-11-05", "DOW#2017", "", "app", "BRK B", "AAPL\n", "TOOLONGNAME1"):
        with pytest.raises(AlpacaError) as e:
            b.submit(OrderRequest(sym, "buy", 3, "market", "day", "kb1-x-y-20261202-buy-1"))
        assert e.value.status == 422 and "not a ticker" in e.value.body and "client_order_id" not in e.value.body
    for sym in ("APP@2026-11-05", "DOW#2017"):
        with pytest.raises(AlpacaError):
            b.submit(OrderRequest(sym, "sell", 3, "market", "day", "kb1-x-y-20261202-sell-1"))
    assert calls == []  # nothing was sent
    # a buy of a real ticker goes out, with its bytes unchanged
    for sym in ("AAPL", "BRK.B", "BF.B", "P18"):
        b.submit(OrderRequest(sym, "buy", 3, "market", "day", "kb1-x-y-20261202-buy-1"))
        assert calls[-1][0] == "POST" and calls[-1][2] == {"symbol": sym, "qty": "3", "side": "buy", "type": "market",
                                                           "time_in_force": "day",
                                                           "client_order_id": "kb1-x-y-20261202-buy-1"}
    # a sale of a held ticker is never refused by the guard, whatever its shape (a warrant, a unit, a preferred
    # share, a spin-off's when-issued line, a name longer than any index ticker)
    for sym in ("BRK.B", "SPAQ.WS", "SPAQ.U", "BNK.PRA", "NOTOURS", "ABCDEFGHIJKL", "abc", "BTC/USD"):
        n = len(calls)
        b.submit(OrderRequest(sym, "sell", 3, "market", "day", "kb1-x-y-20261202-sell-1"))
        assert len(calls) == n + 1 and calls[-1][2]["symbol"] == sym and calls[-1][2]["side"] == "sell"


def test_the_order_manager_books_the_adapters_refusal_as_rejected_and_never_looks_for_the_order():
    from test_order_manager import DAY, et

    from kaibot.engine.journal import Journal
    from kaibot.engine.orders import OrderManager, client_order_id

    b, calls = _paper(lambda req: {"id": "o1", "status": "accepted"})
    om = OrderManager(b, Journal(), lambda: et(DAY, "15:51"), run_id=1)
    coid = client_order_id(1, "trend_momentum", "APP@2026-11-05", DAY, "buy", 1)
    r = om.submit(OrderRequest("APP@2026-11-05", "buy", 3, "market", "day", coid), strategy="trend_momentum",
                  purpose="buy", session=DAY)
    assert r.state is St.REJECTED and r.reason.startswith("422") and "not a ticker" in r.reason
    assert calls == [] and not om.live  # no request, and nothing left to look up at the venue


def test_what_is_a_ticker():
    """Every name the live path can meet today is a ticker; every store key and company id is not."""
    import yaml

    from kaibot.broker.protocol import is_ticker, not_sendable

    ms = pit.Membership.load()
    cfg = yaml.safe_load(pit.UNIVERSE.read_text())
    names = [*cfg["sectors"], cfg["market"], *(x for syms in cfg["sectors"].values() for x in syms),
             *(sp.tickers[-1] for sps in ms.spells.values() for sp in sps)]
    assert len(names) > 900 and all(is_ticker(x) for x in names) and is_ticker("BRK.B") and is_ticker("BF.B")
    keys = [k for c in ms.spells for k in ms.keys(c) if "@" in k]
    assert len(keys) == len(ms.spells) and not any(is_ticker(k) for k in keys)
    assert not any(is_ticker(c) for c in ms.spells if "#" in c) and [c for c in ms.spells if "#" in c]
    for bad in ("", " ", "aapl", "AAPL ", "AAPL\n", "AA PL", "AAPL,MSFT", "A/B", "1ABC", ".A", None, 7, b"AAPL",
                "ABCDEFGHIJK"):
        assert not is_ticker(bad), bad
    assert not_sendable("AAPL", "buy") is None and not_sendable("AAPL", "sell") is None
    assert "not a ticker" in not_sendable("APP@2026-11-05", "buy")
    assert "not a ticker" in not_sendable("APP@2026-11-05", "sell")
    assert not_sendable("NOT A TICKER", "sell") is None  # a sale is held back only for `@` and `#`


def test_the_corporate_action_reads_ask_for_tickers_only():
    asked = []

    def get(path, params):
        asked.append(params["symbols"])
        return {"corporate_actions": {"forward_splits": [{"symbol": "AAPL", "ex_date": "2026-12-10"}]}}

    guard = CorporateActionGuard(get=get)
    found, why = guard.lookup(date(2026, 12, 1), date(2026, 12, 2), ["AAPL", "APP@2026-11-05", "brk.b", "DOW#2017"])
    assert why is None and set(found) == {"AAPL"} and asked == ["AAPL,BRK.B"]
    found, why = guard.lookup(date(2026, 12, 1), date(2026, 12, 2), ["APP@2026-11-05"])  # nothing to ask for
    assert (found, why) == ({}, None) and asked == ["AAPL,BRK.B"]
    asked.clear()
    assert RecentActions(get=get)(date(2026, 12, 2), ["AAPL", "APP@2026-11-05"]) == [] and asked == ["AAPL"]
    assert RecentActions(get=get)(date(2026, 12, 2), ["APP@2026-11-05"]) == [] and asked == ["AAPL"]


def test_the_market_data_client_never_asks_for_a_quote_of_a_name_that_is_not_a_ticker():
    from kaibot.engine.alpaca import AlpacaData

    urls = []

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"quotes": {"A": {"bp": 1.0, "ap": 1.1, "t": "2026-11-20T20:50:59Z"}}}'

    def opener(req, timeout):
        urls.append(req.full_url)
        return Resp()

    d = AlpacaData("k", "s")
    d.http._open = opener
    assert set(d.quotes_within(["A", "APP@2026-11-05", "B"], 8.0)) == {"A"}
    assert set(d.latest_quotes(["A", "APP@2026-11-05", "B"])) == {"A"}
    assert len(urls) == 2 and all("symbols=A%2CB&" in u and "%40" not in u and "@" not in u for u in urls)
    assert d.quotes_within(["APP@2026-11-05"], 8.0) == {} and d.latest_quotes(["DOW#2017"]) == {}
    assert len(urls) == 2  # a request without a ticker is not made


# ---------------------------------------------------------------- 3. the pre-send quote read


def test_one_symbol_the_quote_source_does_not_know_leaves_the_others_their_live_quote_check(data, tmp_path):
    """Probe 3. The quote source answers 400 "invalid symbol" for the whole request while one name of the plan is
    in it (Alpaca's behaviour). On main every buy then went out checked at its prior close only. Now each name is
    read on its own: a second buy whose live quote is 20% above its sizing close is WITHHELD (its check is on),
    the unknown name is named in the event and its buy is held (24 Dec 2026, the owner's choice; before: checked at
    the prior close and sent), the rest go out as before."""
    (tmp_path / "dry").mkdir()
    s, day, buys, dry = _first_plan(data, tmp_path)
    unknown, gapped = buys[0], buys[1]

    class OneUnknown(Quoted):
        def quotes(self, symbols):
            if unknown in symbols:
                self.asked.append(list(symbols))
                raise AlpacaError(400, json.dumps({"code": 40010001, "message": f"invalid symbol: {unknown}"}))
            return super().quotes(symbols)

    h = OneUnknown(data, s, ld.live_builder(s, momentum_limits(s, POL, 100.0)), tmp_path)
    h.gap = {(str(day), gapped): 0.20}
    h.run()
    got = sorted((o["symbol"], o["side"], float(o["qty"])) for o in _orders_on(h, day))
    want = sorted((o["symbol"], o["side"], float(o["qty"])) for o in _orders_on(dry, day)
                  if o["symbol"] not in (gapped, unknown))
    assert got == want and got
    held = [b for *_, b in h.journal.entries(kinds=("md_withheld",)) if b["session"] == str(day)]
    why = {b["symbol"]: b["why"] for b in held}
    assert set(why) == {gapped, unknown} and "sizing close" in why[gapped] and "no price quote" in why[unknown]
    ev = [b for k, b in h.events if k == "multi_day_error" and b["session"] == str(day)]
    assert len(ev) == 1 and ev[0]["step"] == "presend_quotes" and list(ev[0]["no_quote"]) == [unknown]
    assert "invalid symbol" in ev[0]["error"] and "1 of" in ev[0]["action"] and "live quotes" in ev[0]["action"]
    # the first tick: one request for the plan, refused, then one per name
    first = h.asked[:1 + len(h.asked[0])]
    assert unknown in first[0] and len(first[0]) > 2 and sorted(x for call in first[1:] for x in call) == first[0]


def _reader(known: dict, fail=None):
    calls = []

    def read(symbols):
        calls.append(list(symbols))
        if fail is not None:
            raise fail
        bad = [x for x in symbols if x not in known]
        if bad:
            raise AlpacaError(400, f'{{"message":"invalid symbol: {bad[0]}"}}')
        return {x: known[x] for x in symbols}

    return read, calls


def test_the_quote_read_one_by_one_only_when_the_venue_refuses_the_request():
    q = {"bp": 1.0, "ap": 1.1, "t": "2026-12-02T20:50:59Z"}
    read, calls = _reader({"A": q, "B": q, "C": q})
    assert ld.read_quotes(read, ["A", "B", "C"]) == ({"A": q, "B": q, "C": q}, {}, None) and calls == [["A", "B", "C"]]
    # a store key is never asked for; the tickers are, in one request
    read, calls = _reader({"A": q, "B": q})
    got, unread, why = ld.read_quotes(read, ["A", "APP@2026-11-05", "B"])
    assert got == {"A": q, "B": q} and list(unread) == ["APP@2026-11-05"] and calls == [["A", "B"]] and why
    # one unknown ticker: the request is refused, then each name alone; only the unknown one has no quote
    read, calls = _reader({"A": q, "C": q})
    got, unread, why = ld.read_quotes(read, ["A", "ZZZ", "C"])
    assert got == {"A": q, "C": q} and list(unread) == ["ZZZ"] and "invalid symbol: ZZZ" in unread["ZZZ"]
    assert calls == [["A", "ZZZ", "C"], ["A"], ["ZZZ"], ["C"]] and "invalid symbol" in why
    # no answer at all (a time-out, the network, the keys, the budget): never one by one, none has a quote
    for fail in (RuntimeError("market data down"), AlpacaError(0, "giving up: deadline 8 s"), AlpacaError(429, "x"),
                 AlpacaError(403, "forbidden"), AlpacaError(500, "x")):
        read, calls = _reader({"A": q}, fail=fail)
        got, unread, why = ld.read_quotes(read, ["A", "B"])
        assert got == {} and sorted(unread) == ["A", "B"] and calls == [["A", "B"]] and why
    # the one-by-one read is bounded in time: what it did not reach has no quote and says so
    ticks = iter(range(0, 1000, 10))
    read, calls = _reader({"A": q, "C": q, "D": q})
    got, unread, _ = ld.read_quotes(read, ["A", "ZZZ", "C", "D"], each_s=15.0, clock=lambda: float(next(ticks)))
    assert got == {"A": q} and sorted(unread) == ["C", "D", "ZZZ"] and "longer than 15 s" in unread["D"]
    assert ld.read_quotes(read, []) == ({}, {}, None)


# ---------------------------------------------------------------- the start, without a store or with a broken one


def test_the_start_says_nothing_without_keys_and_never_fails_on_the_count(data, tmp_path):
    s = mom.VERSIONS["trend_momentum"]
    h = Harness(data, s, ld.live_builder(s, momentum_limits(s, POL, 100.0)), tmp_path)  # a loader without the count
    assert not [k for k, _ in h.events if k == "multi_day_not_tradable"]

    class Broken:
        def not_tradable(self, today=None):
            raise ValueError("225 S&P 500 members have no matching store key")

        def __call__(self, k, now):
            raise ld.DataNotReady("no store")

    h.live.load = Broken()
    h.live.startup()  # the count fails: logged, no event, the start goes on
    assert not [k for k, _ in h.events if k == "multi_day_not_tradable"]
    assert ld.StoreLoader(tmp_path, tmp_path / "universe.yaml", mode="today").not_tradable() is None


def _coverage_view(plain: int, keyed: int, plain_missing: int, keyed_missing: int):
    """A view's last two rows for `incomplete`: `plain` ticker columns and `keyed` SYMBOL@ASOF columns, every one a
    member with a close at k - 1; the last `plain_missing` / `keyed_missing` of each have none at k."""
    import types

    import numpy as np

    syms = [f"T{i:03d}" for i in range(plain)] + [f"K{i:03d}@{ASOF}" for i in range(keyed)]
    c = np.ones((2, len(syms)))
    c[1, plain - plain_missing:plain] = np.nan
    c[1, len(syms) - keyed_missing:] = np.nan
    return types.SimpleNamespace(sig_unfilled_c=c, raw_c=c, dates=np.array(["2026-11-23", "2026-11-24"],
                                 dtype="datetime64[D]"), stocks=list(range(len(syms))),
                                 member=np.ones(c.shape, dtype=bool), symbols=syms)


def test_the_completeness_rule_holds_for_the_tradable_stocks_alone_as_before_the_widening():
    """QA-Ops review of #824: the 97% rule is also judged on the tickers alone, as 06b4ad8 judged them (the keys were
    not in its view). 275 tickers and 225 keys: 10 tickers without k are 98% of all 500 but 96.4% of the tickers, so
    the decision waits (06b4ad8 waited; without this the 10 would be unbuyable and a held one sold by rank). All
    present but 16 keys: the all-member rule waits, as #824 has it."""
    why = ld.StoreLoader.incomplete(_coverage_view(275, 225, 10, 0))
    assert why is not None and "265 of 275 tradable stocks (tickers)" in why
    assert ld.StoreLoader.incomplete(_coverage_view(275, 225, 8, 0)) is None  # 96.7% would fail: 267/275 = 97.1%
    assert "484 of 500 stocks" in ld.StoreLoader.incomplete(_coverage_view(275, 225, 0, 16))
    assert ld.StoreLoader.incomplete(_coverage_view(275, 225, 0, 15)) is None
    assert ld.StoreLoader.incomplete(_coverage_view(275, 0, 8, 0)) is None  # no key: one judgement, as before
    assert "for only 266 of 275 stocks" in ld.StoreLoader.incomplete(_coverage_view(275, 0, 9, 0))
