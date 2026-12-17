"""Audit 7 X7-3 (#1673, migration 0098): a notification "device" must be a real push service.

Before: `kb_notify_subscribe` took any https URL as a Web Push endpoint (0074's table check: `^https://...`), with no
length limit on the endpoint or the keys, and `notify-send/webpush.ts` POSTed to any https address. Whoever held the
owner's session for a minute could add their own server as "iPhone" and receive every plan, order and safety message
from then on (and make the Edge Function call any https host).

Now (0098 and webpush.ts) only the hosts of the push services browsers use are accepted, each from its vendor's docs
(17 Dec 2026): Apple `*.push.apple.com`, Google `fcm.googleapis.com` (and the legacy `android.googleapis.com` GCM
endpoints), Mozilla `updates.push.services.mozilla.com`, Microsoft `*.notify.windows.com`. Endpoint at most 1024
characters, p256dh and auth at most 200. An existing device outside the list is switched off (not deleted; the owner
removes it in Settings) and its queued deliveries expire. A new device is announced to the other devices.

File checks run everywhere; the node check needs Node with --experimental-strip-types (22.6+); the SQL checks need
KAIBOT_TEST_PG (CI and KAIBOT_TEST_PG_AUTO=1 build it)."""

# ruff: noqa: E501  (the SQL reads best whole)
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MIG = next((ROOT / "migrations").glob("0098_*.sql"))
WEBPUSH = ROOT / "supabase" / "functions" / "notify-send" / "webpush.ts"
INDEX = ROOT / "supabase" / "functions" / "notify-send" / "index.ts"
PG = os.environ.get("KAIBOT_TEST_PG")
needs_pg = pytest.mark.skipif(not PG, reason="set KAIBOT_TEST_PG to a scratch Postgres with the migrations applied")
OWNER, OTHER = "00000000-0000-0000-0000-000000000001", "00000000-0000-0000-0000-000000000002"

GOOD = [
    "https://web.push.apple.com/QGxv-Z3P1aBc",
    "https://fcm.googleapis.com/fcm/send/dQw4w9WgXcQ:APA91bH",
    "https://android.googleapis.com/gcm/send/ABCD1234",
    "https://updates.push.services.mozilla.com/wpush/v2/gAAAAABk",
    "https://wns2-par02p.notify.windows.com/w/?token=BQYAAAB",
]
BAD = [
    "https://collector.example/p",                        # the audit's proof of concept
    "https://fcm.googleapis.com.evil.example/fcm/send/x",  # look-alike suffix
    "https://evilpush.apple.com/x",                       # not a subdomain of push.apple.com
    "https://fcm.googleapis.com@evil.example/x",          # user-info trick
    "https://fcm.googleapis.com:8443/x",                  # another port
    "http://fcm.googleapis.com/fcm/send/x",               # not https
    "https://push.services.mozilla.com.example/x",
    "https://notify.windows.com.example/x",
    "https://fcm.googleapis.com",                         # no path
    "https://fcm.googleapis.com\\@evil.example/x",
]


# ---------------------------------------------------------------- the files


def _code(path: Path) -> str:
    return "\n".join(ln for ln in path.read_text().splitlines() if not ln.lstrip().startswith("--")).lower()


def test_x7_3_migration_is_additive_and_guarded():
    text = MIG.read_text()
    assert "if lvl > 98 then" in text and "'0098 is older than this database" in text
    s = _code(MIG)
    assert not re.search(r"\b(drop|truncate)\b|\bdelete from\b", s)
    assert not re.search(r"\bupdate kaibot\.(?!notify_)", s)
    assert re.search(r"^begin;|^commit;", s, re.M) is None  # one transaction is the applier's (and the tests')


def test_x7_3_the_same_hosts_in_the_database_and_the_sender():
    sql, ts = MIG.read_text(), WEBPUSH.read_text()
    for host in (r"push\.apple\.com", r"fcm\.googleapis\.com", r"android\.googleapis\.com",
                 r"updates\.push\.services\.mozilla\.com", r"notify\.windows\.com"):
        assert host in sql, host
        assert host in ts, host


