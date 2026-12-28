"""Migration 0132 (audit loop, round 28, R28-APP-1): a held stock whose ticker changes is not a sale.

First on the engine's own rows (the real engine on SimBroker, tests/ticker_change_rows.py), then on random books: a book with renames
must give the answers of the same book without them, under the name each holding has now.

Round 29 in the same file: a stock taken over for cash is a sale (R29-APP-1), and a spin-off moves its cost (R29-APP-2)."""

# ruff: noqa: E501  (the SQL and the expected rows read best whole)
from __future__ import annotations

import json
import random
import re
from datetime import date, timedelta

import pytest
from test_audit_loop_7_0122_sql import _fn
from test_run_profiles_sql import OTHER, OWNER, ROOT, needs_pg, psql
from ticker_change_rows import engine_rows, rows_sql

MIG = ROOT / "migrations"
FILE = MIG / "0132_a_new_ticker_is_no_sale.sql"
BEFORE = {"kb_book_closed": "0125", "kb_results": "0125", "kb_results_orders": "0121", "kb_book": "0129", "kb_statement": "0121", "kb_tape": "0121"}
HELPERS = ("kaibot.symbol_changes(bigint)", "kaibot.symbol_now(jsonb, text, bigint, bigint)", "kaibot.positions_now(bigint, jsonb, date)", "kaibot.takeover_sales(bigint, jsonb)", "kaibot.events_now(bigint, jsonb)")
OWN = f"insert into auth.users (id) values ('{OWNER}'), ('{OTHER}') on conflict do nothing; insert into kaibot.owner (user_id) values ('{OWNER}') on conflict do nothing;\n"
OWN_OFF = "set local role authenticated;\n"

CLOSED, RESULTS, ORDERS, BOOK = "public.kb_book_closed({r})", "public.kb_results({r})", "public.kb_results_orders({r})", "public.kb_book({r})"
ALL = (CLOSED, RESULTS, ORDERS, BOOK)
STATEMENT, TAPE = "public.kb_statement({r}, '2026-08-01')", "public.kb_tape({r}, 500)"


def old_bodies() -> str:
    """The functions as they were before 0132, beside the new ones, as public.old_<name>."""
    out = ""
    for fn, nr in BEFORE.items():
        [p] = MIG.glob(f"{nr}_*.sql")
        out += _fn(p, fn).replace(f"public.{fn}(", f"public.old_{fn}(", 1)
    return out + "grant execute on all functions in schema public to authenticated;\n"


def raw(seed: str, calls, run=":r1", old: bool = False, both: bool = False) -> list[str]:
    """The answers' bytes; `old`: of the bodies before 0132; `both`: first the new ones, then the old ones."""
    calls = [c.format(r=run) for c in calls]
    was = [c.replace("public.kb_", "public.old_kb_") for c in calls]
    calls, old = calls + was if both else was if old else calls, old or both
    out = psql("begin;\n" + OWN + seed + (old_bodies() if old else "") + OWN_OFF + "".join(f"select coalesce(({c})::text, 'null');\n" for c in calls) + "rollback;", role=None)
    return out.stdout.splitlines()[-len(calls):]


def ask(seed: str, *calls, run=":r1", old: bool = False) -> list:
    return [json.loads(x) for x in raw(seed, calls, run, old)]


def engine(*forced, plan=(("B", "C"), None, ("C",)), old=False, calls=ALL, rules=1) -> list:
    rows = engine_rows(plan, *forced, rules=rules)
    return ask(rows_sql(rows), *calls, run=str(rows["run"][-1]["id"]), old=old)


def page(start: dict | None, end: dict, orders: list, closed: list) -> dict[str, float]:
    """What the page adds up for each stock from the four answers (contributions() in apps/web/src/lib/results.ts)."""
    usd: dict[str, float] = {}

    def add(s, v):
        usd[s] = usd.get(s, 0) + v
    for p in end["positions"]:
        if p["qty"] > 0:  # as parseBook: a row without shares is no holding
            add(p["symbol"], p["qty"] * p["mark"] + p["dividends"])
    for p in (start or {"positions": []})["positions"]:
        add(p["symbol"], -p["qty"] * p["mark"] - p["dividends"])
    for c in closed:
        add(c["symbol"], c["dividends"])
    for o in orders:
        add(o["symbol"], o["qty"] * o["avg_px"] * (1 if o["side"] == "sell" else -1))
    for book, k in ((end, 1), (start or {}, -1)):
        for m in book.get("spin_offs", []):
            add(m["parent"], k * m["usd"])
            add(m["symbol"], -k * m["usd"])
    return {s: round(v, 2) for s, v in usd.items()}


def stocks(results: dict, *keys) -> dict:
    return {s["symbol"]: tuple(s[k] for k in keys) for s in results["stocks"]}


# ---------------------------------------------------------------- the file


def test_the_file_replaces_six_functions_and_takes_nothing_away():
    text = FILE.read_text().lower()
    assert "if lvl > 132 then" in text and "0132 needs 0131" in text and "set local lock_timeout = '5s';" in text and text.rstrip().endswith("commit;")
    # Supabase's connector asks the owner about these words wherever they stand, also in a comment or a body
    assert not re.search(r"\b(delete|drop|truncate|alter|grant|insert|update)\b", text)
    assert re.findall(r"create or replace function ([\w.]+)\(", text) == [h.split("(")[0] for h in HELPERS] + [f"public.{f}" for f in BEFORE]


