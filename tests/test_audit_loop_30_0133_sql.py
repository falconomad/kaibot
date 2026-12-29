"""Migration 0133 (audit loop, R30-APP-1): a buy that a limit of the level or of the rule holds back is said afterwards, in the
pushes and to the pages, and it is not promised before the orders when the limit was passed at the close of the decision.

The rows are the real engine's with SimBroker (apps/web/src/testkit.auditloop30.rows.json, which the pages' tests read too): "level" is
the first two weeks after Hunter to Steady with more in stocks than Steady allows, "sector" a pot whose Technology stocks are at their 40%.
Where a row is made by hand the test says so; the reasons themselves are asked from the engine's own builder."""

# ruff: noqa: E501  (the SQL and the expected texts read best whole)
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from test_audit_loop_7_0122_sql import _fn
from test_audit_loop_15_0126_sql import plan, said
from test_audit_loop_28_0132_sql import ALL, CLOSED, SPUN, Book, ask, engine, page, raw, stocks
from test_notifications_run_0124_sql import AFTER, DAY, NEW_RUN, REMIND, SILENT, decided, ev, told
from test_push_notifications_sql import OWNER, SEED, needs_pg, owner, psql  # noqa: F401  (the fixture that seeds the owner)
from ticker_change_rows import engine_rows, rows_sql

from kaibot.risk.portfolio import Instrument, PortfolioBuilder, TargetList
from kaibot.risk.profiles import load_book_limits

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "migrations" / "0133_a_limit_that_holds_a_buy_is_said.sql"
KIT = ROOT / "apps/web/src/testkit.auditloop30.rows.json"
KIT31 = KIT.with_name("testkit.auditloop31.rows.json")
ROWS = json.loads(KIT.read_text()) | json.loads(KIT31.read_text())
RULE = "trend_momentum"
STOCKS = "stocks are 54% of the pot and the limit is 30%."
COST = "Not bought: COST. Stocks were 54% of the pot, the limit is 30%."
V = "Not bought: V. The limit for one sector was reached."


def table(name: str, rows: list[dict]) -> str:
    cols = ", ".join(rows[0])
    body = json.dumps(rows).replace("'", "''")
    return f"insert into kaibot.{name} (run_id, {cols}) select :r1, {cols} from jsonb_populate_recordset(null::kaibot.{name}, '{body}'::jsonb);"


def book(case: str, change=lambda table, row: row) -> list[str]:
    """The run's level, its level changes and its book at the closes of the decisions."""
    x = ROWS[case]
    return [f"update kaibot.run set level = '{x['level']}' where id = :r1; delete from kaibot.segment where run_id = :r1;",
            *(table(t, [change(t, dict(r)) for r in x[t]]) for t in ("segment", "ledger_day", "ledger_position"))]


def put(case: str, upto: str = "9999", sizing: bool = True, since: str = "0000", change=lambda e: e) -> list[str]:
    out = []
    for e in ROWS[case]["events"]:
        if since <= e["ts"] <= upto:
            p = {k: v for k, v in e["payload"].items() if sizing or k != "sizing"}
            out.append(ev(e["ts"], e["type"], change(dict(p)) if e["type"] == "multi_day_decision" else p))
    return out


def tick(day: str, ny: str) -> str:
    return f"select kaibot.notify_tick('{day} {ny}'::timestamp at time zone 'America/New_York');"


def words(*steps: str) -> list[tuple[str, str, str]]:
    return [(m["category"], m["title"], m["body"]) for m in told(*steps) if m["category"] in ("plan", "reminder", "summary")]


def rules(*steps: str) -> dict:
    out = psql("begin;\n" + SEED + "\n".join(steps) + f"\nset local test.uid = '{OWNER}'; set local role authenticated;\nselect public.kb_multiday_plan(:r1)::text;\nrollback;").splitlines()[-1]
    return json.loads(out)["rules"][0]


# ---------------------------------------------------------------- the two cases of the finding, minute by minute


@needs_pg
def test_after_a_lower_level_the_buy_is_not_promised_and_its_reason_is_said():
    day = "2027-01-20"
    assert words(*book("level"), *put("level", upto="2027-01-19T22", since="2027-01-19T21"), tick("2027-01-19", "16:01"), tick(day, "15:40"), *put("level", since=day), tick(day, "15:51"), tick(day, "16:26"), tick(day, "16:27")) == [
        ("plan", "Plan for Wed 20 Jan: no buys as it stands", f"COST is not bought while {STOCKS}"),
        ("summary", "No orders went out", f"Wed 20 Jan. {COST}")]


