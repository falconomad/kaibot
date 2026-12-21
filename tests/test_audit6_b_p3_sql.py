"""Audit 6 B6-6 and B6-8 (#1588, migrations 0091 and 0092). B6-6: no function body has an UPDATE or DELETE without
WHERE, and the owner's test notification pokes the sender at once and says whether it could. B6-8 (at the end):
every second-factor change is in the change log.

Supabase's API loads pg-safeupdate, which refuses an UPDATE/DELETE without WHERE (0081). `kaibot.notify_poke` had
one, so "Send a test notification" from the dashboard failed its poke silently and answered ok. The scratch
Postgres has no pg-safeupdate, so the first check reads every live body (every migration applied) for such a
statement, the rule the extension enforces. Needs KAIBOT_TEST_PG (CI and KAIBOT_TEST_PG_AUTO=1 build it)."""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess

import pytest

PG = os.environ.get("KAIBOT_TEST_PG")
pytestmark = pytest.mark.skipif(not PG, reason="set KAIBOT_TEST_PG to a scratch Postgres")
OWNER = "00000000-0000-0000-0000-000000000001"


def psql(sql: str, uid: str = "") -> str:
    r = subprocess.run(["psql", *shlex.split(PG or ""), "-tA", "-q", "-v", "ON_ERROR_STOP=1"],
                       input=f"set test.uid = '{uid}';\n" + sql, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-2000:]
    return r.stdout.strip()


def _strip(body: str) -> str:
    body = re.sub(r"/\*.*?\*/", " ", body, flags=re.S)
    body = re.sub(r"--[^\n]*", " ", body)
    return re.sub(r"'(?:[^']|'')*'", "''", body)


def test_b6_6_no_function_updates_or_deletes_without_where():
    rows = json.loads(psql("""select json_agg(json_build_object('f', n.nspname || '.' || p.proname, 'src', p.prosrc))
      from pg_proc p join pg_namespace n on n.oid = p.pronamespace where n.nspname in ('kaibot', 'public');"""))
    bad = []
    for r in rows:
        for stmt in _strip(r["src"]).split(";"):
            s = " ".join(stmt.split()).lower()
            m = re.search(r"(?:^|\b(?:then|else|loop|begin|do)\s+)"
                          r"(update\s+(?:only\s+)?[a-z_.\"]+\s+(?:as\s+\w+\s+)?set\b|delete\s+from\b)(.*)$", s)
            if m and not re.search(r"\bwhere\b", m[2]):
                bad.append(f"{r['f']}: {m[1]}{m[2][:80]}")
    assert not bad, f"pg-safeupdate refuses these on the API path: {bad}"


def test_b6_6_the_test_notification_pokes_and_says_so():
    # only this test's rows: another SQL test in the same shard may have committed factor changes before it
    out = psql(f"""begin;
      create temp table b6_8_before on commit drop as select coalesce(max(id), 0) as m from kaibot.change_log;
      insert into auth.users (id) values ('{OWNER}') on conflict do nothing;
      insert into kaibot.owner (user_id) values ('{OWNER}') on conflict do nothing;
      update kaibot.notify_config set last_poke_at = null where true;
      set local role authenticated;
      select public.kb_notify_subscribe('webpush', 'https://web.push.apple.com/B66', 'BPk', 'au', 'iPhone',
             '{{plan,order,safety}}', null, null, 'Europe/Berlin')->>'ok';
      select public.kb_notify_test('https://web.push.apple.com/B66')::text;
      reset role;
      select last_poke_at is not null from kaibot.notify_config;
      update kaibot.notify_config set sender_url = null where true;
      delete from kaibot.notify_message where category = 'test';
      set local role authenticated;
      select public.kb_notify_test('https://web.push.apple.com/B66')->>'poked';
      rollback;""", OWNER).splitlines()
    assert out[0] == "true"
    assert json.loads(out[1]) == {"ok": True, "devices": 1, "poked": True}
    assert out[2] == "t"
    assert out[3] == "false"  # no sender: the answer says the poke did not go


def test_b6_8_every_second_factor_change_is_in_the_change_log():
    """0092: the owner's factor added, verified and removed each leave a change-log row (id and role only)."""
    fid = "00000000-0000-0000-0000-0000000000f1"
    # only this test's rows: another SQL test in the same shard may have committed factor changes before it
    out = psql(f"""begin;
      create temp table b6_8_before on commit drop as select coalesce(max(id), 0) as m from kaibot.change_log;
      insert into auth.users (id) values ('{OWNER}') on conflict do nothing;
      insert into kaibot.owner (user_id) values ('{OWNER}') on conflict do nothing;
      insert into auth.mfa_factors (id, user_id, status) values ('{fid}', '{OWNER}', 'unverified');
      update auth.mfa_factors set status = 'verified' where id = '{fid}';
      delete from auth.mfa_factors where id = '{fid}';
      select what from kaibot.change_log where what like 'second factor %'
         and id > (select m from b6_8_before) order by id;
      rollback;""").splitlines()
    assert out == [f"second factor added (unverified) for account {OWNER} (owner)",
                   f"second factor verified for account {OWNER} (owner)",
                   f"second factor removed for account {OWNER} (owner)"]
    fn = "'kaibot.change_log_on_mfa_factor()'"
    assert psql(f"select has_function_privilege('authenticated', {fn}, 'execute');") == "f"