@needs_pg
def test_nobody_calls_the_helpers_and_the_six_keep_their_rights():
    def can(role, fn):
        return psql(f"select has_function_privilege('{role}', '{fn}', 'execute');", role=None).stdout.strip() == "t"
    for role in ("anon", "authenticated"):
        assert not any(can(role, h) for h in HELPERS)
    for fn in ("kb_book_closed(bigint, int)", "kb_results(bigint, date, date)", "kb_results_orders(bigint)", "kb_book(bigint, date)", "kb_statement(bigint, date)", "kb_tape(bigint, int, timestamptz)"):
        assert can("authenticated", f"public.{fn}") and not can("anon", f"public.{fn}")
        name = fn.split("(")[0]
        call = f"select public.{name}(1);"
        r = psql(OWN + "set role authenticated;" + call, uid=OTHER, role=None, check=False)
        assert "not authorised" in r.stderr, name


@needs_pg
def test_it_is_refused_without_0131():
    sql = FILE.read_text().replace("commit;", "rollback;")
    r = psql("begin; do $x$ begin execute (select replace(pg_get_functiondef('kaibot.notify_handle(bigint, timestamptz)'::regprocedure), 'no buys as it stands', '')); end $x$;\n"
             + sql.replace("begin;\n", "", 1), role=None, check=False)
    assert r.returncode and "0132 needs 0131" in r.stderr, r.stderr
    assert not psql(sql, role=None, check=False).returncode  # as it is, it can be applied again


# ---------------------------------------------------------------- the engine's rows


@needs_pg
def test_the_engine_renames_a_held_stock_and_the_pages_read_one_holding():
    renamed = (("ca_rename", "B|2026-08-04", "BN"),)
    closed, res, orders, _ = engine(*renamed)
    twin_closed, twin, _, _ = engine()
    # the fault: the old name sold for nothing, the new one out of nothing
    old = stocks(engine(*renamed, old=True)[1], "contribution_usd")
    assert old["B"][0] < -2000 and old["BN"][0] > 2000
    [c] = closed
    [t] = twin_closed
    assert c["symbol"] == "BN" and {k: v for k, v in c.items() if k not in ("symbol", "sales", "reason")} == {k: v for k, v in t.items() if k not in ("symbol", "sales", "reason")}
    assert [(s["qty"], s["pnl_usd"]) for s in c["sales"]] == [(23, 28.47)]
    keys = ("state", "contribution_usd", "contribution_pct", "realized_usd", "bought_usd", "sold_usd", "dividends")
    want = stocks(twin, *keys)
    want["BN"] = want.pop("B")
    assert stocks(res, *keys) == want and res["total"] == twin["total"]
    assert [(o["symbol"], o["side"]) for o in orders] == [("BN", "buy"), ("C", "buy"), ("BN", "sell")]


@needs_pg
@pytest.mark.parametrize("forced", [(), (("ca_rename", "B|2026-08-04", "BN"),), (("ca_dividend", "B|2026-08-04", 0.37), ("ca_rename", "B|2026-08-05", "BN")),
                                    (("ca_split", "B|2026-08-04", 2), ("ca_rename", "B|2026-08-05", "BN"))])
@pytest.mark.parametrize("since", [None, "2026-08-04"])
def test_the_page_adds_up_what_the_database_says_from_the_start_and_from_a_later_day(forced, since):
    calls = (CLOSED, f"public.kb_results({{r}}, {repr(since) if since else 'null'})", ORDERS, BOOK, "public.kb_book({r}, '2026-08-03')")
    closed, res, orders, end, start = engine(*forced, calls=calls)
    got = page(start if since else None, end, [o for o in orders if not since or o["session"] >= since], closed)
    want = {s: v[0] for s, v in stocks(res, "contribution_usd").items()}
    assert set(got) == set(want) == {"C", "BN" if len(forced) and forced[-1][0] == "ca_rename" else "B"}
    assert all(abs(got[s] - want[s]) < 0.02 for s in want), (got, want)


@needs_pg
def test_a_dividend_and_a_split_from_before_the_new_name_are_kept_once():
    closed, res, _, _ = engine(("ca_dividend", "B|2026-08-04", 0.37), ("ca_rename", "B|2026-08-05", "BN"))
    assert [(c["symbol"], c["dividends"], c["pnl_usd"]) for c in closed] == [("BN", 8.51, 28.47)]
    assert stocks(res, "dividends", "contribution_usd")["BN"] == (8.51, 36.98)
    closed, res, _, _ = engine(("ca_split", "B|2026-08-04", 2), ("ca_rename", "B|2026-08-05", "BN"))
    assert [(c["symbol"], c["qty"], c["pnl_usd"]) for c in closed] == [("BN", 46, 28.47)]
    assert stocks(res, "realized_usd", "contribution_usd")["BN"] == (28.47, 28.47)


@needs_pg
def test_the_engine_takes_the_acquirers_shares_and_the_holding_goes_on():
    closed, res, orders, book = engine(("ca_stock_merger", "B|2026-08-04", "BQ:0.35"), calls=(CLOSED, RESULTS, ORDERS, "public.kb_book({r}, '2026-08-03')"))
    # 23 shares at $98.11 became 8 (and $14.01 for the rest), sold at $283.86
    assert [(c["symbol"], c["qty"], c["avg_cost"], c["pnl_usd"], c["opened_session"]) for c in closed] == [("BQ", 8, 280.321, 28.29, "2026-08-03")]
    s = stocks(res, "state", "contribution_usd", "realized_usd")
    assert set(s) == {"BQ", "C"} and s["BQ"] == ("sold", 14.28, 28.29)
    assert [(p["symbol"], p["qty"]) for p in book["positions"]] == [("BQ", 8.05), ("C", 39)]
    assert [(o["symbol"], o["qty"]) for o in orders] == [("BQ", 23), ("C", 39), ("BQ", 8)]