@needs_pg
def test_with_a_sale_the_same_week_every_text_says_both():
    day = "2027-01-06"
    dec, rest = put("level", upto="2027-01-05T22", since="2027-01-05T21"), put("level", since=day, upto="2027-01-06T23")
    waits = "COST is not bought while stocks are 58% of the pot and the limit is 30%."
    assert words(*book("level"), *dec, tick("2027-01-05", "16:01"), tick(day, "15:40"), *rest, tick(day, "16:26")) == [
        ("plan", "Plan for Wed 6 Jan, 21:50 (15:50 ET)", f"Sell 1 (AMZN). {waits}"),
        ("reminder", "Orders go out in 10 minutes: 1 sell", f"At 21:50 (15:50 ET). Sell AMZN. {waits}"),
        ("summary", "Orders done: 1 sold, all filled", "Wed 6 Jan. Not bought: COST. Stocks were 58% of the pot, the limit is 30%. Activity has each order.")]


@needs_pg
def test_at_the_limit_of_a_sector_nothing_is_claimed_before_and_the_reason_is_said_after():
    """Technology is at 39.9% of its 40%: whether a share of V fits depends on its price, so the evening does not know it."""
    day = "2026-11-25"
    assert words(*book("sector"), *put("sector", upto="2026-11-24T22"), tick("2026-11-24", "16:01"), tick(day, "15:40"), *put("sector", since=day), tick(day, "16:26")) == [
        ("plan", "Plan for Wed 25 Nov, 21:50 (15:50 ET)", "Buy up to 1 (V)."),
        ("reminder", "Orders go out in 10 minutes: up to 1 buy", "At 21:50 (15:50 ET). Buy V."),
        ("summary", "No orders went out", f"Wed 25 Nov. {V}")]


@needs_pg
def test_the_pages_get_it_before_and_after_and_their_tests_read_these_answers():
    got = {"level": {"evening": rules(*book("level"), *put("level", upto="2027-01-19T22")), "after": rules(*book("level"), *put("level")),
                     "sold": rules(*book("level"), *put("level", upto="2027-01-06T23")),
                     "resize": rules(*book("level"), *put("level", upto="2027-01-12T22"))},
           "sector": {"evening": rules(*book("sector"), *put("sector", upto="2026-11-24T22")), "after": rules(*book("sector"), *put("sector"))}}
    stocks = {"why": "stocks", "symbols": ["COST"], "pct": 54, "max": 30}
    assert got["level"]["evening"]["limits"] == got["level"]["after"]["limits"] == [stocks] and got["level"]["sold"]["limits"] == [{**stocks, "pct": 58}]
    assert got["level"]["resize"]["limits"] == [{**stocks, "pct": 55, "resize": True}]
    assert got["sector"]["evening"]["limits"] == [] and got["sector"]["after"]["limits"] == [{"why": "sector", "symbols": ["V"]}]
    assert {k: ROWS[k]["plans"] for k in got} == got


@needs_pg
def test_an_engine_that_does_not_write_why_gets_what_the_book_says():
    """The engine of before Monday 28 Dec writes no `sizing`: over the limit at the close of the decision is known all the same, a full sector is not."""
    assert rules(*book("level"), *put("level", sizing=False))["limits"] == [{"why": "stocks", "symbols": ["COST"], "pct": 54, "max": 30}]
    assert rules(*book("sector"), *put("sector", sizing=False))["limits"] == []
    day = "2027-01-20"
    assert ("summary", "No orders went out", f"Wed 20 Jan. {COST}") in words(*book("level"), *put("level", since="2027-01-19T21", sizing=False), tick(day, "16:26"))
    # and a run without a book of that close (or without rows at all) claims nothing
    assert rules(*put("level", sizing=False))["limits"] == [] and rules(*put("level"))["limits"] == [{"why": "stocks", "symbols": ["COST"]}]
    assert words(*put("level", since="2027-01-19T21"), tick(day, "16:26"))[-1][2] == "Wed 20 Jan. Not bought: COST. The limit for money in stocks was reached."


# ---------------------------------------------------------------- what is known in the evening (the engine's rows, one thing in them changed)


def evening(case: str, change=lambda t, r: r, more: tuple[str, ...] = (), dec=lambda p: p) -> list[tuple[str, str]]:
    at, day, last = ("2027-01-19T2", "2027-01-20", "2027-01-19") if case == "level" else ("2026-11-24T2", "2026-11-25", "2026-11-24")
    return [(t, b) for _, t, b in words(*book(case, change), *more, *put(case, since=at, upto=at + "9", change=dec), tick(last, "16:02"), tick(day, "15:40"))]