def test_x7_3_the_sender_checks_before_it_posts_and_never_follows_a_redirect():
    src = INDEX.read_text()
    body = src[src.index("async function sendWeb("):src.index("async function sendExpo(")]
    assert body.index("isPushEndpoint(d.endpoint)") < body.index("pushRequest(")
    assert 'redirect: "error"' in body


def _node_strip_types() -> bool:
    node = shutil.which("node")
    if not node:
        return False
    r = subprocess.run([node, "--experimental-strip-types", "-e", "1"], capture_output=True, text=True)
    return r.returncode == 0


@pytest.mark.skipif(not _node_strip_types(), reason="needs Node 22.6+ (--experimental-strip-types)")
def test_x7_3_webpush_refuses_any_other_host(tmp_path):
    script = tmp_path / "check.mts"
    script.write_text(
        f"import {{ isPushEndpoint, pushRequest }} from {json.dumps(WEBPUSH.as_uri())};\n"
        f"const good = {json.dumps(GOOD)}, bad = {json.dumps(BAD)};\n"
        "const out: Record<string, unknown> = { good: good.map(isPushEndpoint), bad: bad.map(isPushEndpoint),\n"
        "  long: isPushEndpoint('https://fcm.googleapis.com/' + 'x'.repeat(1000)) };\n"
        "try { await pushRequest({ endpoint: bad[0], p256dh: '', auth: '' }, { title: 't', body: 'b', url: '/' },\n"
        "  { publicKey: '', privateJwk: '{}', subject: 'https://x' }); out.post = 'sent'; }\n"
        "catch (e) { out.post = String((e as Error).message); }\n"
        "console.log(JSON.stringify(out));\n")
    r = subprocess.run(["node", "--experimental-strip-types", "--no-warnings", str(script)],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-2000:]
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["good"] == [True] * len(GOOD)
    assert out["bad"] == [False] * len(BAD)
    assert out["long"] is False
    assert "push service" in out["post"] and "https" in out["post"]


# ---------------------------------------------------------------- the database


def psql(sql: str, uid: str = OWNER) -> str:
    r = subprocess.run(["psql", *shlex.split(PG or ""), "-X", "-tA", "-q", "-v", "ON_ERROR_STOP=1"],
                       input=f"set test.uid = '{uid}';\n" + sql, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-2000:]
    return r.stdout.strip()


SEED = f"""insert into auth.users (id) values ('{OWNER}'), ('{OTHER}') on conflict do nothing;
      insert into kaibot.owner (user_id) values ('{OWNER}') on conflict do nothing;"""


def _sub(endpoint: str, p256dh: str = "BPk", auth: str = "au", device: str = "iPhone", channel: str = "webpush") -> str:
    def q(x: str) -> str:
        return "'" + x.replace("'", "''") + "'"
    return (f"select public.kb_notify_subscribe({q(channel)}, {q(endpoint)}, {q(p256dh)}, {q(auth)}, {q(device)}, "
            "null, null, null, 'Europe/Berlin')->>'ok';")


@needs_pg
def test_x7_3_subscribe_takes_every_real_push_service():
    lines = "\n".join(_sub(e, device=f"d{i}") for i, e in enumerate(GOOD))
    out = psql(f"""begin; {SEED}
      set local role authenticated;
      {lines}
      {_sub("ExponentPushToken[abc123XYZ]", "", "", "Android", "expo")}
      rollback;""").splitlines()
    assert out == ["true"] * (len(GOOD) + 1)


@needs_pg
@pytest.mark.parametrize("endpoint", BAD, ids=range(len(BAD)))
def test_x7_3_subscribe_refuses_any_other_host(endpoint):
    with pytest.raises(AssertionError, match="not a browser's push service"):
        psql(f"begin; {SEED} set local role authenticated; {_sub(endpoint)} rollback;")


@needs_pg
def test_x7_3_subscribe_caps_the_lengths():
    for args in ((GOOD[1] + "x" * 1000,), (GOOD[0], "k" * 201), (GOOD[0], "k", "a" * 201)):
        with pytest.raises(AssertionError, match="too long"):
            psql(f"begin; {SEED} set local role authenticated; {_sub(*args)} rollback;")
    ok = psql(f"begin; {SEED} set local role authenticated; {_sub(GOOD[1][:30] + 'x' * (1024 - 30), 'k' * 200, 'a' * 200)} rollback;")
    assert ok == "true"


