"""Migration 0119: Custom's sizes and stock lists. A list's stocks are part of the saved version, so a later change or
deletion of the list changes no run. The file checks need nothing; the SQL checks need KAIBOT_TEST_PG."""

from __future__ import annotations

import re
from datetime import date

import pytest
from test_run_profiles_sql import OTHER, OWNER, PG, ROOT, db, do_save, err, j, needs_pg, psql, run_row, save_err  # noqa: F401

FILE = ROOT / "migrations" / "0119_run_profile_sizes_lists.sql"
FIVE = ["AAPL", "MSFT", "NVDA", "JPM", "XOM"]


def body() -> str:
    return "\n".join(x for x in FILE.read_text().splitlines() if not x.lstrip().startswith("--"))


def test_the_file_has_the_level_guard_and_drops_nothing():
    b = body().lower()
    assert "if lvl > 119 then" in b and b.strip().startswith("begin;") and b.strip().endswith("commit;")
    for bad in ("drop ", "delete ", "truncate ", "grant execute", " to anon", " to authenticated"):
        assert bad not in b, bad
    assert b.count("security definer set search_path = ''") == 3


def test_run_profile_check_is_0103s_with_two_lines_changed():
    def fn(p):
        t = p.read_text()
        i = t.index("create or replace function kaibot.run_profile_check(")
        return t[i:t.index("end $$;", i)].splitlines()

    old, new = fn(ROOT / "migrations" / "0103_run_profiles.sql"), fn(FILE)
    diff = [(a, b) for a, b in zip(old, new, strict=True) if a != b]
    (null_old, null_new), (ret_old, ret_new) = diff
    assert null_new == null_old.replace("f.type = 'number'", "f.type in ('number', 'int')")  # whole numbers too
    assert ret_old.strip() == "return p_settings;" and "run_profile_stocks(" in ret_new


def test_the_stocks_a_list_may_hold_are_the_index_members_the_engine_can_trade():
    from kaibot.ingest.sp500_pit import Membership

    t = body()
    i = t.index("insert into kaibot.profile_stock")
    got = re.findall(r"'([A-Z.]+)'", t[i:t.index("]) on conflict", i)])
    day = date(2026, 12, 23)
    ms = Membership.load(today=day)
    assert len(got) == len(set(got)) and set(got) == {ms.ticker_on(c, day) for c in ms.companies_on(day)}


@pytest.fixture(autouse=True)
def no_lists_left():
    yield
    if PG:
        psql("delete from kaibot.ticker_list where name like '% 0119';", role=None)


def make_list(name: str, symbols: list[str], uid: str = OWNER) -> int:
    arr = "array[" + ",".join(f"'{s}'" for s in symbols) + "]"
    return int(psql(f"insert into kaibot.ticker_list (owner, name, symbols) values ('{uid}', '{name}', {arr}) "
                    f"on conflict (owner, name) do update set symbols = excluded.symbols returning id;",
                    role=None).stdout.strip())


@needs_pg
@pytest.mark.usefixtures("db")
def test_a_list_is_copied_into_the_version_and_later_changes_wait_for_the_next_save():
    n = make_list("mine 0119", FIVE)
    want = {"universe": "list", "universe_list_id": n}
    p = do_save("custom", "list 0119", want)
    assert p["settings"] == {**want, "universe_symbols": FIVE} and p["effective"]["universe_symbols"] == FIVE
    rid = run_row(p["id"], 1)
    engine = lambda: j(f"public.kb_engine_run_profile({rid}, now())", role="service_role")  # noqa: E731
    assert engine()["settings"]["universe_symbols"] == FIVE
    assert do_save("custom", "list 0119 b", want, pid=p["id"])["version"] == 1  # a rename alone: no new version

    assert do_save("custom", "list 0119 c", {**want, "universe_list_id": float(n)})["settings"][
        "universe_symbols"] == FIVE  # 3.0 is 3

    make_list("mine 0119", [*FIVE[:4], "CVX", "KO"])  # the owner edits the list: the running version stays
    assert engine()["settings"]["universe_symbols"] == FIVE
    q = do_save("custom", "list 0119 b", {**want, "universe_symbols": FIVE, "level": "conservative"}, pid=p["id"])
    assert q["version"] == 2 and q["settings"]["universe_symbols"] == FIVE  # a level change sends the stored copy: kept
    e = save_err("custom", "list 0119 b", {**want, "universe_symbols": [*FIVE, "ZZZZZ"]}, pid=p["id"])
    assert "no daily prices for ZZZZZ" in e
    q = do_save("custom", "list 0119 b", want, pid=p["id"])  # the builder's save
    assert q["version"] == 3 and q["settings"]["universe_symbols"] == [*FIVE[:4], "CVX", "KO"]

    other = make_list("other 0119", ["ABBV", "CAT", "GE", "HD", "V"])  # another list: never the old one's stocks
    q = do_save("custom", "list 0119 d", {"universe": "list", "universe_list_id": n, "universe_symbols": FIVE})
    assert q["settings"]["universe_symbols"] == [*FIVE[:4], "CVX", "KO"]  # a new profile: the list as it is
    q = do_save("custom", "list 0119 d", {**q["settings"], "universe_list_id": other}, pid=q["id"])
    assert q["settings"]["universe_symbols"] == q["effective"]["universe_symbols"] == ["ABBV", "CAT", "GE", "HD", "V"]
    stale = {**q["settings"], "universe_symbols": FIVE, "level": "conservative"}  # an old app sends them once more
    assert do_save("custom", "list 0119 d", stale, pid=q["id"])["settings"]["universe_symbols"] == [
        "ABBV", "CAT", "GE", "HD", "V"]

    psql(f"delete from kaibot.ticker_list where id = {n};", role=None)
    assert engine()["settings"]["universe_symbols"] == [*FIVE[:4], "CVX", "KO"]
    e = save_err("custom", "list 0119 b", {**want, "max_names": 5}, pid=p["id"])
    assert "22023" in e and "HINT:  universe_list_id" in e  # gone: pick another list, or the stocks one by one
    back = do_save("custom", "list 0119 b", {"universe": "sp500"}, pid=p["id"])
    assert back["settings"] == {"universe": "sp500"}
    psql(f"update kaibot.run set status = 'ended' where id = {rid};", role=None)