@needs_pg
def test_only_a_limit_that_is_passed_is_claimed():
    buy = [("Plan for Wed 20 Jan, 21:50 (15:50 ET)", "Buy up to 1 (COST)."), ("Orders go out in 10 minutes: up to 1 buy", "At 21:50 (15:50 ET). Buy COST.")]
    level = lambda lv: lambda t, r: {**r, "level": lv} if t == "segment" else r  # noqa: E731
    assert evening("level", level("balanced")) == buy  # 54% of 60%
    # 51,969.80 in stocks: 30.15% is at the limit, from 30.25% on it is passed
    assert evening("level", lambda t, r: {**r, "close_equity": 172400, "gross": 51969.8 / 172400} if t == "ledger_day" else r) == buy
    got = evening("level", lambda t, r: {**r, "close_equity": 171500, "gross": 51969.8 / 171500} if t == "ledger_day" else r)
    assert got == [("Plan for Wed 20 Jan: no buys as it stands", "COST is not bought while stocks are 30.3% of the pot and the limit is 30%.")]
    # the sales of the plan make the room: all but two of its stocks go
    assert evening("level", dec=lambda p: {**p, "sell": dict.fromkeys([s for s in p["held"] if s not in ("KO", "V")], "rank")})[0][1].endswith("buy up to 1 (COST).")


@needs_pg
def test_the_reserve_and_a_sector_that_is_passed():
    cash = lambda t, r: {**r, "cash": 2400} if t == "ledger_day" else ({**r, "level": "aggressive"} if t == "segment" else r)  # noqa: E731
    assert evening("level", cash) == [("Plan for Wed 20 Jan: no buys as it stands", "COST is not bought while the cash is used up, apart from the reserve the rule keeps.")]
    # Technology a little over its 40%; the engine goes on with the next name of the list (made by hand: UNH is a sector of its own)
    over = lambda t, r: {**r, "mark": float(r["mark"]) * 1.05} if t == "ledger_position" else r  # noqa: E731
    assert evening("sector", over) == [("Plan for Wed 25 Nov: no buys as it stands", "V is not bought while its sector is over the limit of 40%.")]
    two = lambda p: {**p, "buy_candidates": ["V", "PG"], "sectors": {**p["sectors"], "PG": "PG"}}  # noqa: E731
    assert evening("sector", over, dec=two) == [
        ("Plan for Wed 25 Nov, 21:50 (15:50 ET)", "Buy up to 1 (PG). V is not bought while its sector is over the limit of 40%."),
        ("Orders go out in 10 minutes: up to 1 buy", "At 21:50 (15:50 ET). Buy PG. V is not bought while its sector is over the limit of 40%.")]


@needs_pg
def test_a_lower_level_pressed_after_the_plan_is_in_the_reminder():
    """The evening was right to name the buy; ten minutes before the orders it no longer is."""
    dec = put("level", since="2027-01-19T2", upto="2027-01-19T29")
    before = [s for s in book("level", lambda t, r: {**r, "level": "aggressive"} if t == "segment" else r)]
    press = "insert into kaibot.segment (run_id, level, from_session, policy_hash) values (:r1, 'conservative', '2027-01-20', 'x');"
    assert words(*before, *dec, tick("2027-01-19", "16:01"), press, tick("2027-01-20", "15:40")) == [
        ("plan", "Plan for Wed 20 Jan, 21:50 (15:50 ET)", "Buy up to 1 (COST)."), ("reminder", "No buys today as it stands", f"COST is not bought while {STOCKS}")]


@needs_pg
def test_a_pause_a_command_and_a_silent_engine_beside_it():
    paused = "update kaibot.run set status = 'paused' where id = :r1;"
    assert evening("level", more=(paused,)) == [("Plan for Wed 20 Jan: no buys as it stands", f"COST is not bought while {STOCKS}")]
    asked = "insert into kaibot.command (idempotency_key, kind) values ('k30-all', 'flatten_and_stop');"
    assert evening("level", more=(asked,)) == [("Plan for Wed 20 Jan: no buys as it stands", "You asked kaibo to sell everything. While that waits, this run buys nothing.")]
    # no order is due, so none is late; with room for the buy it is
    dec, day = put("level", since="2027-01-19T2", upto="2027-01-19T29"), "2027-01-20"
    late = lambda b: [m["title"] for m in told(*b, *dec, SILENT, tick(day, "15:51")) if m["category"] == "safety"]  # noqa: E731
    assert late(book("level")) == ["kaibo is not running"]
    assert late(book("level", lambda t, r: {**r, "level": "aggressive"} if t == "segment" else r)) == ["kaibo is not running", "Orders are due and kaibo is not running"]


def custom(**s) -> str:
    return f"""insert into kaibot.run_profile (owner, kind, name) values ('{OWNER}', 'custom', 'own') returning id as p1 \\gset
insert into kaibot.run_profile_version (profile_id, version, settings, idem, created_at) values (:p1, 1, '{json.dumps(s)}'::jsonb, 'own-1', '2026-12-01');
update kaibot.run set profile_id = :p1, profile_version = 1 where id = :r1;"""