@needs_pg
@pytest.mark.parametrize("forced", [(), (("ca_dividend", "B|2026-08-04", 0.37),), (("ca_split", "B|2026-08-04", 2),)])
def test_the_engines_run_without_a_change_gets_the_same_bytes(forced):
    rows = engine_rows((("B", "C"), None, ("C",)), *forced)
    calls = [*ALL, STATEMENT, TAPE, "public.kb_results({r}, '2026-08-04', '2026-08-04')", "public.kb_book({r}, '2026-08-03')", "public.kb_book_closed({r}, 0)"]
    rid = str(rows["run"][-1]["id"])
    got = raw(rows_sql(rows), calls, rid, both=True)
    assert got[:len(calls)] == got[len(calls):] and len(got) == 2 * len(calls)


# ---------------------------------------------------------------- books made here


def q(v) -> str:
    return "'" + (v if isinstance(v, str) else json.dumps(v)).replace("'", "''") + "'"


class Book:
    """A small book kept as the engine keeps it: `day()` ends a session with one row for each holding."""

    def __init__(self, run="r1"):
        self.run, self.held, self.ev, self.pos, self.days = run, {}, [], [], []
        self.d = date(2026, 1, 5)

    def event(self, at: str, typ: str, body: dict):
        self.ev.append((f"{self.d} {at}+00", typ, body))

    def fill(self, side, sym, qty, px, rule="tm", at="20:51"):
        self.event(at, "multi_day_fill", {"strategy": rule, "symbol": sym, "side": side, "qty": qty, "px": px, "purpose": side,
                                          "coid": f"kb1-{rule}-{sum('coid' in e[2] for e in self.ev)}-{self.d:%Y%m%d}-{side}-1", "ts": f"{self.d}T{at}:00+00:00"})
        k = (rule, sym)
        if side == "buy":
            self.held[k] = {"qty": qty, "cost": px, "px": px, "day": str(self.d), "div": 0.0}
        else:
            self.held[k]["qty"] -= qty
            if not self.held[k]["qty"]:
                del self.held[k]

    def change(self, old, new, ratio=None, at="14:31"):
        body = {"symbol": old, "new_symbol": new, "ex_date": str(self.d), "ref": "x", "qty": 1}
        self.event(at, "symbol_change_adopted", body | ({"kind": "stock_merger", "ratio": ratio} if ratio else {}))
        for k in [k for k in self.held if k[1] == old]:
            h, r = self.held.pop(k), ratio or 1
            h.update(qty=int(h["qty"] * r), cost=h["cost"] / r, px=h["px"] / r)
            o = self.held.get((k[0], new))
            if o:  # one line, with the other one's first day (SleeveLedger.rename)
                o.update(cost=(o["qty"] * o["cost"] + h["qty"] * h["cost"]) / (o["qty"] + h["qty"]), qty=o["qty"] + h["qty"], div=o["div"] + h["div"])
            else:
                self.held[(k[0], new)] = h

    def dividend(self, sym, cash, at="14:32"):
        hs = [h for k, h in self.held.items() if k[1] == sym]
        for h in hs:
            h["div"] += round(cash * h["qty"] / sum(x["qty"] for x in hs), 4)
        self.event(at, "dividend_booked", {"symbol": sym, "cash": cash, "ref": "d", "ex_date": str(self.d), "note": None, "ratio": None})

    def split(self, sym, r, at="14:33"):
        for k, h in self.held.items():
            if k[1] == sym:
                h.update(qty=h["qty"] * r, cost=h["cost"] / r, px=h["px"] / r)
        self.event(at, "split_booked", {"symbol": sym, "ratio": r, "cash": 0, "ref": "s", "ex_date": str(self.d)})

    def day(self, **px):
        for (_, s), h in self.held.items():
            h["px"] = px.get(s, h["px"])
        self.days.append(self.d)
        self.pos += [(self.d, rule, s, h["qty"], round(h["cost"], 4), round(h["px"], 4), h["day"], round(h["div"], 2)) for (rule, s), h in sorted(self.held.items())]
        self.d += timedelta(3 if self.d.weekday() == 4 else 1)

    def sql(self) -> str:
        r = self.run
        out = f"insert into kaibot.run (amount_usd, status) values (100000, 'ended') returning id as {r} \\gset\n"
        out += "set local session_replication_role = replica;\n"
        out += ("insert into kaibot.ledger_day (run_id, session, start_equity, close_equity, close_equity_venue, cash, invested, realized_venue, pnl_venue, pnl_shadow, gross, overnight, positions, ts) values "
                + ",".join(f"(:{r}, '{d}', 100000, {100000 + 10 * i}, {100000 + 10 * i}, 5000, 1, 0, 0, 0, 0.5, 0.5, 1, '{d} 21:07:00+00')" for i, d in enumerate(self.days)) + ";\n")
        if self.pos:
            out += ("insert into kaibot.ledger_position (run_id, session, strategy, symbol, qty, avg_cost, mark, priced, opened_session, dividends, stop_state) values "
                    + ",".join(f"(:{r}, '{d}', '{ru}', '{s}', {n}, {c}, {m}, true, '{o}', {v}, 'none_by_design')" for d, ru, s, n, c, m, o, v in self.pos) + ";\n")
        out += ("insert into kaibot.event (ts, run_id, type, payload, hash) values "
                + ",".join(f"('{t}', :{r}, '{ty}', {q(b)}, 'x')" for t, ty, b in sorted(self.ev, key=lambda e: e[0])) + ";\n")
        return out + "set local session_replication_role = origin;\n"


