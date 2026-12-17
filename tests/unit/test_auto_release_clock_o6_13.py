"""Audit 6 O6-13 (#1594): the auto-release window trusted the Mac's clock alone; a Mac that booted with a wrong clock
could see "weekend" or "17:00" during a session and restart the engine for a promotion. The job now compares its
clock with the `Date` of a GitHub answer and waits when they differ by more than 2 minutes or GitHub gives none."""

from __future__ import annotations

import http.server
import importlib.util
import sys
import threading
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("kaibot_auto_release_o6_13", ROOT / "scripts" / "auto_release.py")
ar = importlib.util.module_from_spec(_spec)
sys.modules["kaibot_auto_release_o6_13"] = ar
_spec.loader.exec_module(ar)


class Api(http.server.BaseHTTPRequestHandler):
    offset = timedelta(0)
    status = 200

    def date_time_string(self, timestamp=None):  # the Date header send_response writes
        return format_datetime(datetime.now(UTC) + Api.offset, usegmt=True)

    def do_GET(self):  # noqa: N802
        self.send_response(Api.status)
        self.end_headers()
        self.wfile.write(b"Keep it logically awesome.")

    def log_message(self, *a):
        pass


@pytest.fixture
def api(monkeypatch):
    srv = http.server.HTTPServer(("127.0.0.1", 0), Api)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("GITHUB_API_URL", f"http://127.0.0.1:{srv.server_port}")
    yield
    srv.shutdown()


@pytest.mark.parametrize(("offset_min", "status", "ok"), [(0, 200, True), (0, 404, True), (-3, 200, False),
                                                          (10 * 60, 200, False)])
def test_o6_13_the_clock_is_checked_against_githubs_date(api, offset_min, status, ok):
    Api.offset, Api.status = timedelta(minutes=offset_min), status
    skew = ar.clock_skew_s()
    assert skew is not None and (abs(skew) <= ar.MAX_SKEW_S) is ok, skew


def test_o6_13_no_answer_is_no_clock(monkeypatch):
    monkeypatch.setenv("GITHUB_API_URL", "http://127.0.0.1:9")
    assert ar.clock_skew_s() is None


def test_o6_13_the_plan_waits_on_a_bad_clock():
    text = (ROOT / "scripts" / "auto_release.py").read_text()
    plan = text[text.index("    def plan(self)"):text.index("    def self_update(")]
    assert "skew = clock_skew_s()" in plan and "abs(skew) > MAX_SKEW_S" in plan
    assert plan.index("clock_skew_s()") < plan.index('git(self.repo, "fetch"')