@needs_pg
def test_a_custom_rules_own_limits_count():
    assert evening("level", more=(custom(level="conservative", max_exposure_pct=80),))[0][1] == "Buy up to 1 (COST)."
    assert evening("level", more=(custom(level="aggressive", max_exposure_pct=45),)) == [("Plan for Wed 20 Jan: no buys as it stands", "COST is not bought while stocks are 54% of the pot and the limit is 45%.")]
    off = custom(level="conservative", max_exposure_pct=None, max_sector_pct=None)
    assert evening("level", more=(off,))[0][1] == "Buy up to 1 (COST)."


# ---------------------------------------------------------------- a week in which the rule adjusts its sizes (the review of 0133, M2)


ROOM = " as far as the size changes make room."


@needs_pg
def test_in_a_week_that_adjusts_sizes_the_buy_may_come_and_the_reminder_goes_out():
    """The engine's rows: on 13 Jan V is trimmed, and 55% in stocks stay too much for COST."""
    day = "2027-01-13"
    assert words(*book("level"), *put("level", upto="2027-01-12T22", since="2027-01-12T21"), tick("2027-01-12", "16:01"), tick(day, "15:40"), *put("level", since=day, upto="2027-01-13T23"), tick(day, "16:26")) == [
        ("plan", "Plan for Wed 13 Jan, 21:50 (15:50 ET)", f"Buy up to 1 (COST){ROOM}"),
        ("reminder", "Orders go out in 10 minutes: up to 1 buy", f"At 21:50 (15:50 ET). Buy COST{ROOM}"),
        ("summary", "Orders done: 1 sold, all filled", "Wed 13 Jan. Not bought: COST. Stocks were 55% of the pot, the limit is 30%. Activity has each order.")]


@needs_pg
def test_the_trims_of_the_engine_do_make_room():
    """The engine's rows of 16 Dec (apps/web/src/testkit.auditloop31.rows.json): 36% in stocks with 30% allowed; three trims, and XOM is bought."""
    [plan_] = [e["payload"] for e in ROWS["room"]["events"] if e["type"] == "multi_day_plan"]
    assert [(s, p) for s, _, _, p, _ in plan_["targets"]] == [("KO", "resize"), ("NVDA", "resize"), ("V", "resize"), ("XOM", "buy")]
    evening_ = put("room", upto="2026-12-15T23")
    assert words(*book("room"), *evening_, tick("2026-12-15", "16:01"), tick("2026-12-16", "15:40")) == [
        ("plan", "Plan for Wed 16 Dec, 21:50 (15:50 ET)", f"Buy up to 1 (XOM){ROOM}"),
        ("reminder", "Orders go out in 10 minutes: up to 1 buy", f"At 21:50 (15:50 ET). Buy XOM{ROOM}")]
    assert rules(*book("room"), *evening_)["limits"] == [{"why": "stocks", "symbols": ["XOM"], "pct": 36, "max": 30, "resize": True}]
    assert rules(*book("room"), *put("room"))["limits"] == []


def sized_week(case: str, change=lambda t, r: r, more: tuple[str, ...] = (), dec=lambda p: p) -> list[tuple[str, str]]:
    """`evening`, with the day of the orders in the week before (13 Jan), or after (2 Dec): the rule adjusts its sizes in it."""
    day, last = ("2027-01-13", "2027-01-12") if case == "level" else ("2026-12-02", "2026-11-24")
    at = f"{last}T2"
    return [(t, b) for _, t, b in words(*book(case, change), *more, *put(case, since=at, upto=at + "9", change=lambda p: dec({**p, "fill_session": day})), tick(last, "16:02"), tick(day, "15:40"))]


@needs_pg
def test_every_limit_a_sale_and_a_pause_in_such_a_week():
    cash = lambda t, r: {**r, "cash": 2400} if t == "ledger_day" else ({**r, "level": "aggressive"} if t == "segment" else r)  # noqa: E731
    remind = "Orders go out in 10 minutes: up to 1 buy"
    assert sized_week("level", cash) == [("Plan for Wed 13 Jan, 21:50 (15:50 ET)", f"Buy up to 1 (COST){ROOM}"), (remind, f"At 21:50 (15:50 ET). Buy COST{ROOM}")]
    over = lambda t, r: {**r, "mark": float(r["mark"]) * 1.05} if t == "ledger_position" else r  # noqa: E731
    assert sized_week("sector", over) == [("Plan for Wed 2 Dec, 21:50 (15:50 ET)", f"Buy up to 1 (V){ROOM}"), (remind, f"At 21:50 (15:50 ET). Buy V{ROOM}")]
    # with a sale; without a limit; paused
    sale = sized_week("level", dec=lambda p: {**p, "sell": {"AVGO": "rank"}})
    assert sale == [("Plan for Wed 13 Jan, 21:50 (15:50 ET)", f"Sell 1 (AVGO), buy up to 1 (COST){ROOM}"), ("Orders go out in 10 minutes: 1 sell, up to 1 buy", f"At 21:50 (15:50 ET). Sell AVGO; buy COST{ROOM}")]
    roomy = lambda t, r: {**r, "level": "balanced"} if t == "segment" else r  # noqa: E731
    assert [b for _, b in sized_week("level", roomy)] == ["Buy up to 1 (COST).", "At 21:50 (15:50 ET). Buy COST."]
    paused = sized_week("level", more=("update kaibot.run set status = 'paused' where id = :r1;",))
    assert paused == [("Plan for Wed 13 Jan, 21:50 (15:50 ET)", f"Buy up to 1 (COST){ROOM} Buying is paused: no buy goes out until you resume."),
                      ("Buying is paused: no buys today", "Planned for 21:50 (15:50 ET): buy COST. Nothing is bought unless you resume before then.")]