def random_book(seed: int, renames: int, days: int = 45) -> tuple[Book, dict]:
    """The same book for a seed whatever `renames` is; the second value: the name each stock has at the end. A free name may be
    taken by another company (`S<n>` of a stock never held before), and a change may go back."""
    rnd, other = random.Random(seed), random.Random(seed + 1000)
    b, stock, name = Book(), {f"S{i}": rnd.uniform(20, 400) for i in range(14)}, {f"S{i}": f"S{i}" for i in range(14)}
    when = set(other.sample(range(3, days - 2), renames)) if renames else set()
    used: set[str] = set()

    def rows(rule=None):
        return [(k[0], s) for s in stock for k in b.held if k[1] == name[s] and rule in (None, k[0])]
    for i in range(days):
        if i in when and rows():
            s = other.choice(sorted({s for _, s in rows()}))
            free = [n for n in sorted(used) if n not in name.values()]
            new = other.choice(free) if free and other.random() < .5 else f"N{i}"  # back, or the name another one has left
            was = name[s]
            b.change(was, new)
            used.add(was)
            name[s] = new
            never = [x for x in stock if x not in {k for _, k in rows()} and name[x] == x and not any(p[2] == x for p in b.pos)]
            if never and other.random() < .4:
                name[other.choice(never)] = was  # another company gets the old ticker, and may be bought from now on
        for s in stock:
            stock[s] *= rnd.gauss(1, .015)
            for r, x in rows():
                if x == s:
                    b.held[(r, name[s])]["px"] = stock[s]
        if rows() and rnd.random() < .3:
            s = rnd.choice(sorted({s for _, s in rows()}))
            b.dividend(name[s], round(rnd.uniform(1, 30), 2))
        if rows() and rnd.random() < .08:
            s = rnd.choice(sorted({s for _, s in rows()}))
            b.split(name[s], 2)
            stock[s] /= 2
        if i % 2 == 0:
            for rule in ("tm", "mom"):
                sell = [s for _, s in sorted(rows(rule)) if rnd.random() < .3]
                b.event("13:00", "multi_day_decision", {"strategy": rule, "fill_session": str(b.d), "sell": {name[s]: "rank" for s in sell}})
                for s in sell:
                    n = b.held[(rule, name[s])]["qty"]
                    k = n // 2 if rnd.random() < .4 and n > 1 else n
                    b.fill("sell", name[s], k, round(stock[s] * rnd.uniform(.99, 1.01), 6), rule)
                for s in rnd.sample(sorted(stock), 14):
                    if len(rows(rule)) < 4 and (rule, name[s]) not in b.held and s not in sell:
                        b.fill("buy", name[s], rnd.randint(5, 40), round(stock[s], 6), rule, "20:52")
        b.day()
    return b, name


def under(name: dict, answer):
    """An answer with each stock's name of the end, in an order of its own (the names sort the rows of a day)."""
    def go(v):
        if isinstance(v, dict):
            return {k: name.get(x, x) if k == "symbol" else go(x) for k, x in v.items() if k not in ("key", "coid", "run_id")}
        return sorted((go(x) for x in v), key=lambda x: json.dumps(x, sort_keys=True)) if isinstance(v, list) else v
    return go(answer)


@needs_pg
@pytest.mark.parametrize("seed", range(24))
def test_a_book_with_new_names_answers_like_the_same_book_without_them(seed):
    b, _ = random_book(seed, 0)
    r, name = random_book(seed, 6)
    assert len([e for e in r.ev if e[1] == "symbol_change_adopted"]) >= 4 and len(b.pos) == len(r.pos)
    assert b.sql() != r.sql()
    d = b.days
    # all the closed ones: with the 50 newest alone, the names of the last day decide which one is left out
    calls = [*ALL[1:], "public.kb_book_closed({r}, 1000)", f"public.kb_results({{r}}, '{d[15]}', '{d[30]}')", f"public.kb_results({{r}}, '{d[25]}')", f"public.kb_book({{r}}, '{d[20]}')", f"public.kb_book({{r}}, '{d[7]}')"]
    for call, x, y in zip(calls, ask(b.sql(), *calls), ask(r.sql(), *calls), strict=True):
        assert under(name, x) == under({}, y), call


@needs_pg
@pytest.mark.parametrize("seed", range(4))
def test_a_book_without_a_new_name_gets_the_same_bytes_beside_a_run_that_has_some(seed):
    b, _ = random_book(seed, 0)
    other, _ = random_book(seed + 20, 6)
    other.run = "r2"
    d = b.days
    calls = [*ALL, f"public.kb_results({{r}}, '{d[15]}', '{d[30]}')", f"public.kb_book({{r}}, '{d[20]}')", "public.kb_book_closed({r}, 3)", f"public.kb_statement({{r}}, '{d[20]}')", TAPE,
             f"public.kb_tape({{r}}, 20, '{d[20]}')"]
    got = raw(b.sql() + other.sql(), calls, both=True)
    assert got[:len(calls)] == got[len(calls):] and len(got) == 2 * len(calls)


@needs_pg
def test_a_merger_a_chain_of_names_and_a_sale_on_the_day_itself():
    b = Book()
    b.fill("buy", "A", 100, 10.0)
    b.day(A=11)
    b.change("A", "B")
    b.day()
    b.fill("sell", "B", 40, 12.0)  # 40 of A's shares, before the merger
    b.day(B=12)
    b.change("B", "C", 0.5)  # 60 shares at $10 are 30 at $20
    b.fill("sell", "C", 30, 26.0)
    b.day()
    closed, res, orders, _ = ask(b.sql(), *ALL)
    [c] = closed
    assert (c["symbol"], c["qty"], c["avg_cost"], c["pnl_usd"]) == ("C", 50, 20, 260)
    assert [(s["qty"], s["pnl_usd"]) for s in c["sales"]] == [(20, 80), (30, 180)]
    assert stocks(res, "state", "contribution_usd", "realized_usd") == {"C": ("sold", 260, 260)}
    assert [(s["symbol"], s["qty"], s["avg_cost"], s["pnl_usd"], s["closed"]) for w in res["weeks"] for s in w["sales"]] == [("C", 40, 10, 80, False), ("C", 30, 20, 180, True)]
    assert page(None, {"positions": []}, orders, closed) == {"C": 260}
    old = ask(b.sql(), *ALL, old=True)
    assert len(old[1]["stocks"]) == 3  # A, B and C before


