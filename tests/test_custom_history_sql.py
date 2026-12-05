"""#1015: the SQL side of the custom lists' history downloads (migration 0062): kb_request_history (the dashboard's
"Download 10 years of history?" -> Yes), kb_history_status (each ticker's status), the table's rights and the one-time
backfill. Needs a scratch Postgres with the migrations applied (KAIBOT_TEST_PG; CI makes one); skipped otherwise."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
from pathlib import Path

import pytest

PG = os.environ.get("KAIBOT_TEST_PG")
pytestmark = pytest.mark.skipif(not PG, reason="set KAIBOT_TEST_PG to a scratch Postgres with migration 0062 applied")
OWNER, OTHER = "00000000-0000-0000-0000-000000000001", "00000000-0000-0000-0000-000000000002"
M62 = Path(__file__).resolve().parents[1] / "migrations" / "0062_custom_list_history.sql"
SETUP = f"""
delete from kaibot.history_request; delete from kaibot.ticker_list;
insert into auth.users (id) values ('{OWNER}'), ('{OTHER}') on conflict do nothing;
insert into kaibot.owner (user_id) values ('{OWNER}') on conflict do nothing;
"""


def psql(sql: str, uid: str | None = OWNER, check: bool = True, role: str | None = None):
    pre = f"set test.uid = '{uid or ''}';\n" + (f"set role {role};\n" if role else "")
    r = subprocess.run(["psql", *shlex.split(PG), "-tA", "-q", "-v", "ON_ERROR_STOP=1"], input=pre + sql,
                       capture_output=True, text=True)
    if check and r.returncode:
        raise AssertionError(r.stderr)
    return r


def call(sql: str, uid: str | None = OWNER):
    return json.loads(psql(f"select {sql};", uid).stdout.strip().splitlines()[-1])


def error(sql: str, uid: str | None = OWNER) -> str:
    r = psql(f"select {sql};", uid, check=False)
    assert r.returncode, "expected an error"
    return r.stderr


def status(*syms: str) -> dict[str, dict]:
    arr = "array[" + ",".join(f"'{s}'" for s in syms) + "]::text[]"
    return {i["symbol"]: i for i in call(f"public.kb_history_status({arr})")["items"]}


@pytest.fixture(autouse=True)
def clean():
    psql(SETUP, uid=None)


def test_owner_only():
    assert "not authorised" in error("public.kb_request_history(array['NBIS'])", OTHER)
    assert "not authorised" in error("public.kb_history_status(array['NBIS'])", None)


def test_yes_queues_new_tickers_once_and_skips_what_the_night_downloads_anyway():
    out = {i["symbol"]: i for i in call("public.kb_request_history(array[' nbis ', 'CRWV', 'AAPL', 'SPY', 'NBIS'])")
           ["items"]}
    assert list(out) == ["NBIS", "CRWV", "AAPL", "SPY"]
    assert out["NBIS"]["status"] == "queued" and out["NBIS"]["source"] == "owner" and out["CRWV"]["status"] == "queued"
    assert out["AAPL"] == {"symbol": "AAPL", "status": "ready", "in_index": True}  # the catalogue: never queued
    assert out["SPY"]["status"] == "ready" and out["SPY"]["in_index"] is True
    assert psql("select count(*) from kaibot.history_request;", None).stdout.strip() == "2"
    # asking again changes nothing for a queued, downloading or ready ticker
    psql("update kaibot.history_request set status = 'ready', store_key = 'CRWV', sessions = 600 "
         "where symbol = 'CRWV';", None)
    call("public.kb_request_history(array['NBIS', 'CRWV'])")
    s = status("NBIS", "CRWV", "PLTR")
    assert (s["NBIS"]["status"], s["CRWV"]["status"], s["CRWV"]["sessions"]) == ("queued", "ready", 600)
    assert s["PLTR"] == {"symbol": "PLTR", "status": "none", "in_index": False}


def test_a_failed_ticker_is_queued_again_with_its_reason_cleared():
    call("public.kb_request_history(array['ZZZQ'])")
    psql("update kaibot.history_request set status = 'failed', attempts = 3, reason = 'Alpaca does not know ZZZQ' "
         "where symbol = 'ZZZQ';", None)
    assert status("ZZZQ")["ZZZQ"]["reason"] == "Alpaca does not know ZZZQ"
    s = call("public.kb_request_history(array['ZZZQ'])")["items"][0]
    assert s["status"] == "queued" and s["reason"] is None


def test_refuses_bad_input_in_plain_words():
    assert "does not look like a US stock symbol" in error("public.kb_request_history(array['NB1S'])")
    assert "at least one ticker" in error("public.kb_request_history(array[]::text[])")
    many = "array[" + ",".join(f"'Q{chr(65 + i // 26)}{chr(65 + i % 26)}'" for i in range(41)) + "]"
    assert "at most 40" in error(f"public.kb_request_history({many})")
    psql("insert into kaibot.history_request (symbol) select 'Q' || chr(65 + i / 26 % 26) || chr(65 + i % 26) "
         "|| chr(65 + i / 676) from generate_series(0, 399) i;", None)
    assert "Too many downloads are waiting" in error("public.kb_request_history(array['NBIS'])")


def test_the_table_is_closed_to_the_api_roles_and_open_to_the_night_job():
    assert psql("select has_table_privilege('authenticated', 'kaibot.history_request', 'select'), "
                "has_table_privilege('anon', 'kaibot.history_request', 'select'), "
                "has_table_privilege('service_role', 'kaibot.history_request', 'update'), "
                "has_table_privilege('service_role', 'kaibot.history_request', 'delete'), "
                "has_function_privilege('anon', 'public.kb_request_history(text[])', 'execute'), "
                "has_function_privilege('authenticated', 'public.kb_history_status(text[])', 'execute');",
                None).stdout.strip() == "f|f|t|f|f|t"


def test_backfill_queues_the_tickers_already_in_lists_once():
    psql(f"""insert into kaibot.ticker_list (owner, name, symbols) values
             ('{OWNER}', 'AI', array['NBIS', 'CRWV', 'AAPL']), ('{OWNER}', 'Cloud', array['CRWV', 'FSLY']);
             insert into kaibot.history_request (symbol, status, store_key) values ('FSLY', 'ready', 'FSLY');""", None)
    for _ in range(2):  # the file is safe to apply twice: nothing is queued twice, nothing ready is touched
        r = subprocess.run(["psql", *shlex.split(PG), "-q", "-v", "ON_ERROR_STOP=1", "-f", str(M62)],
                           capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
    rows = psql("select symbol, status, source from kaibot.history_request order by symbol;", None).stdout.split()
    assert rows == ["CRWV|queued|backfill", "FSLY|ready|owner", "NBIS|queued|backfill"]
    import re

    code = "\n".join(ln.split("--")[0] for ln in M62.read_text().lower().splitlines())
    assert not re.search(r"(^|;)\s*(drop|truncate|delete)\b", code, re.M)  # no statement that needs confirming