@needs_pg
def test_x7_3_the_table_refuses_an_active_device_elsewhere_even_without_the_function():
    with pytest.raises(AssertionError, match="notify_device_push_service"):
        psql(f"""begin; {SEED}
          insert into kaibot.notify_device (user_id, channel, endpoint, p256dh, auth, device)
          values ('{OWNER}', 'webpush', 'https://collector.example/p', 'k', 'a', 'iPhone'); rollback;""")
    with pytest.raises(AssertionError, match="notify_device_push_service"):
        psql(f"""begin; {SEED}
          insert into kaibot.notify_device (user_id, channel, endpoint, p256dh, auth, device)
          values ('{OWNER}', 'webpush', '{GOOD[0]}', repeat('k', 201), 'a', 'iPhone'); rollback;""")
    # switched off, it may stay (the owner removes it in Settings)
    assert psql(f"""begin; {SEED}
          insert into kaibot.notify_device (user_id, channel, endpoint, p256dh, auth, device, active)
          values ('{OWNER}', 'webpush', 'https://collector.example/p', 'k', 'a', 'iPhone', false) returning active;
          rollback;""") == "f"


@needs_pg
def test_x7_3_the_migration_switches_off_an_existing_device_elsewhere_and_expires_its_queue():
    """Run 0098 again over a table as it was before it: the collector is switched off, its queued delivery expires,
    the real device and its delivery are untouched, and the owner still sees both (to remove the collector)."""
    out = psql(f"""begin; {SEED}
      update kaibot.notify_config set dry_run = false where true;
      alter table kaibot.notify_device drop constraint notify_device_push_service;
      insert into kaibot.notify_device (user_id, channel, endpoint, p256dh, auth, device) values
        ('{OWNER}', 'webpush', 'https://collector.example/p', 'k', 'a', 'iPhone'),
        ('{OWNER}', 'webpush', '{GOOD[0]}', 'k', 'a', 'iPhone');
      select kaibot.notify_emit('x7-3', 'safety', 'T', 'B', '/safety', 't', null, now() + interval '1 hour');
      \\i {MIG}
      select string_agg(d.endpoint || '=' || d.active || '/' || dl.status, ' ' order by d.endpoint)
        from kaibot.notify_device d join kaibot.notify_delivery dl on dl.device_id = d.id;
      select count(*) from pg_constraint where conname = 'notify_device_push_service' and convalidated;
      set local role authenticated;
      select jsonb_array_length(public.kb_notify_status()->'devices');
      select public.kb_notify_unsubscribe('https://collector.example/p')->>'ok';
      rollback;""").splitlines()
    assert out[-4:] == [f"https://collector.example/p=false/expired {GOOD[0]}=true/pending", "1", "2", "true"]


@needs_pg
def test_x7_3_a_new_device_is_announced_to_the_others_only():
    out = psql(f"""begin; {SEED}
      update kaibot.notify_config set dry_run = false where true;
      set local role authenticated;
      {_sub(GOOD[0], device="iPhone")}
      reset role;
      select count(*) from kaibot.notify_message where key like 'device_added:%';
      set local role authenticated;
      {_sub(GOOD[1], device="Mac")}
      {_sub(GOOD[1], device="Mac")}
      reset role;
      select string_agg(d.device || ': ' || m.title || ' | ' || m.body || ' | ' || m.url || ' | ' || m.category, E'\\n' order by d.id)
        from kaibot.notify_message m join kaibot.notify_delivery dl on dl.message_id = m.id
        join kaibot.notify_device d on d.id = dl.device_id where m.key like 'device_added:%';
      rollback;""").splitlines()
    assert out[0] == "true" and out[1] == "0"  # the first device: nobody to tell
    assert out[2:4] == ["true", "true"]
    assert len(out) == 5, out  # one announcement, to the iPhone only; the re-subscribe of the Mac adds none
    assert out[4].startswith("iPhone: A new device gets kaibo's notifications | ")
    assert "\u201cMac\u201d, via Google" in out[4] and "If it was not you, remove it in Settings" in out[4]
    assert out[4].endswith("| /settings | safety")