@needs_pg
def test_two_stocks_that_become_one_are_neither_sold_nor_counted_twice():
    for days_apart in (0, 1):
        b = Book()
        b.fill("buy", "A", 10, 100.0)
        if days_apart:
            b.day()
        b.fill("buy", "B", 10, 50.0)
        b.day()
        b.dividend("A", 5.0)
        b.dividend("B", 3.0)
        b.day()
        b.change("A", "B", 2)  # 20 of B for 10 of A
        b.day(B=60)
        closed, res, orders, book = ask(b.sql(), *ALL)
        assert closed == []
        assert [(p["symbol"], p["qty"], p["avg_cost"]) for p in book["positions"]] == [("B", 30, 50)]
        assert stocks(res, "state", "contribution_usd", "dividends") == {"B": ("open", 308, 8)}
        assert page(None, book, orders, closed) == {"B": 308}
        b.fill("sell", "B", 30, 60.0)
        b.day()
        closed, res, orders, book = ask(b.sql(), *ALL)
        assert [(c["symbol"], c["qty"], c["pnl_usd"], c["dividends"]) for c in closed] == [("B", 30, 300, 8)]
        assert stocks(res, "state", "contribution_usd", "realized_usd") == {"B": ("sold", 308, 300)}
        assert page(None, book, orders, closed) == {"B": 308}


@needs_pg
def test_a_ticker_that_another_company_gets_later_is_another_stock():
    b = Book()
    b.fill("buy", "A", 10, 100.0)
    b.day()
    b.change("A", "AN")
    b.fill("sell", "AN", 4, 110.0)
    b.day()
    b.fill("buy", "A", 5, 20.0)  # the other company
    b.day(A=22, AN=120)
    b.fill("sell", "A", 5, 21.0)
    b.day()
    closed, res, _, book = ask(b.sql(), *ALL)
    assert [(c["symbol"], c["qty"], c["pnl_usd"]) for c in closed] == [("A", 5, 5)]
    assert stocks(res, "state", "contribution_usd") == {"AN": ("open", 160), "A": ("sold", 5)}
    assert [(p["symbol"], p["qty"]) for p in book["positions"]] == [("AN", 6)]


@needs_pg
def test_a_change_in_another_run_changes_nothing_here():
    a, b = Book(), Book("r2")
    for x in (a, b):
        x.fill("buy", "A", 10, 100.0)
        x.day()
    b.change("A", "AN")
    b.day()
    a.day()
    seed = a.sql() + b.sql()
    assert [set(stocks(ask(seed, RESULTS, run=r)[0], "state")) for r in (":r1", ":r2")] == [{"A"}, {"AN"}]


@needs_pg
def test_a_strange_event_costs_no_answer():
    b = Book()
    b.fill("buy", "A", 10, 100.0)
    b.day()
    for body in ({}, {"symbol": "A"}, {"symbol": "A", "new_symbol": None}, {"symbol": "A", "new_symbol": "A"}, {"symbol": None, "new_symbol": "X"}, {"new_symbol": 5}):
        b.event("14:31", "symbol_change_adopted", body)
    for body in ({}, {"symbol": "A"}, {"symbol": "A", "qty": 10}, {"symbol": "A", "qty": 0, "price": 5}, {"symbol": None, "qty": 1, "price": 5}, {"symbol": "ZZ", "qty": 1, "price": 5}, {"symbol": "A", "qty": "x", "price": 5}):
        b.event("14:31", "cash_merger_booked", body)
    for body in ({}, {"parent": "A"}, {"parent": "A", "symbol": "AW"}, {"parent": "A", "symbol": "AW", "cost_basis": "x"}, {"parent": None, "symbol": "AW", "cost_basis": 5}):
        b.event("14:31", "spin_off_adopted", body)
    b.day()
    got = raw(b.sql(), (*ALL, TAPE), both=True)
    assert got[:5] == got[5:]
    for ratio in ("x", 0, -1, None, [2]):  # a ratio that cannot be read: one for one
        c = Book()
        c.fill("buy", "A", 10, 100.0)
        c.day()
        c.change("A", "B")
        c.ev[-1][2].update(kind="stock_merger", ratio=ratio)
        c.day()
        [res] = ask(c.sql(), RESULTS)
        assert stocks(res, "state", "contribution_usd") == {"B": ("open", 0)}, ratio


# ---------------------------------------------------------------- R29-APP-1: taken over for cash

TAKEN = ("ca_merger", "B|2026-08-04", 1.05)
HOLD = (("B", "C"), None, None)