@needs_pg
def test_a_custom_rule_adjusts_its_sizes_when_its_own_settings_say_so():
    """`resize_off_pct` and "Hold half": at every decision (strategies/momentum.py). The rule that sells by place alone does it in no week of its own."""
    claims = [("Plan for Wed 20 Jan: no buys as it stands", f"COST is not bought while {STOCKS}")]
    assert evening("level", more=(custom(level="conservative", max_exposure_pct=30),)) == claims
    for own in ({"resize_off_pct": 10}, {"market_action": "hold_half"}):
        assert evening("level", more=(custom(level="conservative", max_exposure_pct=30, **own),))[0][1] == f"Buy up to 1 (COST){ROOM}", own
    band = lambda p: {**p, "strategy": "mom_12_1_band"}  # noqa: E731
    assert evening("level", lambda t, r: {**r, "strategy": "mom_12_1_band"} if t == "ledger_position" else r, dec=lambda p: band({**p, "fill_session": "2027-01-20"})) == claims
    assert sized_week("level", dec=band) == [("Plan for Wed 13 Jan: no buys as it stands", "COST is not bought while stocks are 55% of the pot and the limit is 30%.")]


def test_the_weeks_are_the_engines_own():
    from datetime import date, timedelta

    from kaibot.strategies.momentum import MomBand, TrendMomentum
    sql = FILE.read_text()
    assert "(d - date '1969-12-29') / 7 % 2 = 0" in sql
    for d in (date(2026, 12, 30) + timedelta(n) for n in range(400)):
        assert TrendMomentum().resize_week(d) == ((d - date(1969, 12, 29)).days // 7 % 2 == 0), d
        assert not MomBand().resize_week(d)


# ---------------------------------------------------------------- every reason the engine's builder has


SAYS = {"gross": ("stocks", "The limit for money in stocks was reached."), "cash": ("cash", "The cash was used up, apart from the reserve the rule keeps."),
        "sector": ("sector", "The limit for one sector was reached."), "max_names": ("places", "All places for stocks were taken."),
        "guard:overnight": ("stocks", "The limit for money in stocks was reached."), "guard:gap": ("loss", "The limit for a loss overnight was reached."),
        "refused": ("data", "The price data was not complete."), "no_data": ("data", "The price data was not complete."),
        "guard:adv": ("trade", "Too little is traded for an order of this size."), "trend": ("market", "The rule buys nothing while the market is weak."),
        "a_new_one": ("other", "A limit of the rule left no room.")}


def record(held: dict, wants: tuple[str, ...], cash: float, market=None, names: int = 30, **kw) -> dict:
    """`sizing` of the plan event for a pot of $10,000 in stocks of $100, from the engine's own builder (engine/daily.py `_plan_record`, `sizing_reasons`)."""
    from dataclasses import replace

    lim = replace(load_book_limits(research=True)["aggressive"], max_names=names, atr_risk_pct=0.1, **kw.pop("limits", {}))
    m = {s: Instrument(100.0, 2.0, s) for s in (*held, *wants)} | (market or {})
    b = PortfolioBuilder(lim, k=0.001, band=0.1, fill="ranked", cash_reserve=0.03, size_by="equal" if kw.pop("equal", False) else "swings", **kw)
    p = b.build([TargetList(RULE, None, dict.fromkeys([*held, *wants], 1.0), resize=False)], {(RULE, s): q for s, q in held.items()}, m, equity=10_000.0, cash=cash)
    left = {x.symbol: x.reason for x in p.skipped}
    cut = {s: w for (_, s), w in p.binding.items() if w not in ("vol", "hold", "band", "resize", "exit", "equal") and s not in left}
    by: dict = {"left_out": {}, "cut": {}}
    for kind, whys in (("left_out", left), ("cut", cut)):
        for s, w in whys.items():
            by[kind].setdefault(w, []).append(s)
    return {k: v for k, v in by.items() if v}


def test_the_builder_gives_these_reasons():
    full = {"KO": 97}
    assert record(full, ("NEE",), 300.0) == {"left_out": {"cash": ["NEE"]}}
    assert record({"KO": 1}, ("NEE", "XOM"), 9900.0, names=1) == {"left_out": {"max_names": ["NEE", "XOM"]}}
    assert record({"KO": 40}, ("NEE",), 6000.0, {"NEE": Instrument(100.0, 2.0, "KO"), "KO": Instrument(100.0, 2.0, "KO")}) == {"left_out": {"sector": ["NEE"]}}
    assert record({}, ("NEE",), 10_000.0, {"NEE": Instrument(100.0, 2.0, "NEE", can_open=False)}) == {"left_out": {"refused": ["NEE"]}}
    # and no reason that risk/portfolio.py can write is without a sentence of its own
    src = (ROOT / "src/kaibot/risk/portfolio.py").read_text()
    ranked = src[src.index("        cap = book_cap if self.sleeve_budget_pct is None"):]
    reasons = set(re.findall(r'(?:Skip\([^)]*?"|binding\[\w+\] = "|stopped = "|return "cash" if|else ")(\w+)"', ranked)) | {"cash", "guard:adv"} \
        | {f"guard:{x}" for x in re.findall(r'\("(\w+)", lambda k', ranked)} | {f"{x}" for x in re.findall(r'rooms(?: = \{|\[)"(\w+)"', ranked)}
    reasons -= {"exit", "hold", "band", "resize", "vol", "index_band", "unaffordable", "guard:budget", "swings"}
    sql = FILE.read_text()
    kinds = sql[sql.index("function kaibot.limit_kind"):sql.index("function kaibot.plan_places")]
    assert {"gross", "sector", "max_names", "trend", "no_data", "refused", "guard:gross", "guard:overnight", "guard:gap", "guard:name_cap"} <= reasons
    assert not [r for r in reasons if f"when '{r.removeprefix('guard:')}' then" not in kinds]


@needs_pg
@pytest.mark.parametrize("why", SAYS)
def test_each_reason_has_its_sentence(why):
    kind, says = SAYS[why]
    sizing = {"cut" if why.startswith("guard:") else "left_out": {why: ["NEE", "XOM"], "unaffordable": ["LLY"]}}
    # (kaibo's own 30 places: made by hand, the plan of a day on which two buys were named)
    steps = [decided(("NEE", "XOM")), plan(sizing=sizing)]
    assert said("summary", *steps, f"select kaibot.notify_tick('{AFTER}');")[0][1].endswith(f"Not bought: NEE, XOM. {says}")
    assert rules(*steps)["limits"] == [{"why": kind, "symbols": ["NEE", "XOM"]}]


@needs_pg
def test_only_the_buys_the_plan_named_are_said_and_never_one_that_has_its_order():
    named = [f"S{i}" for i in range(1, 41)]  # 28 places are free: two stocks are held
    steps = [decided(named), plan([["S1", 0, 3, "buy", 3], ["S2", 0, 1, "buy", 1]], sizing={"left_out": {"cash": named[2:], "x": "S3"}, "cut": {"cash": ["S2"], "gross": ["KO"], "name_cap": ["S1"]}})]
    limits = rules(*steps)["limits"]
    assert limits == [{"why": "cash", "symbols": named[2:28]}, {"why": "stocks", "symbols": ["KO"], "add": True}]  # KO is held: it wanted more of it
    [(_, body)] = said("summary", *steps, ev(f"{DAY} 20:50:12+00", "multi_day_orders", {"session": DAY, "sent": [{"symbol": s, "side": "buy", "qty": 3, "state": "accepted", "coid": s} for s in ("S1", "S2")]}), f"select kaibot.notify_tick('{AFTER}');")
    assert body == "Wed 30 Dec. Not bought: S3, S4, S5, S6, S7, S8, …. The cash was used up, apart from the reserve the rule keeps. Activity has each order."


@needs_pg
@pytest.mark.parametrize("sizing", [
    record({}, ("NEE", "XOM"), 10_000.0, limits={"max_name_pct": 4.0}),  # the size is the cap for one stock: nothing was held back
    record({"KO": 40}, ("NEE", "XOM"), 900.0),  # the cash is enough for the first and a part of the second
], ids=["one", "cash"])
@pytest.mark.parametrize("why", [{"paused": "week_loss"}, {"over_orders_max": ["NEE", "XOM"]}], ids=["pause", "orders"])
def test_a_smaller_size_is_no_reason_when_something_else_left_the_buy_out(sizing, why):
    """`cut` in the engine's record is a buy that got fewer shares. The Custom rule's pause or its "orders at most" takes it out after that."""
    says = "Your rule had paused buying: its limit for a week's loss was reached." if "paused" in why else "Not bought: NEE, XOM: your rule's limit of orders a day."
    assert set(sizing) == {"cut"}
    steps = [decided(("NEE", "XOM")), plan(sizing=sizing, **why)]
    assert rules(*steps)["limits"] == []
    assert said("summary", *steps, f"select kaibot.notify_tick('{AFTER}');") == [("No orders went out", f"Wed 30 Dec. {says}")]
    # nor when an outer limit had made it smaller
    outer = {"cut": {"guard:gap": ["NEE", "XOM"]}}
    assert rules(decided(("NEE", "XOM")), plan(sizing=outer, **why))["limits"] == []


@needs_pg
def test_with_every_place_taken_the_page_says_so_and_no_push_goes_out():
    held = {f"H{i}": 1 for i in range(30)}
    dec = ev("2026-12-30 02:56:12+00", "multi_day_decision", {"decides": True, "fill_session": DAY, "held": held, "sell": {}, "buy_candidates": ["NEE", "XOM"]})
    steps = [dec, plan(sizing={"left_out": {"max_names": ["NEE", "XOM"]}})]
    assert rules(*steps)["limits"] == [{"why": "places", "symbols": ["NEE", "XOM"]}]
    assert [m["category"] for m in told(*steps, f"select kaibot.notify_tick('{REMIND}');", f"select kaibot.notify_tick('{AFTER}');")] == ["plan"]


@needs_pg
def test_a_plan_without_such_a_reason_and_shapes_that_are_not_known_change_nothing():
    for sizing in ({}, "x", {"left_out": "cash"}, {"left_out": {"cash": "NEE"}}, {"left_out": {"cash": []}}, {"cut": {"vol": ["PFE"]}}, {"left_out": {"unaffordable": ["LLY"]}}):
        steps = [decided(), plan(sizing=sizing)]
        assert rules(*steps)["limits"] == [], sizing
        assert said("summary", *steps, f"select kaibot.notify_tick('{AFTER}');") == ([("No orders went out", "Wed 30 Dec. Not bought: LLY. One share costs more than the rule puts in a stock with this pot.")] if "unaffordable" in str(sizing) else []), sizing
    # another run's plan and book say nothing of this one
    assert rules(NEW_RUN, decided(), plan(sizing={"left_out": {"cash": ["NEE"]}}, run=":r2"))["limits"] == []


# ---------------------------------------------------------------- the review's remark on 0132: a parent sold on its spin-off day

OUT = (("B", "C"), ("C",), None)  # B bought on Monday, BW spun off from it on Tuesday morning, B and BW sold that evening


def realized(res: dict) -> dict:
    return {s["symbol"]: s["pnl_usd"] for w in res["weeks"] for s in w["sales"]}


@needs_pg
@pytest.mark.parametrize("rules", [1, 2])
def test_a_parent_sold_on_its_spin_off_day_is_judged_on_the_cost_it_has_left(rules):
    """The engine's rows (tests/ticker_change_rows.py). Its row of that day, without shares, has the cost of after the spin-off."""
    day = {p["strategy"]: p["avg_cost"] for p in engine_rows(OUT, SPUN, rules=rules)["ledger_position"] if (p["session"], p["symbol"]) == ("2026-08-04", "B")}
    closed, res, orders, book = engine(SPUN, plan=OUT, rules=rules)
    of = [c for c in closed if c["symbol"] == "B"]
    assert [(c["avg_cost"], c["pnl_usd"], [x["pnl_usd"] for x in c["sales"]]) for c in of] == [(day[c["rule"]], 240.42, [240.42]) for c in of] and len(of) == rules
    assert realized(res)["B"] == 240.42 and all(abs(x - 240.42 * rules) < 0.02 for x in stocks(res, "contribution_usd", "realized_usd")["B"])
    assert abs(page(None, book, orders, closed)["B"] - 240.42 * rules) < 0.03


@needs_pg
def test_a_part_sold_that_day_a_split_and_a_new_name_beside_it():
    # made by hand, as the engine books it: 10 A of $100; a spin-off takes $200 of the $1,000
    def spun(*, split: float = 1, name: str = "A", sold: int = 10, rest: int = 0):
        b = Book()
        b.fill("buy", "A", 10, 100.0)
        b.day()
        if name != "A":
            b.change("A", name)
        b.event("14:31", "spin_off_adopted", {"parent": name, "symbol": "AW", "qty": 5, "cost_basis": 200.0, "ref": "x"})
        b.held[("tm", name)]["cost"] = 80.0
        b.held[("tm", "AW")] = {"qty": 5, "cost": 40.0, "px": 40.0, "day": str(b.d), "div": 0.0}
        if split != 1:
            b.split(name, split)
        b.fill("sell", name, sold, 90.0 / split)
        b.day()
        if rest:
            b.fill("sell", name, rest, 95.0)
            b.day()
        closed, res, *_ = ask(b.sql(), *ALL)
        return [(c["qty"], c["avg_cost"], c["pnl_usd"], [x["pnl_usd"] for x in c["sales"]]) for c in closed if c["symbol"] == name], [(s["qty"], s["avg_cost"], s["pnl_usd"]) for w in res["weeks"] for s in w["sales"]]
    assert spun() == ([(10, 80, 100, [100])], [(10, 80, 100)])
    assert spun(name="AN") == ([(10, 80, 100, [100])], [(10, 80, 100)])
    assert spun(split=2, sold=20) == ([(20, 40, 100, [100])], [(20, 40, 100)])
    assert spun(sold=4) == ([], [(4, 80, 40)])  # the rest is held
    assert spun(sold=4, rest=6) == ([(10, 80, 130, [40, 90])], [(4, 80, 40), (6, 80, 90)])


@needs_pg
@pytest.mark.parametrize("forced", [(), (("ca_rename", "B|2026-08-04", "BN"),), (("ca_merger", "B|2026-08-04", 1.05),)])
def test_without_a_spin_off_the_answers_are_those_of_0132_to_the_byte(forced):
    calls = (CLOSED, "public.kb_results({r})", "public.kb_results({r}, '2026-08-04')")
    [was] = FILE.parent.glob("0132_*.sql")
    rows = engine_rows(OUT, *forced)
    seed = rows_sql(rows) + "".join(_fn(was, fn).replace(f"public.{fn}(", f"public.old_{fn}(", 1) for fn in ("kb_book_closed", "kb_results"))
    seed += "grant execute on all functions in schema public to authenticated;\n"
    out = raw(seed, [*calls, *(c.replace("public.kb_", "public.old_kb_") for c in calls)], run=str(rows["run"][-1]["id"]))
    assert out[:3] == out[3:] and len(out[0]) > 100


# ---------------------------------------------------------------- the file


@needs_pg
def test_nobody_but_the_database_calls_the_helpers():
    fns = ("limit_kind(text)", "plan_places(bigint)", "plan_known(bigint)", "plan_limits(bigint, jsonb, boolean)", "limit_words(jsonb, boolean)", "cost_after_spin_off(bigint, jsonb, date, text, bigint, numeric, bigint)", "plan_left_out(bigint, text, date)", "notify_due(timestamptz)", "notify_handle(bigint, timestamptz)")
    assert psql(f"select has_function_privilege(r, 'kaibot.' || f, 'execute') from unnest(array['anon', 'authenticated']) r, unnest(array{list(fns)}) f;").split() == ["f"] * 2 * len(fns)
    for fn in ("kb_multiday_plan(bigint)", "kb_book_closed(bigint, int)", "kb_results(bigint, date, date)"):
        assert psql(f"select has_function_privilege('anon', 'public.{fn}', 'execute'), has_function_privilege('authenticated', 'public.{fn}', 'execute');") == "f|t"


def test_nothing_is_dropped_and_the_page_says_the_same_words():
    sql = FILE.read_text()
    assert not re.search(r"\b(drop|delete|truncate)\b", sql, re.I)
    assert "set local lock_timeout = '5s';" in sql and "lvl > 133" in sql and "0133 needs 0132" in sql
    page = (ROOT / "apps/web/src/lib/planwords.ts").read_text()
    for says in [*(s for _, s in SAYS.values()), " not bought while ", "% of the pot and the limit is ", "% of the pot, the limit is ", "the cash is used up, apart from the reserve the rule keeps.", "its sector is", " over the limit of ", "The limit for one stock was reached."]:
        assert says in sql and says in page, says


@needs_pg
@pytest.mark.parametrize("sizing", [True, False])
@pytest.mark.parametrize(("why", "said"), [({"over_orders_max": ["XOM"]}, "your rule's limit of orders a day"), ({"paused": "week_loss"}, "Your rule had paused buying")])
def test_without_sizing_the_pause_or_the_order_limit_is_the_reason_and_no_limit_beside_it(why, said, sizing):
    """The engine's rows of 16 Dec: XOM had its full size, so the plan has no `sizing`; the rule's own pause or order limit takes the buy out."""
    def left_out(p):
        p = {**p, "sent": [o for o in p["sent"] if o["symbol"] != "XOM"]} if "sent" in p else p
        if "targets" not in p:
            return p
        p = {**p, **why, "targets": [t for t in p["targets"] if t[0] != "XOM"]}
        return p if sizing else {k: v for k, v in p.items() if k != "sizing"}

    before, day = put("room", upto="2026-12-15T23"), [e for e in ROWS["room"]["events"] if "2026-12-16" <= e["ts"] <= "2026-12-16T23"]
    orders = [ev(e["ts"], e["type"], left_out(e["payload"])) for e in day if (e["type"], e["payload"].get("symbol")) != ("multi_day_fill", "XOM")]
    assert any('"sizing"' in x for x in orders) is sizing
    rows = [*book("room"), custom(level="conservative", max_exposure_pct=30), *before]
    assert rules(*rows, *orders)["limits"] == []
    [text] = [m[2] for m in words(*rows, tick("2026-12-15", "16:02"), *orders, tick("2026-12-16", "16:26")) if m[0] == "summary"]
    assert said in text and "limit is 30%" not in text and "limit for money in stocks" not in text