@needs_pg
@pytest.mark.usefixtures("db")
def test_only_stocks_with_daily_prices_and_at_least_five():
    n = make_list("odd 0119", [*FIVE, "ZZZZZ", "GME"])
    e = save_err("custom", "odd 0119", {"universe": "list", "universe_list_id": n})
    assert "22023" in e and "HINT:  universe_list_id" in e and "no daily prices for GME, ZZZZZ" in e, e
    never = {"universe_exclude": ["ZZZZZ", "GME"]}
    ok = do_save("custom", "odd 0119", {"universe": "list", "universe_list_id": n, **never})
    assert ok["version"] == 1  # what it never holds does not matter
    e = save_err("custom", "few 0119", {"universe": "picked", "universe_symbols": FIVE[:4]})
    assert "at least 5 stocks" in e and "HINT:  universe_symbols" in e
    e = save_err("custom", "few 0119", {"universe": "picked", "universe_symbols": FIVE, "universe_exclude": ["XOM"]})
    assert "at least 5 stocks" in e
    e = save_err("custom", "few 0119", {"universe": "picked", "universe_symbols": [*FIVE, "SPY"]})
    assert "no daily prices for SPY" in e
    assert do_save("custom", "few 0119", {"universe": "picked", "universe_symbols": FIVE})["settings"][
        "universe_symbols"] == FIVE


@needs_pg
@pytest.mark.usefixtures("db")
def test_another_owners_list_is_not_yours():
    n = make_list("theirs 0119", FIVE, uid=OTHER)
    e = save_err("custom", "theirs 0119", {"universe": "list", "universe_list_id": n})
    assert "22023" in e and "HINT:  universe_list_id" in e
    assert "42501" in err("(select count(*) from kaibot.profile_stock)")
    got = psql("""select (select relrowsecurity from pg_class where oid = 'kaibot.profile_stock'::regclass),
      bool_or(has_function_privilege(r, 'kaibot.run_profile_stocks(text, jsonb)', 'execute')),
      bool_or(has_table_privilege(r, 'kaibot.profile_stock', 'insert, update, delete, truncate'))
      from unnest(array['anon', 'authenticated', 'service_role']) r;""", role=None).stdout.strip()
    assert got == "t|f|f"


@needs_pg
@pytest.mark.usefixtures("db")
def test_the_sizes_are_the_engines_off_by_default_and_no_nets():
    from kaibot.risk.portfolio import SIZES

    f = {x["key"]: x for x in j("public.kb_profile_capabilities()")["fields"]}
    assert f["size_by"]["options"] == list(SIZES) and f["size_by"]["default"] == "swings"
    assert (f["resize_off_pct"]["min"], f["resize_off_pct"]["max"], f["resize_off_pct"]["default"]) == (1, 100, None)
    assert (f["max_traded_pct"]["min"], f["max_traded_pct"]["max"], f["max_traded_pct"]["step"]) == (0.1, 10, 0.1)
    assert all(f[k]["live"] and not f[k]["is_net"] and f[k]["kinds"] == ["custom"]
               for k in ("size_by", "resize_off_pct", "max_traded_pct"))
    want = {"size_by": "score", "resize_off_pct": 15, "max_traded_pct": 0.5}
    p = do_save("custom", "sizes 0119", want)
    assert {k: p["effective"][k] for k in want} == want and p["nets_off"] == []
    off = do_save("custom", "sizes 0119 off", {"resize_off_pct": None, "max_traded_pct": None, "size_by": "swings"})
    assert off["nets_off"] == []
    for bad in ({"size_by": "atr"}, {"resize_off_pct": 0.5}, {"max_traded_pct": 11}, {"max_traded_pct": "1"}):
        e = save_err("custom", "sizes bad", bad)
        assert "22023" in e and f"HINT:  {next(iter(bad))}" in e, e