@needs_pg
@pytest.mark.parametrize("rules", [1, 2])
def test_the_engine_books_a_takeover_for_cash_and_every_page_has_the_sale(rules):
    calls = (*ALL, STATEMENT, TAPE, "public.kb_results({r}, '2026-08-04')", "public.kb_book({r}, '2026-08-03')")
    closed, res, orders, book, st, tape, week, start = engine(TAKEN, plan=HOLD, calls=calls, rules=rules)
    old = engine(TAKEN, plan=HOLD, calls=calls, rules=rules, old=True)
    assert stocks(old[1], "contribution_usd")["B"][0] < -2000 and old[0][0]["pnl_usd"] is None and old[4]["cash_check"]["diff_usd"] > 2000  # the fault
    # 23 shares at $98.1124, paid $102.96 each
    names = ["mom_12_1_band", "trend_momentum"][2 - rules:]
    assert [(c["rule"], c["symbol"], c["qty"], c["exit_px"], c["pnl_usd"], c["reason"], c["closed_session"]) for c in closed] == [(n, "B", 23, 102.96, 111.49, "cash_merger", "2026-08-04") for n in names]
    usd = 111.5 if rules == 1 else 222.99
    assert stocks(res, "state", "contribution_usd", "contribution_pct", "sold_usd")["B"] == ("sold", usd, 4.94, round(2368.08 * rules, 2))
    assert [(s["qty"], s["pnl_usd"], s["closed"], s["reason"]) for w in res["weeks"] for s in w["sales"]] == [(23, 111.49, True, "cash_merger")] * rules
    assert abs(res["total"]["other_usd"]) <= 0.02 and abs(week["total"]["other_usd"]) <= 0.02
    [o] = [o for o in orders if o["side"] == "sell"]
    assert (o["symbol"], o["qty"], o["avg_px"], o["session"], o["reason"]) == ("B", 23 * rules, 102.96, "2026-08-04", "cash_merger")
    for s, b, os in ((None, res, orders), (start, week, [o])):
        got, want = page(s, book, os, closed), {k: v[0] for k, v in stocks(b, "contribution_usd").items()}
        assert set(got) == set(want) == {"B", "C"} and all(abs(got[k] - want[k]) < 0.02 for k in want), (got, want)
    assert st["sold_usd"] == round(2368.08 * rules, 2) and st["cash_check"]["diff_usd"] == 0 and st["realized_usd"] == usd
    assert sorted((f["rule"], f["symbol"], f["qty"], f["px"], f["reason"]) for f in st["fills"] if f["side"] == "sell") == [(n, "B", 23, 102.96, "cash_merger") for n in names]
    assert [(c["type"], c["symbol"], c["detail"]) for c in st["corporate_actions"]] == [("cash_merger_booked", "B", "102.96")]
    assert sorted((t["strategy"], t["symbol"], t["qty"], t["venue_px"], t["exit_reason"]) for t in tape if t.get("side") == "sell") == [(n, "B", 23, 102.96, "cash_merger") for n in names]
    assert len(tape) == 3 * rules and [t["ts"] for t in tape] == sorted((t["ts"] for t in tape), reverse=True)


def with_fill(rows: dict, **more) -> dict:
    """The engine's rows as a later version may write them: the takeover's sale also as a fill of each rule."""
    ev = rows["event"]
    [e] = [e for e in ev if e["type"] == "cash_merger_booked"]
    rules = sorted({e["payload"]["strategy"] for e in ev if e["type"] == "multi_day_fill"})
    top = max(e["id"] for e in ev)
    return {**rows, "event": ev + [{**e, "id": top + 1 + i, "type": "multi_day_fill", "payload": {"strategy": r, "symbol": "B", "side": "sell", "qty": e["payload"]["qty"] / len(rules), "px": e["payload"]["price"], **more}}
                                  for i, r in enumerate(rules)]}


@needs_pg
@pytest.mark.parametrize("rules", [1, 2])
@pytest.mark.parametrize("more", [{"reason": "cash_merger"}, {"reason": "cash_merger", "ts": "2026-08-04T13:31:07+00:00"}, {}])
def test_a_takeover_is_counted_once_when_the_engine_writes_a_fill_for_it_too(rules, more):
    rows = engine_rows(HOLD, TAKEN, rules=rules)
    rid, calls = str(rows["run"][-1]["id"]), (*ALL, STATEMENT, TAPE)
    a, b = ask(rows_sql(rows), *calls, run=rid), ask(rows_sql(with_fill(rows, **more)), *calls, run=rid)

    def plain(v):
        if isinstance(v, dict):
            return {k: plain(x) for k, x in v.items() if k not in ("reason", "exit_reason", "filled_at")}
        return sorted((plain(x) for x in v), key=lambda x: json.dumps(x, sort_keys=True)) if isinstance(v, list) else v
    assert plain(a) == plain(b)


@needs_pg
def test_a_sale_the_engine_does_not_know_yet_is_no_second_one():
    rows = engine_rows(HOLD, TAKEN)
    rid, ev = str(rows["run"][-1]["id"]), rows["event"]
    e = {**ev[-1], "id": max(e["id"] for e in ev) + 1, "type": "ledger_mismatch", "payload": {"diffs": [{"kind": "foreign_fill", "symbol": "B", "activity": "x", "side": "sell", "qty": 23, "px": 102.96}]}}
    calls = (CLOSED, RESULTS, ORDERS, STATEMENT, TAPE)
    assert raw(rows_sql(rows), calls, rid) == raw(rows_sql({**rows, "event": [*ev, e]}), calls, rid)


