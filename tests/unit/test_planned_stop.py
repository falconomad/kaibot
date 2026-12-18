"""Audit 3 10D.1 (#852): scripts/planned_stop.py records a planned stop through `kb_planned_stop` (migration 0057),
so the alarms off the Mac do not page for `service.sh stop|hold`; `clear` ends it. Never fatal; the key is never
printed. A local HTTP server stands in for Supabase."""

from __future__ import annotations

import http.server
import importlib.util
import json
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("kaibot_planned_stop", ROOT / "scripts" / "planned_stop.py")
ps = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ps)
BERLIN = timezone(timedelta(hours=1))


@pytest.fixture
def world(monkeypatch, tmp_path):
    calls = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            calls.append((self.path, json.loads(self.rfile.read(n).decode()), self.headers.get("apikey"),
                          self.headers.get("Authorization")))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"ok": true, "cleared": 2}')

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    for k in ps.KEYS:
        monkeypatch.delenv(k, raising=False)
    env = tmp_path / ".env"
    env.write_text(f"SUPABASE_URL=http://127.0.0.1:{srv.server_address[1]}\nSUPABASE_SERVICE_KEY=sb_secret_x\n"
                   "APCA_API_SECRET_KEY=never-read\n")
    yield calls, env
    srv.shutdown()


def test_next_start_is_the_next_weekday_at_the_start_hour_plus_30_minutes():
    fri_evening = datetime(2026, 12, 4, 20, 0, tzinfo=BERLIN)
    assert ps.next_start(fri_evening, 15) == datetime(2026, 12, 7, 15, 30, tzinfo=BERLIN)  # Monday
    tue_morning = datetime(2026, 12, 1, 9, 0, tzinfo=BERLIN)
    assert ps.next_start(tue_morning, 15) == datetime(2026, 12, 1, 15, 30, tzinfo=BERLIN)


def test_stop_records_until_the_next_start_and_hold_until_cleared(world, capsys):
    calls, env = world
    now = datetime(2026, 12, 4, 20, 0, tzinfo=BERLIN)
    assert ps.main(["stop", "--env-file", str(env)], now=now) == 0
    assert ps.main(["stop", "--hold", "--env-file", str(env)], now=now) == 0
    assert ps.main(["clear", "--env-file", str(env)]) == 0
    (p1, a1, key, auth), (_, a2, _, _), (_, a3, _, _) = calls
    assert p1 == "/rest/v1/rpc/kb_planned_stop" and key == "sb_secret_x" and auth is None
    assert a1["p_action"] == "stop" and a1["p_until"] == "2026-12-07T13:30:00+01:00"  # O6-11: 13:00 Berlin + 30 min
    assert a2["p_until"] is None and a3 == {"p_action": "clear"}
    out = capsys.readouterr()
    assert "sb_secret_x" not in out.out + out.err and "planned stops cleared: 2" in out.out


def test_not_recorded_is_said_never_fatal(world, tmp_path, capsys):
    assert ps.main(["stop", "--env-file", str(tmp_path / "none.env")]) == 1
    bad = tmp_path / "bad.env"
    bad.write_text("SUPABASE_URL=http://127.0.0.1:9\nSUPABASE_SERVICE_KEY=sb_secret_x\n")
    assert ps.main(["stop", "--env-file", str(bad)]) == 1
    assert "the alarms will page" in capsys.readouterr().err
