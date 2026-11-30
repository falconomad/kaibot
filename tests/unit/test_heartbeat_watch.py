"""M20 9.5 (#729), audit 3 10D.1 (#852): the engine's heartbeat watched from outside its host
(scripts/heartbeat_watch.py).

One local HTTP server stands in for both Supabase (POST /rest/v1/rpc/kb_monitor_engine, migration 0057) and
Healthchecks.io (POST): alive or a planned stop -> success ping, exit 0; stale, error or missing -> /fail with the
reason, exit 1; an unregistered key, Supabase unreadable or no monitor key -> /fail, exit 2; no Healthchecks URL ->
no ping, the exit code is the alarm. No service key is read. Configuration only from the environment or the env file.
"""

from __future__ import annotations

import hashlib
import http.server
import importlib.util
import json
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("kaibot_heartbeat_watch", ROOT / "scripts" / "heartbeat_watch.py")
hw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hw)
KEY = "m" * 64


def answer(verdict: str, age: int = 20, msg: str = "") -> dict:
    return {"ok": True, "verdict": verdict, "age_s": age, "state": "market_closed", "error_since": None,
            "msg": msg or f"kaibot engine {verdict}: heartbeat {age} s old"}


@pytest.fixture
def world(monkeypatch):
    state = {"answer": answer("alive"), "status": 200, "pings": [], "calls": []}

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(n).decode()
            if self.path.startswith("/rest/v1/rpc/"):
                state["calls"].append((self.path, json.loads(body), self.headers.get("apikey"),
                                       self.headers.get("Authorization")))
                self.send_response(state["status"])
                self.end_headers()
                self.wfile.write(json.dumps(state["answer"]).encode())
                return
            state["pings"].append((self.path, body))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    for k in (*hw.KEYS, "SUPABASE_SERVICE_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("SUPABASE_URL", base)
    monkeypatch.setenv("HEARTBEAT_MONITOR_KEY", KEY)
    monkeypatch.setenv("HEALTHCHECKS_HEARTBEAT_URL", f"{base}/hb-uuid")
    yield state
    srv.shutdown()


def test_alive_pings_success_through_the_narrow_read(world, capsys):
    assert hw.main([]) == 0
    assert world["pings"] == [("/hb-uuid", "kaibot heartbeat alive: kaibot engine alive: heartbeat 20 s old")]
    (path, body, apikey, auth), = world["calls"]
    assert path == "/rest/v1/rpc/kb_monitor_engine" and body == {"p_key": KEY}
    assert apikey == hw.DEFAULT_PUBLISHABLE_KEY and apikey.startswith("sb_publishable_") and auth is None
    assert KEY not in capsys.readouterr().err  # the key is never printed


def test_a_planned_stop_does_not_page(world):
    world["answer"] = answer("planned_stop", 1500, "kaibot engine stopped as planned")
    assert hw.main([]) == 0 and world["pings"][0][0] == "/hb-uuid"


@pytest.mark.parametrize("verdict", ["stale", "error", "missing"])
def test_down_pings_fail_with_the_reason(world, verdict):
    world["answer"] = answer(verdict, 600, f"kaibot engine {verdict} reason")
    assert hw.main([]) == 1
    (path, msg), = world["pings"]
    assert path == "/hb-uuid/fail" and f"{verdict} reason" in msg


def test_an_unregistered_key_is_an_alarm_naming_only_its_sha256(world, capsys):
    world["answer"] = {"ok": False, "error": "unknown key"}
    assert hw.main([]) == 2
    (path, msg), = world["pings"]
    assert path == "/hb-uuid/fail" and hashlib.sha256(KEY.encode()).hexdigest() in msg and KEY not in msg
    assert KEY not in capsys.readouterr().err


@pytest.mark.parametrize("how", ["http_500", "no_key", "odd_verdict"])
def test_an_unreadable_answer_is_an_alarm(world, monkeypatch, how):
    if how == "http_500":
        world["status"] = 500
    elif how == "no_key":
        monkeypatch.delenv("HEARTBEAT_MONITOR_KEY")
    else:
        world["answer"] = answer("who knows")
    assert hw.main([]) == 2
    (path, msg), = world["pings"]
    assert path == "/hb-uuid/fail" and "unreadable" in msg


def test_a_service_key_is_never_used(world, monkeypatch):
    monkeypatch.delenv("HEARTBEAT_MONITOR_KEY")
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "sb_secret_test")
    assert hw.main([]) == 2 and world["calls"] == []
    assert "SUPABASE_SERVICE_KEY" not in (ROOT / "scripts" / "heartbeat_watch.py").read_text()


def test_without_a_healthchecks_url_the_exit_code_is_the_alarm(world, monkeypatch):
    monkeypatch.delenv("HEALTHCHECKS_HEARTBEAT_URL")
    world["answer"] = answer("stale", 900)
    assert hw.main([]) == 1 and world["pings"] == [] and len(world["calls"]) == 1


def test_the_weekly_synthetic_alert(world, monkeypatch, tmp_path):
    url = f"{world_url(monkeypatch)}"
    monkeypatch.delenv("HEALTHCHECKS_HEARTBEAT_URL")
    env = tmp_path / "monitor.env"
    env.write_text(f"ALPACA_API_KEY=never-read\nexport HEALTHCHECKS_HEARTBEAT_URL=\"{url}\"\n"
                   "HEARTBEAT_STALE_S=1  # x\n")
    assert hw.main(["--env-file", str(env)]) == 1  # 20 s is stale with a 1 s limit
    assert world["pings"][0][0] == "/hb-uuid/fail" and "HEARTBEAT_STALE_S" in world["pings"][0][1]
    assert "ALPACA_API_KEY" not in hw.settings(str(env))


def world_url(monkeypatch) -> str:
    import os

    return os.environ["HEALTHCHECKS_HEARTBEAT_URL"]


def test_dry_run_sends_nothing(world):
    assert hw.main(["--dry-run"]) == 0 and world["pings"] == []


def test_the_script_names_no_host():
    text = (ROOT / "scripts" / "heartbeat_watch.py").read_text()
    for mac in ("Library", "launchd", "/Users/", "Projects/kaibot", "pmset", "darwin"):
        assert mac not in text