def taken_book(seed: int, told: str) -> Book:
    """A book of two rules with takeovers for cash, new names and mergers for shares. `told`: the engine's one event of a takeover
    ("event"), or a fill for each rule in its place ("fill"), or both."""
    r, b, px, n = random.Random(seed), Book(), {}, 0
    px = {f"S{i}": r.uniform(20, 300) for i in range(8)}
    for _ in range(32):
        for at in ("14:31", "14:35"):
            held = sorted({k[1] for k in b.held})
            if not held or r.random() > .3:
                continue
            s, what = r.choice(held), r.choice(("cash", "cash", "name", "shares"))
            if what == "cash":
                p, mine = round(px[s] * 1.1, 2), sorted(k for k in b.held if k[1] == s)
                if told != "fill":
                    b.event(at, "cash_merger_booked", {"symbol": s, "qty": float(sum(b.held[k]["qty"] for k in mine)), "price": p, "cash": 1, "ex_date": str(b.d), "ref": "x"})
                for k in mine:
                    if told != "event":
                        b.event(at, "multi_day_fill", {"strategy": k[0], "symbol": s, "side": "sell", "qty": b.held[k]["qty"], "px": p, "reason": "cash_merger"})
                    del b.held[k]
                if r.random() < .5:
                    px[s] = r.uniform(20, 300)  # another company gets the ticker, and may be bought the same day
                else:
                    del px[s]
            elif min(h["qty"] for k, h in b.held.items() if k[1] == s) > 3:
                n += 1
                ratio = .5 if what == "shares" else None
                b.change(s, f"N{n}", ratio, at=at)
                px[f"N{n}"] = px.pop(s) / (ratio or 1)
        for s in px:
            px[s] *= r.gauss(1, .02)
        if b.held and r.random() < .3:
            b.dividend(r.choice(sorted({k[1] for k in b.held})), round(r.uniform(1, 20), 2), at="14:55")
        for rule in ("tm", "mom"):
            for k in sorted(x for x in b.held if x[0] == rule):
                if r.random() < .15:
                    q_ = b.held[k]["qty"]
                    b.fill("sell", k[1], q_ // 2 if q_ > 1 and r.random() < .5 else q_, round(px[k[1]], 4), rule)
            for s in r.sample(sorted(px), min(4, len(px))):
                if (rule, s) not in b.held and len([x for x in b.held if x[0] == rule]) < 4 and r.random() < .5:
                    b.fill("buy", s, r.randint(4, 40), round(px[s], 4), rule, "20:52")
        b.day(**px)
    return b


@needs_pg
@pytest.mark.parametrize("seed", [*range(12), 95, 135])  # the last two: a merger for shares and a takeover for cash of one stock on one morning
def test_a_book_with_takeovers_answers_like_one_whose_engine_wrote_the_sales(seed):
    e, f, both = (taken_book(seed, told) for told in ("event", "fill", "both"))
    assert len([1 for x in e.ev if x[1] == "cash_merger_booked"]) >= 4 and e.pos == f.pos == both.pos
    d = e.days
    calls = [*ALL[1:], "public.kb_book_closed({r}, 1000)", f"public.kb_results({{r}}, '{d[10]}', '{d[20]}')", f"public.kb_book({{r}}, '{d[10]}')", f"public.kb_statement({{r}}, '{d[5]}')", f"public.kb_statement({{r}}, '{d[-1]}')",
             TAPE, f"public.kb_tape({{r}}, 500, '{d[15]}')"]
    want = under({}, [[c for c in x] if isinstance(x, list) else {k: v for k, v in x.items() if k != "corporate_actions"} for x in ask(f.sql(), *calls)])
    for b in (e, both):
        got = under({}, [x if isinstance(x, list) else {k: v for k, v in x.items() if k != "corporate_actions"} for x in ask(b.sql(), *calls)])
        assert got == want


@needs_pg
def test_a_part_of_a_takeover_that_is_booked_late_is_a_sale_of_its_own():
    b = Book()
    b.fill("buy", "A", 10, 100.0)
    b.day()
    b.event("14:31", "cash_merger_booked", {"symbol": "A", "qty": 10.0, "price": 110.0, "cash": 1100, "ref": "x"})
    b.fill("buy", "A", 4, 101.0, "mom", "14:40")  # its execution came after the takeover
    b.event("14:41", "cash_merger_booked", {"symbol": "A", "qty": 4.0, "price": 110.0, "cash": 440, "ref": "y"})
    b.held = {}
    b.day()
    closed, res, orders, tape = ask(b.sql(), CLOSED, RESULTS, ORDERS, TAPE)
    assert sorted((t["strategy"], t["qty"], t["venue_px"]) for t in tape if t["side"] == "sell") == [("mom", 4, 110), ("tm", 10, 110)]
    assert stocks(res, "contribution_usd") == {"A": (136,)} and page(None, {"positions": []}, orders, closed) == {"A": 136}


# ---------------------------------------------------------------- R29-APP-2: a spin-off

SPUN = ("ca_spinoff", "B|2026-08-04", 0.5)


@needs_pg
@pytest.mark.parametrize(("plan", "rules"), [(HOLD, 1), (HOLD, 2), ((("B", "C"), None, ("C",)), 1)])
def test_a_spin_off_moves_its_cost_from_the_parent_to_the_new_stock(plan, rules):
    calls = (*ALL, "public.kb_results({r}, '2026-08-04')", "public.kb_book({r}, '2026-08-03')", "public.kb_results({r}, '2026-08-05')", "public.kb_book({r}, '2026-08-04')")
    closed, res, orders, book, week, monday, last, tuesday = engine(SPUN, plan=plan, calls=calls, rules=rules)
    moved = 225.66 * rules
    assert book["spin_offs"] == tuesday["spin_offs"] == [{"parent": "B", "symbol": "BW", "usd": moved}] and "spin_offs" not in monday
    if rules == 1:
        assert [(c["symbol"], c["pnl_usd"]) for c in closed if c["symbol"] == "BW"] == [("BW", -8.45)]
        assert stocks(res, "state", "contribution_usd", "contribution_pct")["BW"] == ("sold", -8.45, -3.74)
    # each stock: what it is worth above its cost now (Portfolio), and what its sales brought (Closed; a part sold: its own result)
    for s, (usd, gain) in stocks(res, "contribution_usd", "open_gain_usd").items():
        sold = sum(c["pnl_usd"] + c["dividends"] for c in closed if c["symbol"] == s)
        if s != "BW" or rules == 1:
            assert abs(usd - (gain or 0) - sold) < 0.05, (s, usd, gain, sold)
    for start, r in ((None, res), (monday, week), (tuesday, last)):
        since = r["from"]
        got, want = page(start, book, [o for o in orders if o["session"] >= since], closed if since < "2026-08-05" else [c for c in closed if c["closed_session"] >= since]), {k: v[0] for k, v in stocks(r, "contribution_usd").items()}
        assert set(got) >= set(want) and all(abs(got[k] - want.get(k, 0)) < 0.03 for k in got), (since, got, want)
        assert abs(r["total"]["other_usd"]) < 0.1
    # in a period after it nothing moves any more
    old = engine(SPUN, plan=plan, calls=calls, rules=rules, old=True)
    assert old[6]["stocks"] == last["stocks"] and stocks(old[1], "contribution_usd")["BW"][0] > 200 * rules


@needs_pg
def test_a_spin_off_is_found_under_the_names_of_now():
    b = Book()
    b.fill("buy", "A", 10, 100.0)
    b.day()
    b.event("14:31", "spin_off_adopted", {"parent": "A", "symbol": "AW", "qty": 5, "cost_basis": 200.0, "ref": "x"})
    b.held[("tm", "A")]["cost"] = 80.0
    b.held[("tm", "AW")] = {"qty": 5, "cost": 40.0, "px": 40.0, "day": str(b.d), "div": 0.0}
    b.day(A=82, AW=43)
    b.change("A", "AN")
    b.change("AW", "W")
    b.day()
    closed, res, orders, book = ask(b.sql(), *ALL)
    assert stocks(res, "contribution_usd", "contribution_pct") == {"AN": (20, 2.5), "W": (15, 7.5)}
    assert page(None, book, orders, closed) == {"AN": 20, "W": 15}


# ---------------------------------------------------------------- the second person's review of round 28


@needs_pg
@pytest.mark.parametrize("sold_later", [False, True])
def test_the_sale_of_a_stock_keeps_its_own_cost_when_another_one_of_that_day_gets_its_name(sold_later):
    b = Book()
    b.fill("buy", "A", 10, 100.0)
    b.fill("buy", "C", 10, 50.0)  # the same rule, the same day
    b.day()
    b.fill("sell", "A", 10, 101.0)
    b.day()
    b.change("C", "A")
    b.day(A=52)
    if sold_later:
        b.fill("sell", "A", 10, 53.0)
        b.day()
    closed, res, orders, book = ask(b.sql(), *ALL)
    assert [(c["symbol"], c["qty"], c["avg_cost"], c["pnl_usd"]) for c in closed] == [("A", 10, 50, 30)] * sold_later + [("A", 10, 100, 10)]
    assert [(s["avg_cost"], s["pnl_usd"], s["closed"]) for w in res["weeks"] for s in w["sales"]] == [(100, 10, True)] + [(50, 30, True)] * sold_later
    assert stocks(res, "contribution_usd", "realized_usd") == {"A": (40 if sold_later else 30, 40 if sold_later else 10)}
    assert page(None, book, orders, closed) == {"A": 40 if sold_later else 30}


@needs_pg
def test_a_rule_that_keeps_its_stock_while_another_rules_stock_gets_the_name_has_one_holding():
    b = Book()
    b.fill("buy", "A", 10, 100.0)
    b.fill("buy", "C", 10, 50.0, "mom")
    b.day()
    b.change("C", "A")
    b.day()
    b.fill("sell", "A", 10, 104.0)
    b.day()
    closed, res, *_ = ask(b.sql(), *ALL)
    assert [(c["rule"], c["qty"], c["opened_session"], c["pnl_usd"]) for c in closed] == [("tm", 10, "2026-01-05", 40)]
    assert stocks(res, "contribution_usd", "realized_usd") == {"A": (40, 40)}


@needs_pg
def test_a_dividend_and_a_split_count_for_the_stock_that_had_the_name_that_day():
    b = Book()
    b.fill("buy", "A", 10, 100.0)
    b.fill("buy", "C", 10, 50.0)
    b.day()
    b.split("A", 2)
    b.dividend("A", 6.0)  # booked and sold before the next close: only the event has it
    b.fill("sell", "A", 20, 51.0)
    b.day()
    b.fill("sell", "C", 4, 55.0)
    b.day()
    b.change("C", "A")
    b.fill("sell", "A", 6, 60.0)
    b.day()
    closed, res, orders, book = ask(b.sql(), *ALL)
    assert [(c["symbol"], c["qty"], c["avg_cost"], c["pnl_usd"], c["dividends"]) for c in closed] == [("A", 10, 50, 80, 0), ("A", 20, 50, 20, 6)]
    assert [(s["qty"], s["avg_cost"], s["pnl_usd"]) for w in res["weeks"] for s in w["sales"]] == [(20, 50, 20), (4, 50, 20), (6, 50, 60)]
    assert stocks(res, "contribution_usd", "realized_usd", "dividends") == {"A": (106, 100, 6)}
    assert page(None, book, orders, closed) == {"A": 106}


# ---------------------------------------------------------------- what the web test reads (apps/web/src/auditloop28.test.ts)

ANSWERS = ROOT / "apps/web/src/testkit.auditloop28.answers.json"


def answers() -> dict:
    """The engine's three days with B renamed to BN on the second: the page's answers from before 0132 (`old`) and from now (`new`)."""
    calls = (BOOK, "public.kb_book({r}, '2026-08-03')", ORDERS, CLOSED)
    out = {k: dict(zip(("book", "start", "orders", "closed"), engine(("ca_rename", "B|2026-08-04", "BN"), old=k == "old", calls=calls), strict=True)) for k in ("old", "new")}
    for a in out.values():
        for b in (a["book"], a["start"]):
            b.pop("reconciled")
    return out


@needs_pg
def test_the_web_test_reads_the_answers_of_this_database():
    assert json.loads(ANSWERS.read_text()) == answers()


# ---------------------------------------------------------------- and apps/web/src/auditloop29.test.ts

ANSWERS29 = ROOT / "apps/web/src/testkit.auditloop29.answers.json"


def answers29() -> dict:
    """The engine's three days with B taken over for cash, and with BW spun off from B, both before the open of the second."""
    calls = (BOOK, "public.kb_book({r}, '2026-08-03')", ORDERS, CLOSED, TAPE, STATEMENT)
    out = {k: dict(zip(("book", "start", "orders", "closed", "tape", "statement"), engine(f, plan=HOLD, calls=calls), strict=True)) for k, f in (("taken", TAKEN), ("spun", SPUN))}
    for a in out.values():
        for b in (a["book"], a["start"]):
            b.pop("reconciled")
    return out


@needs_pg
def test_the_web_test_of_round_29_reads_the_answers_of_this_database():
    assert json.loads(ANSWERS29.read_text()) == answers29()
